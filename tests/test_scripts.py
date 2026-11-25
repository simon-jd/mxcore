"""Reproducibility of the scripts (independent review I2, I3)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIGEST = re.compile(r"openroad/orfs@sha256:([0-9a-f]{64})")


def orfs_image():
    m = re.search(r'^ORFS_IMAGE="?(openroad/orfs@sha256:[0-9a-f]{64})"?$', (ROOT / "scripts/env.sh").read_text(), re.M)
    assert m, "scripts/env.sh must define ORFS_IMAGE=openroad/orfs@sha256:<digest>"
    return m.group(1)


def test_synth_uses_pinned_digest():
    img = orfs_image()
    synth = (ROOT / "scripts/synth.sh").read_text()
    assert "orfs:latest" not in synth and not re.search(r"openroad/orfs[:@]", synth), "image must come from ORFS_IMAGE"
    assert "scripts/env.sh" in synth or 'env.sh"' in synth
    assert "$ORFS_IMAGE" in synth or "${ORFS_IMAGE}" in synth
    assert DIGEST.search(img).group(1) in (ROOT / "docs/versions.md").read_text()


def test_no_unpinned_orfs_anywhere():
    for p in list((ROOT / "scripts").glob("*.sh")) + list((ROOT / "tools").glob("*")) + [ROOT / "Makefile"]:
        if p.is_file():
            assert "orfs:latest" not in p.read_text(), p
