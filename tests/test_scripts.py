"""Reproducibility of the scripts (independent review I2, I3; refactor review M3): every toolchain pin lives in
scripts/env.sh, docs/versions.md records the same values, setup-tools.sh installs and check-tools.sh verifies them."""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DIGEST = re.compile(r"openroad/orfs@sha256:([0-9a-f]{64})")
PIN_NAMES = ("OCS_DATE", "OCS_SHA256", "VERILATOR_VERSION", "YOSYS_VERSION", "UVM_COMMIT", "UVM_EX_COMMIT",
             "ORFS_IMAGE")


def orfs_image():
    m = re.search(r'^ORFS_IMAGE="?(openroad/orfs@sha256:[0-9a-f]{64})"?$', (ROOT / "scripts/env.sh").read_text(), re.M)
    assert m, "scripts/env.sh must define ORFS_IMAGE=openroad/orfs@sha256:<digest>"
    return m.group(1)


def pins(env_sh=ROOT / "scripts/env.sh") -> dict:
    """The pins as bash sees them after sourcing env.sh."""
    script = 'source "$1"; shift; for v in "$@"; do printf "%s=%s\\n" "$v" "${!v}"; done'
    r = subprocess.run(["bash", "-c", script, "_", str(env_sh), *PIN_NAMES], capture_output=True, text=True,
                       check=True)
    return dict(line.split("=", 1) for line in r.stdout.splitlines())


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


def test_makefile_phony_lists_every_target():
    mk = (ROOT / "Makefile").read_text()
    targets = set(re.findall(r"^([A-Za-z0-9_-]+):(?!=)", mk, re.M))
    phony = set(re.search(r"^\.PHONY:(.*)$", mk, re.M).group(1).split())
    assert targets == phony, f"missing from .PHONY: {targets - phony}; not targets: {phony - targets}"


def assert_regress_clone_is_invoking_head(src: str) -> None:
    """The clean clone is detached at the invoking HEAD, and a mismatch exits 1.

    The sha in the comparison must be the one just read by `git rev-parse HEAD` in the clone.
    A tautology, or a copy of the invoking sha, does not count.
    """
    clone_at = src.index('git clone -q "$ROOT" "$C/mxcore"')
    before, after = src[:clone_at], src[clone_at:]
    recorded = re.search(r'^([A-Za-z_][A-Za-z0-9_]*)="\$\(git -C "\$ROOT" rev-parse HEAD\)"', before, re.M)
    assert recorded, "regress.sh must record the invoking HEAD sha before cloning"
    sha = recorded.group(1)
    detach = re.search(rf'^git -C "\$C/mxcore" checkout --detach "\${sha}"', after, re.M)
    assert detach, f"regress.sh must `git checkout --detach` the recorded sha ({sha}) in the clone"
    tail = after[detach.end():]
    read_back = re.search(r'^([A-Za-z_][A-Za-z0-9_]*)="\$\(git -C "\$C/mxcore" rev-parse HEAD\)"', tail, re.M)
    assert read_back, "regress.sh must read the clone HEAD with git rev-parse"
    clone_sha = read_back.group(1)
    assert clone_sha != sha, "the clone sha and the invoking sha must be different variables"
    compared = re.search(rf'^if \[ "\${clone_sha}" != "\${sha}" \]; then$', tail[read_back.end():], re.M)
    assert compared, "regress.sh must fail when the clone HEAD differs from the invoking HEAD"
    body = tail[read_back.end() + compared.end():]
    fi = body.find("\nfi")
    assert fi != -1 and re.search(r"^\s*exit 1\s*$", body[:fi], re.M), "a HEAD mismatch must exit 1"


def _regress_head_script(middle: str) -> str:
    return (
        'HEAD_SHA="$(git -C "$ROOT" rev-parse HEAD)" || exit 1\n'
        'git clone -q "$ROOT" "$C/mxcore" || exit 1\n'
        'git -C "$C/mxcore" checkout --detach "$HEAD_SHA" || exit 1\n'
        + middle
    )


# A comparison that never reads the clone, and one that copies the invoking sha. Neither has a
# clone rev-parse, so the checker rejects both.
_REGRESS_HEAD_TAUTOLOGY = _regress_head_script(
    'if [ "$HEAD_SHA" != "$HEAD_SHA" ]; then\n  exit 1\nfi\n')
_REGRESS_HEAD_COPIED = _regress_head_script(
    'CLONE_SHA="$HEAD_SHA"\n'
    'if [ "$CLONE_SHA" != "$HEAD_SHA" ]; then\n  exit 1\nfi\n')


def test_regress_clone_detaches_at_invoking_head():
    """The clean clone is the invoking checkout's HEAD.

    regress.sh records that sha, detaches the clone onto it, reads the clone's HEAD with git rev-parse,
    and exits 1 if the two shas differ. regress may be started from a git worktree, so the clone's HEAD
    is checked rather than assumed.
    """
    assert_regress_clone_is_invoking_head((ROOT / "scripts/regress.sh").read_text())


def test_negative_regress_fixture_comment_says_they_are_rejected():
    """The comment on the tautology and copied-sha fixtures must match the checker: those scripts
    are rejected, because neither reads the clone HEAD."""
    src = (ROOT / "tests/test_scripts.py").read_text()
    head = src.split("_REGRESS_HEAD_TAUTOLOGY", 1)[0]
    lines = []
    for line in reversed(head.splitlines()):
        if line.startswith("#"):
            lines.append(line)
        elif lines:
            break
    comment = "\n".join(reversed(lines))
    assert "satisfy" not in comment
    assert "reject" in comment


def test_regress_head_check_rejects_a_sha_not_read_from_the_clone():
    """The mismatch test must read `git rev-parse HEAD` in the clone. A tautology and a copied invoking
    sha are not that read."""
    with pytest.raises(AssertionError):
        assert_regress_clone_is_invoking_head(_REGRESS_HEAD_TAUTOLOGY)
    with pytest.raises(AssertionError):
        assert_regress_clone_is_invoking_head(_REGRESS_HEAD_COPIED)


def test_regress_head_check_accepts_a_clone_rev_parse():
    src = _regress_head_script(
        'CLONE_SHA="$(git -C "$C/mxcore" rev-parse HEAD)" || exit 1\n'
        'if [ "$CLONE_SHA" != "$HEAD_SHA" ]; then\n  exit 1\nfi\n')
    assert_regress_clone_is_invoking_head(src)


def test_regress_script_does_not_claim_clone_uses_primary_head():
    """Do not claim that cloning a linked worktree checks out the primary checkout. The recorded smoke
    showed the plain clone at the worktree's own HEAD."""
    assert "main repository" not in (ROOT / "scripts/regress.sh").read_text()


def test_regress_clone_docstring_does_not_claim_primary_head():
    assert "main repository" not in (test_regress_clone_detaches_at_invoking_head.__doc__ or "")


def _regress_steps(*args):
    """The steps regress.sh would run, from its dry run (no clone, nothing executed)."""
    # A regress.sh without the dry run would clone and run the full regression; do not start it.
    assert 'REGRESS_DRY_RUN:-0' in (ROOT / "scripts/regress.sh").read_text(), "regress.sh has no dry run"
    env = dict(os.environ, REGRESS_DRY_RUN="1")
    r = subprocess.run(["bash", "scripts/regress.sh", *args], cwd=ROOT, capture_output=True, text=True,
                       env=env, timeout=60, check=True)
    steps = {}
    for line in r.stdout.splitlines():
        m = re.match(r"^STEP (\S+): (.+)$", line)
        if m:
            steps[m.group(1)] = m.group(2)
    return steps, r.stdout


PHASE3_STEPS = {
    "lint": "make lint",
    "cocotb8_f1": "make cocotb8 FMT=1",
    "cocotb8_f2": "make cocotb8 FMT=2",
    "cocotb-add": "make cocotb-add",
    "cocotb-tile_f0": "make cocotb-tile FMT=0",
    "cocotb-tile_f1": "make cocotb-tile FMT=1",
    "cocotb-tile_f2": "make cocotb-tile FMT=2",
    "cocotb-axi_f0": "make cocotb-axi FMT=0",
    "cocotb-axi_f1": "make cocotb-axi FMT=1",
    "cocotb-axi_f2": "make cocotb-axi FMT=2",
    "uvm-tile-all_f0": "make uvm-tile-all FMT=0 SEED=1",
    "uvm-tile-all_f1": "make uvm-tile-all FMT=1 SEED=1",
    "uvm-tile-all_f2": "make uvm-tile-all FMT=2 SEED=1",
    "coverage-p3": "make coverage-p3",
    "formal-p3": "bash scripts/formal.sh p3",
}
MUTATION_STEPS = {
    "mutation_a1": "bash tools/mutation.sh 1",
    "mutation-check_a1": "python3 tools/check_mutation.py build/mut_a1/summary.md docs/results/mutation.md",
    "mutation_a0": "bash tools/mutation.sh 0",
    "mutation-check_a0": "python3 tools/check_mutation.py build/mut_a0/summary.md docs/results/mutation.md",
    "mutation-noprops-check_a1":
        "python3 tools/check_mutation.py build/mut_a1_noprops/summary.md docs/results/mutation.md",
    "mutation-noprops-check_a0":
        "python3 tools/check_mutation.py build/mut_a0_noprops/summary.md docs/results/mutation.md",
    "mutation-p3_f0": "bash tools/mutation_p3.sh 0",
    "mutation-p3-check_f0": "python3 tools/check_mutation.py build/mut_p3_f0/summary.md docs/results/mutation.md",
    "mutation-p3_f1": "bash tools/mutation_p3.sh 1",
    "mutation-p3-check_f1": "python3 tools/check_mutation.py build/mut_p3_f1/summary.md docs/results/mutation.md",
    "mutation-p3_f2": "bash tools/mutation_p3.sh 2",
    "mutation-p3-check_f2": "python3 tools/check_mutation.py build/mut_p3_f2/summary.md docs/results/mutation.md",
}


def test_regress_runs_every_phase3_target():
    """Phases 1-3 without --mutation; every phase-2 and phase-3 mutation summary checked with --mutation."""
    steps, out = _regress_steps()
    assert "build/clean" not in out or "dry run" in out
    for name, cmd in PHASE3_STEPS.items():
        assert steps.get(name) == cmd, (name, steps.get(name))
    for name in ("model-tests", "cocotb_a1", "cocotb_a0", "uvm-all_a1", "uvm-all_a0", "coverage_a1",
                 "coverage_a0", "formal_a1", "formal_a0"):
        assert name in steps, name
    assert not any(name.startswith("mutation") for name in steps)
    with_mut, _ = _regress_steps("--mutation")
    for name, cmd in {**PHASE3_STEPS, **MUTATION_STEPS}.items():
        assert with_mut.get(name) == cmd, (name, with_mut.get(name))


def _noprops_mutants(arch):
    """Mutant names of the recorded black-box table for this ARCH, in table order (baseline excluded)."""
    md = (ROOT / "docs/results/mutation.md").read_text()
    keep, names = False, []
    for line in md.splitlines():
        if line.startswith("## "):
            keep = line.rstrip().endswith(f"(ARCH={arch}, noprops)")
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if keep and line.startswith("| ") and len(cells) == 5 and cells[0] not in ("mutant", "baseline") \
                and not cells[0].startswith("-"):
            names.append(cells[0])
    return names


def test_regress_noprops_runs_are_the_recorded_subsets():
    """The black-box tables in mutation.md cover a subset of the mutants. regress runs exactly that subset, so
    check_mutation.py compares like with like (an extra fresh row is a mismatch)."""
    steps, _ = _regress_steps("--mutation")
    for arch in (1, 0):
        names = _noprops_mutants(arch)
        assert names, arch
        want = f"bash tools/mutation.sh --noprops {arch} " + " ".join(f"{n}.patch" for n in names)
        assert steps.get(f"mutation-noprops_a{arch}") == want, (arch, steps.get(f"mutation-noprops_a{arch}"))


@pytest.mark.parametrize("script", sorted(p.relative_to(ROOT).as_posix() for d in ("scripts", "tools")
                                          for p in (ROOT / d).glob("*.sh")))
def test_shell_script_parses(script):
    r = subprocess.run(["bash", "-n", str(ROOT / script)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_env_pins_match_versions_md():
    p = pins()
    assert all(p[k] for k in PIN_NAMES), p
    doc = (ROOT / "docs/versions.md").read_text()
    m = re.search(r"OSS CAD Suite \| release `([0-9-]+)`.*?sha256 `([0-9a-f]{64})`", doc)
    assert m, "docs/versions.md: OSS CAD Suite row with release and sha256"
    assert (m.group(1), m.group(2)) == (p["OCS_DATE"], p["OCS_SHA256"])
    for k in ("UVM_COMMIT", "UVM_EX_COMMIT", "ORFS_IMAGE"):
        assert p[k] in doc, k
    ver = re.search(r"↳ Verilator \| `([^`]+)`", doc).group(1)
    assert ver in p["VERILATOR_VERSION"]
    ys = re.search(r"↳ Yosys \| `(\S+) \(git sha1 (\w+)\)`", doc)
    assert f"Yosys {ys.group(1)} (git sha1 {ys.group(2)}," in p["YOSYS_VERSION"]


def test_setup_takes_pins_from_env():
    src = (ROOT / "scripts/setup-tools.sh").read_text()
    assert re.search(r'^source "\$ROOT/scripts/env.sh"', src, re.M)
    p = pins()
    for k in ("OCS_DATE", "OCS_SHA256", "UVM_COMMIT", "UVM_EX_COMMIT"):
        assert not re.search(rf"^\s*{k}=", src, re.M), f"{k} is assigned in setup-tools.sh"
        assert p[k] not in src, f"{k}'s value is hardcoded in setup-tools.sh"
        assert f"${k}" in src or f"${{{k}}}" in src, f"setup-tools.sh does not use {k}"
    assert not re.search(r"\b\d{4}-\d\d-\d\d\b|\b[0-9a-f]{40,64}\b", src), "a date or hash is hardcoded"
    assert "sha256sum -c" in src
    assert "versions.sh" not in src


def fake_tree(tmp_path, *scripts):
    """tmp_path/scripts/ holds copies of env.sh and the given scripts, so .tools resolves to tmp_path/.tools."""
    (tmp_path / "scripts").mkdir(parents=True)
    for s in ("env.sh", *scripts):
        shutil.copy(ROOT / "scripts" / s, tmp_path / "scripts" / s)
    return tmp_path


def run_script(tree, script, *args, **env):
    return subprocess.run([shutil.which("bash"), str(tree / "scripts" / script), *args], capture_output=True,
                          text=True, env=dict(os.environ, **env), timeout=60)


def test_setup_dry_run_from_scratch(tmp_path):
    """Nothing installed: the dry run names the pinned tarball and sha256 and the pinned commits, and creates
    nothing."""
    tree = fake_tree(tmp_path, "setup-tools.sh")
    p = pins()
    r = run_script(tree, "setup-tools.sh", SETUP_DRY_RUN="1", SKIP_ORFS="1")
    assert r.returncode == 0, r.stderr
    stamp = p["OCS_DATE"].replace("-", "")
    assert f"releases/download/{p['OCS_DATE']}/oss-cad-suite-linux-x64-{stamp}.tgz" in r.stdout
    assert f"would check: sha256 {p['OCS_SHA256']}" in r.stdout
    assert f"checkout -q {p['UVM_EX_COMMIT']}" in r.stdout and f"checkout -q {p['UVM_COMMIT']}" in r.stdout
    assert "skipped (SKIP_ORFS=1" in r.stdout
    assert not (tree / ".tools").exists()


def test_setup_without_docker_warns(tmp_path):
    """No docker on PATH (and no SKIP_ORFS): the image pull is skipped with a warning, not a failure."""
    tree = fake_tree(tmp_path / "tree", "setup-tools.sh")
    fakebin = tmp_path / "bin"   # a PATH with only what the dry run from scratch needs
    fakebin.mkdir()
    (fakebin / "dirname").symlink_to(shutil.which("dirname"))
    r = run_script(tree, "setup-tools.sh", SETUP_DRY_RUN="1", PATH=str(fakebin))
    assert r.returncode == 0, r.stderr
    assert "WARNING: docker not found, ORFS image not pulled" in r.stderr
    assert "docker pull" not in r.stdout


def test_setup_rejects_tarball_with_wrong_sha256(tmp_path):
    """A download that does not match OCS_SHA256 is removed and never extracted (curl is faked: no network)."""
    tree = fake_tree(tmp_path / "tree", "setup-tools.sh")
    stamp = pins()["OCS_DATE"].replace("-", "")
    payload = tmp_path / "payload/oss-cad-suite"
    payload.mkdir(parents=True)
    (payload / "VERSION").write_text(stamp)
    tgz = tmp_path / "fake.tgz"
    subprocess.run(["tar", "-czf", str(tgz), "-C", str(payload.parent), "oss-cad-suite"], check=True)
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir()
    (fakebin / "curl").write_text('#!/bin/sh\nwhile [ $# -gt 0 ]; do [ "$1" = -o ] && out="$2"; shift; done\n'
                                  f'cp "{tgz}" "$out"\n')
    (fakebin / "curl").chmod(0o755)
    r = run_script(tree, "setup-tools.sh", SKIP_ORFS="1", PATH=f"{fakebin}:{os.environ['PATH']}")
    assert r.returncode != 0
    assert "does not match OCS_SHA256" in r.stderr
    assert list((tree / ".tools").iterdir()) == []


@pytest.mark.parametrize("version", ["20250101", None])
def test_setup_refuses_other_release(tmp_path, version):
    """An existing suite from another release (or with no VERSION file) stops the script and is left in place."""
    tree = fake_tree(tmp_path, "setup-tools.sh")
    ocs = tree / ".tools/oss-cad-suite"
    (ocs / "bin").mkdir(parents=True)
    if version:
        (ocs / "VERSION").write_text(version)
    r = run_script(tree, "setup-tools.sh", SKIP_ORFS="1")
    assert r.returncode != 0
    assert f"OCS_DATE={pins()['OCS_DATE']}" in r.stderr and "does not remove" in r.stderr
    assert ocs.is_dir() and sorted(p.name for p in tree.joinpath(".tools").iterdir()) == ["oss-cad-suite"]


def fake_suite(tree, verilator, yosys, stamp):
    b = tree / ".tools/oss-cad-suite/bin"
    b.mkdir(parents=True)
    (tree / ".tools/oss-cad-suite/VERSION").write_text(stamp)
    for name, out in (("verilator", verilator), ("yosys", yosys)):
        (b / name).write_text(f"#!/bin/sh\necho '{out}'\n")
        (b / name).chmod(0o755)


def test_check_tools_versions(tmp_path):
    p = pins()
    stamp = p["OCS_DATE"].replace("-", "")
    good = fake_tree(tmp_path / "good", "check-tools.sh")
    fake_suite(good, p["VERILATOR_VERSION"], p["YOSYS_VERSION"], stamp)
    r = run_script(good, "check-tools.sh", "versions")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "versions: OK" in r.stdout

    bad = fake_tree(tmp_path / "bad", "check-tools.sh")
    fake_suite(bad, "Verilator 5.040 2025-08-30 rev v5.040", p["YOSYS_VERSION"], stamp)
    r = run_script(bad, "check-tools.sh", "versions")
    assert r.returncode != 0
    assert "verilator --version: got 'Verilator 5.040" in r.stdout and "MISMATCH" in r.stderr
    assert run_script(bad, "check-tools.sh", "sby").returncode != 0, "sby mode checks the versions first"


@pytest.mark.skipif(not (ROOT / ".tools/oss-cad-suite").exists(), reason="toolchain not installed (setup-tools.sh)")
def test_installed_tools_match_pins():
    r = run_script(ROOT, "check-tools.sh", "versions")
    assert r.returncode == 0, r.stdout + r.stderr
    r = run_script(ROOT, "setup-tools.sh", SETUP_DRY_RUN="1", SKIP_ORFS="1")
    assert r.returncode == 0, r.stderr
    assert r.stdout.count("up to date") == 3 and "would run" not in r.stdout, r.stdout
