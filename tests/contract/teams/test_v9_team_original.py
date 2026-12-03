import hashlib
import json

import pytest

from tests.support.v9_team_replay import OBSERVATIONS, ORIGINAL, replay
from tests.support.v9_team_replay import team_database as team_database

pytestmark = pytest.mark.asyncio(loop_scope="module")


@pytest.mark.parametrize("observation", OBSERVATIONS, ids=lambda row: row["name"])
async def test_original_team_service_real_pg(team_database, observation):
    await replay(team_database, observation)


async def test_original_team_bytes_are_frozen():
    assert (
        hashlib.sha256((ORIGINAL / "observed.json").read_bytes()).hexdigest()
        == "7056a6bf8f011674ae23f47218661021670d93dd7b7f46582ba0957d0fdfaf84"
    )
    assert (
        hashlib.sha256((ORIGINAL / "manifest.json").read_bytes()).hexdigest()
        == "6caf3929a128d89e51385639f0a096409824c3784130202bebfdfdcbe28eaa3a"
    )
    manifest = json.loads((ORIGINAL / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["source_commit"] == "64dedb2f442aed9d54b15da9877f34f38a256081"
    assert (
        manifest["build_manifest_sha256"]
        == "f64ee27dc2d3afbd9fa9cfb910d346a35e92702fc13cb005240a5343e49260d0"
    )
    assert manifest["exit_code"] == 0 and manifest["failures"] == []
    assert manifest["fingerprints_before"] == manifest["fingerprints_after"]
    for name, digest in manifest["outputs"].items():
        assert hashlib.sha256((ORIGINAL / name).read_bytes()).hexdigest() == digest
