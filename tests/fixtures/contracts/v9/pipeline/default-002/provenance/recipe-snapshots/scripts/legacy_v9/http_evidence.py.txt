"""Keep complete local diagnostics on every new HTTP/SDK capture attempt."""

import hashlib
import json
import os
import subprocess
import traceback
from collections.abc import Iterator
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO


def node_environment() -> dict[str, str]:
    environment = os.environ.copy()
    for name in ("NODE_OPTIONS", "NODE_PATH"):
        environment.pop(name, None)
    return environment


def file_binding(path: Path) -> dict[str, object]:
    try:
        data = path.read_bytes()
        return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    except OSError as error:
        return {"error": type(error).__name__, "exists": path.exists()}


def bindings(recipes: list[Path], exported: Path, manifest: Path) -> dict[str, object]:
    root = exported.parent.parent.resolve()
    files = {
        (
            p.resolve().relative_to(root).as_posix() if p.resolve().is_relative_to(root) else p.name
        ): file_binding(p)
        for p in recipes
    }
    source: dict[str, object] = {}
    try:
        record = json.loads(manifest.read_text(encoding="utf-8"))
        for item in record["source_files"] + record["compiled_files"]:
            source[item["path"]] = file_binding(exported / item["path"])
    except (OSError, ValueError, KeyError, TypeError) as error:
        source["manifestError"] = type(error).__name__
    return {"recipes": files, "sourceManifest": file_binding(manifest), "sourceFiles": source}


def write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=True, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def retain_child_streams(error: BaseException, stdout: TextIO, stderr: TextIO) -> None:
    if not isinstance(error, subprocess.CalledProcessError):
        return
    for value, stream in ((error.stdout, stdout), (error.stderr, stderr)):
        if value:
            stream.write(value.decode("utf-8", "replace") if isinstance(value, bytes) else value)


@contextmanager
def evidence_run(
    output: Path, recipes: list[Path], exported: Path, manifest: Path
) -> Iterator[tuple[TextIO, TextIO]]:
    if output.exists():
        raise ValueError("Evidence output exists; use a new directory")
    output.mkdir(parents=True)
    before = bindings(recipes, exported, manifest)
    record: dict[str, object] = {
        "status": "running",
        "started": datetime.now(UTC).isoformat(),
        "bindingsBefore": before,
    }
    write_json(output / "capture-run.json", record)
    failure: BaseException | None = None
    with (
        (output / "stdout.log").open("x", encoding="utf-8", newline="\n") as stdout,
        (output / "stderr.log").open("x", encoding="utf-8", newline="\n") as stderr,
    ):
        try:
            with redirect_stdout(stdout), redirect_stderr(stderr):
                yield stdout, stderr
        except BaseException as error:
            failure = error
            retain_child_streams(error, stdout, stderr)
            traceback.print_exception(error, file=stderr)
            raise
        finally:
            stdout.flush()
            stderr.flush()
            after = bindings(recipes, exported, manifest)
            drift = before != after
            record.update(
                {
                    "finished": datetime.now(UTC).isoformat(),
                    "bindingsAfter": after,
                    "bindingDrift": drift,
                    "status": "failed" if failure is not None or drift else "success",
                }
            )
            if failure is not None:
                record["error"] = {
                    "type": type(failure).__name__,
                    "message": str(failure),
                    "returncode": getattr(failure, "returncode", None),
                }
            elif drift:
                record["error"] = {"type": "RuntimeError", "message": "Capture binding drift"}
                stderr.write("Capture binding drift; evidence is not valid R\n")
                stderr.flush()
            record["streams"] = {
                name: file_binding(output / name) for name in ("stdout.log", "stderr.log")
            }
            write_json(output / "capture-run.json", record)
            if drift and failure is None:
                raise RuntimeError("Capture binding drift; evidence is not valid R")
