"""PDF expectations are captured from the fixed original, never Python-derived."""

import asyncio
import hashlib
import json
from pathlib import Path

import pytest

BASELINE = Path(__file__).parents[2] / "fixtures" / "contracts" / "v2" / "parser"
OBSERVATIONS = [
    (path, json.loads(path.read_text(encoding="utf-8")))
    for path in sorted((BASELINE / "observations").glob("pdf-*.json"))
]
PARSER_CASES = [
    (path.stem, observation)
    for path, observation in OBSERVATIONS
    if observation["mode"] != "service"
    and observation.get("error", {}).get("name") != "HarnessObservationTimeout"
]


class RecordingStorage:
    def __init__(self, fixture: str, *, enabled: bool = True, fail_first: bool = False):
        self.fixture = fixture
        self.enabled = enabled
        self.fail_first = fail_first
        self.uploads: list[tuple[bytes, str, str, str]] = []

    def is_enabled(self) -> bool:
        return self.enabled

    async def upload_bytes(
        self, data: bytes, *, file_name: str, content_type: str, prefix: str = "documents"
    ) -> str:
        order = len(self.uploads)
        self.uploads.append((data, file_name, content_type, prefix))
        if self.fail_first and order == 0:
            raise OSError("synthetic image upload failure")
        return f"https://synthetic.invalid/{self.fixture}/{order}/{file_name}"


@pytest.mark.parametrize("case_id,expected", PARSER_CASES, ids=[x[0] for x in PARSER_CASES])
async def test_original_pdf_observation(case_id, expected):
    from knowledge_hub.modules.ingestion.parsers.pdf import ParsePdfError, parse_pdf

    fixture = expected["fixtureId"]
    data = (BASELINE / "fixtures" / f"{fixture}.pdf").read_bytes()
    assert hashlib.sha256(data).hexdigest() == expected["inputSha256"]
    storage = RecordingStorage(
        fixture,
        enabled=expected["mode"].startswith("images"),
        fail_first=expected["mode"] == "images-fail-first",
    )
    if not expected["ok"]:
        with pytest.raises(ParsePdfError) as error:
            await parse_pdf(data, storage)
        assert str(error.value) == expected["error"]["message"]
    else:
        assert await parse_pdf(data, storage) == expected["content"]
    assert len(storage.uploads) == len(expected["uploads"])
    for actual, original in zip(storage.uploads, expected["uploads"], strict=True):
        image, name, mime, prefix = actual
        assert (name, mime, prefix) == (original["fileName"], original["contentType"], "pdf-images")
        # Byte equality is intentional: image/encoding differences cannot be normalized away.
        assert image == (BASELINE / "observations" / original["bytesFile"]).read_bytes()


@pytest.mark.parametrize(
    "fixture,heading1,heading2,count",
    [
        ("pdf-images-two-pages", "Page one", "Page two", 2),
        ("pdf-images", "Image thresholds", "Image page two", 3),
    ],
)
@pytest.mark.parametrize("fail_first", [False, True])
async def test_d039_cross_page_shared_image_completes(
    fixture, heading1, heading2, count, fail_first
):
    from knowledge_hub.modules.ingestion.parsers.pdf import parse_pdf

    # D039 repair expectations are separate from the four immutable timeout records.
    storage = RecordingStorage(fixture, fail_first=fail_first)
    data = (BASELINE / "fixtures" / f"{fixture}.pdf").read_bytes()
    content = await asyncio.wait_for(parse_pdf(data, storage), timeout=5)
    page1_names = ["pdf_img_p1_0.png"] if count == 2 else ["pdf_img_p1_0.png", "pdf_img_p1_1.png"]
    names = page1_names + ["pdf_img_p2_0.png"]
    assert [x[1] for x in storage.uploads] == names
    first = [heading1]
    for index, name in enumerate(page1_names):
        if not (fail_first and index == 0):
            first.append(f"![](https://synthetic.invalid/{fixture}/{index}/{name})")
    expected = "\n\n".join(first) + "\n\n\n" + heading2
    expected += f"\n\n![](https://synthetic.invalid/{fixture}/{count - 1}/pdf_img_p2_0.png)"
    assert content == expected
    reference = (
        BASELINE / "observations/uploads/pdf-images-repeat-one-page-images-0.png"
    ).read_bytes()
    assert all(image == reference for image, *_ in storage.uploads)


@pytest.mark.parametrize(
    "fixture", ["pdf-geometry", "pdf-pixels", "pdf-bidi", "pdf-strokes", "pdf-spacing"]
)
async def test_supplemental_original_geometry_and_image_encoding(fixture):
    from knowledge_hub.modules.ingestion.parsers.pdf import parse_pdf

    directory = BASELINE.parent / "pdf-diagnostics"
    expected = json.loads((directory / f"{fixture}.json").read_text(encoding="utf-8"))
    data = (directory / f"{fixture}.pdf").read_bytes()
    assert hashlib.sha256(data).hexdigest() == expected["inputSha256"]
    storage = RecordingStorage(fixture)
    assert await parse_pdf(data, storage) == expected["content"]
    assert len(storage.uploads) == len(expected["uploads"])
    for actual, original in zip(storage.uploads, expected["uploads"], strict=True):
        assert actual[1:] == (original["fileName"], original["contentType"], "pdf-images")
        assert actual[0] == (directory / original["bytesFile"]).read_bytes()


async def test_original_cross_platform_png_window_and_chunk_controls():
    from knowledge_hub.modules.ingestion.parsers.pdf import parse_pdf

    directory = BASELINE.parent / "pdf-linux-ci"
    windows = json.loads((directory / "original-windows.json").read_text(encoding="utf-8"))
    linux = json.loads((directory / "original-linux.json").read_text(encoding="utf-8"))
    assert windows["uploads"] == linux["uploads"]
    data = (directory / "controls.pdf").read_bytes()
    assert hashlib.sha256(data).hexdigest() == windows["inputSha256"] == linux["inputSha256"]
    storage = RecordingStorage("controls")
    assert await parse_pdf(data, storage) == windows["content"] == linux["content"]
    for actual, original in zip(storage.uploads, windows["uploads"], strict=True):
        assert actual[1:] == (original["fileName"], original["contentType"], "pdf-images")
        assert actual[0] == (directory / original["bytesFile"]).read_bytes()


async def test_image_batch_failure_preserves_text_and_releases_native_lock(monkeypatch):
    from knowledge_hub.modules.ingestion.parsers import pdf, pdf_images

    fixture = "pdf-images-repeat-one-page"
    data = (BASELINE / "fixtures" / f"{fixture}.pdf").read_bytes()
    expected = json.loads((BASELINE / "observations" / f"{fixture}-parser.json").read_text())
    storage = RecordingStorage(fixture)

    def fail_encoding(*args):
        raise MemoryError("synthetic native encode failure")

    with monkeypatch.context() as patch:
        patch.setattr(pdf_images, "encode_canvas_png", fail_encoding)
        assert await asyncio.wait_for(pdf.parse_pdf(data, storage), 5) == expected["content"]
    assert storage.uploads == []
    recovered = await asyncio.wait_for(pdf.parse_pdf(data, storage), 5)
    assert recovered.count("![](") == 2
    assert len(storage.uploads) == 2


async def test_table_failure_preserves_preceding_text_and_uploaded_images(monkeypatch):
    from knowledge_hub.modules.ingestion.parsers import pdf

    fixture = "pdf-images-repeat-one-page"
    data = (BASELINE / "fixtures" / f"{fixture}.pdf").read_bytes()
    expected = json.loads((BASELINE / "observations" / f"{fixture}-images.json").read_text())

    def fail_tables(*args):
        raise ValueError("synthetic table geometry failure")

    monkeypatch.setattr(pdf, "extract_tables", fail_tables)
    storage = RecordingStorage(fixture)
    assert await pdf.parse_pdf(data, storage) == expected["content"]
    assert len(storage.uploads) == len(expected["uploads"])


async def test_upload_cancellation_propagates_and_later_parse_remains_usable():
    from knowledge_hub.modules.ingestion.parsers.pdf import parse_pdf

    entered = asyncio.Event()

    class PendingStorage(RecordingStorage):
        async def upload_bytes(self, *args, **kwargs):
            entered.set()
            await asyncio.Event().wait()
            raise AssertionError("unreachable")

    fixture = "pdf-images-repeat-one-page"
    data = (BASELINE / "fixtures" / f"{fixture}.pdf").read_bytes()
    pending = asyncio.create_task(parse_pdf(data, PendingStorage(fixture)))
    await asyncio.wait_for(entered.wait(), 5)
    pending.cancel()
    with pytest.raises(asyncio.CancelledError):
        await pending
    storage = RecordingStorage(fixture)
    assert (await asyncio.wait_for(parse_pdf(data, storage), 5)).count("![](") == 2


async def test_concurrent_real_pdf_decodes_keep_each_document_images_and_order():
    from knowledge_hub.modules.ingestion.parsers.pdf import parse_pdf

    fixture = "pdf-images-distinct-two-pages"
    data = (BASELINE / "fixtures" / f"{fixture}.pdf").read_bytes()
    expected = json.loads((BASELINE / "observations" / f"{fixture}-images.json").read_text())
    storages = [RecordingStorage(fixture) for _ in range(4)]
    outputs = await asyncio.wait_for(
        asyncio.gather(*(parse_pdf(data, storage) for storage in storages)), 10
    )
    assert outputs == [expected["content"]] * 4
    for storage in storages:
        for upload, original in zip(storage.uploads, expected["uploads"], strict=True):
            assert upload[0] == (BASELINE / "observations" / original["bytesFile"]).read_bytes()
            assert upload[1] == original["fileName"]
