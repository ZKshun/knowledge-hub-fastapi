"""Run original SMTP acceptance/rejection captures using private loopback-only sinks."""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODES = ["accept", "reject-mail", "reject-recipient", "reject-data", "disconnect-data", "bad-auth"]


async def capture_mode(output: Path, mode: str, node: str) -> None:
    endpoint = output / (mode + "-endpoint")
    log = output / (mode + "-sink.log")
    with log.open("wb") as stream:
        sink = await asyncio.create_subprocess_exec(
            sys.executable,
            str(Path(__file__).with_name("smtp_sink.py")),
            "--port",
            "0",
            "--output",
            str(endpoint),
            "--mode",
            "accept" if mode == "bad-auth" else mode,
            stdout=stream,
            stderr=stream,
        )
        try:
            async with asyncio.timeout(10):
                while not (endpoint / "ready.json").exists():
                    if sink.returncode is not None:
                        raise RuntimeError(f"Synthetic SMTP startup failed: {mode}")
                    await asyncio.sleep(0.02)
            ready = json.loads((endpoint / "ready.json").read_bytes())
            environment = os.environ.copy()
            for name in list(environment):
                if name.startswith(("MAIL_", "REDIS_", "OPENAI_", "LLM_", "DASHSCOPE_", "NEO4J_")):
                    del environment[name]
            environment.update(TZ="UTC", NO_PROXY="127.0.0.1,localhost,::1")
            with (output / (mode + "-node.log")).open("wb") as node_log:
                process = await asyncio.create_subprocess_exec(
                    node,
                    str(Path(__file__).with_suffix(".cjs")),
                    str(ROOT / ".local/legacy-v8"),
                    str(ROOT / ".local/v8-source-build-manifest.json"),
                    str(output / mode),
                    str(ready["port"]),
                    mode,
                    cwd=ROOT,
                    env=environment,
                    stdout=node_log,
                    stderr=node_log,
                )
                try:
                    code = await asyncio.wait_for(process.wait(), timeout=30)
                finally:
                    if process.returncode is None:
                        process.terminate()
                        await process.wait()
                if code:
                    raise RuntimeError(f"Original SMTP capture failed: {mode}, exit {code}")
        finally:
            if sink.returncode is None:
                sink.terminate()
            await sink.wait()


async def run(output: Path, node: str) -> None:
    for mode in MODES:
        await capture_mode(output, mode, node)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--node", default="D:/lxs-software/nodejs/node.exe")
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT) or output.exists():
        raise ValueError("Use a new evidence destination inside this worktree")
    output.mkdir()
    asyncio.run(run(output, args.node))


if __name__ == "__main__":
    main()
