"""PPA tooling (phase 3, Task 21; review finding M2): latency and throughput come from the timing table in
contracts/mx_tile.md section 7 (parsed by model/timing.py), never from constants in tools/synth_metrics.py. The
dot-unit rows must equal the LAT of the BMC-checked p_bounded_latency properties; scripts/synth.sh maps each design
to its config and output dir."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from model.timing import timing

ROOT = Path(__file__).resolve().parents[1]


def test_no_hardcoded_latency():
    src = (ROOT / "tools/synth_metrics.py").read_text()
    assert not re.search(r"^LAT\s*=|^CPB\s*=", src, re.M), "latency/throughput must come from the contract table"
    assert "## 7. Timing" not in src and "from model.timing import timing" in src, "one parser: model/timing.py"


@pytest.mark.parametrize("arch", [0, 1])
def test_mx_dot_latency_matches_proved_lat(arch):
    """Section 7 latency equals the LAT of the BMC-checked p_bounded_latency property."""
    props = (ROOT / "rtl/mx_dot_props.sv").read_text()
    m = re.search(r"localparam int LAT = \(ARCH == 1\) \? (\d+) : (\d+);", props)
    assert m
    lat = int(m.group(1)) if arch == 1 else int(m.group(2))
    assert timing("mx_dot", arch)["latency"] == lat


@pytest.mark.parametrize("fmt", [1, 2])
def test_mx_dot8_latency_matches_proved_lat(fmt):
    """Section 7 latency equals the LAT of the BMC-checked p_bounded_latency property."""
    m = re.search(r"parameter int LAT = (\d+)", (ROOT / "rtl/mx_dot8_props.sv").read_text())
    assert m
    assert timing("mx_dot8", fmt)["latency"] == int(m.group(1))


def test_timing_rows():
    assert timing("mx_dot", 0)["blocks_per_cycle"] == 0.25
    for fmt in (0, 1, 2):   # tile = input register + dot unit + accumulator; AXI adds the serializer register
        lat = 2 + timing("mx_dot" if fmt == 0 else "mx_dot8", 1 if fmt == 0 else fmt)["latency"]
        assert timing("mx_tile", fmt) == {"latency": lat, "blocks_per_cycle": 16.0}
        assert timing("mx_tile_axi", fmt)["latency"] == lat + 1
    with pytest.raises(KeyError):
        timing("mx_dot8", 0)


def fake_run(tmp_path, area=1000.0, wns=-50.0):
    logs = tmp_path / "work/logs/asap7/x/base"
    logs.mkdir(parents=True)
    (logs / "6_report.json").write_text(json.dumps({
        "finish__design__instance__area__stdcell": area, "finish__timing__setup__ws": wns,
        "finish__timing__setup__tns": -100.0, "finish__timing__hold__ws": 5.0, "finish__power__total": 0.01,
        "finish__design__instance__count__stdcell": 1234, "finish__design__instance__utilization": 0.4,
        "synth__design__instance__area__stdcell": 900.0, "finish__design__core__area": 2500.0}))
    return tmp_path


def run_metrics(*args):
    r = subprocess.run([sys.executable, str(ROOT / "tools/synth_metrics.py"), *map(str, args)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r


def test_metrics_tile(tmp_path):
    out = fake_run(tmp_path)
    run_metrics(out, "mx_tile_axi", 2, 1100)
    m = json.loads((out / "metrics.json").read_text())
    assert (m["design"], m["param"], m["latency_cycles"], m["blocks_per_cycle"]) == ("mx_tile_axi", 2, 6, 16.0)
    assert m["achieved_period_ps"] == 1150.0
    assert m["core_area_um2"] == 2500.0
    assert m["blocks_per_s_per_um2"] == pytest.approx(1e12 / 1150.0 * 16 / 1000.0)
    assert m["area_per_mac_um2"] == pytest.approx(1000.0 / (16 * 32))


def test_metrics_legacy_arch_form(tmp_path):
    """scripts/synth.sh ARCH PERIOD (phase 2) still yields the same metrics, now from the table."""
    out = fake_run(tmp_path, wns=10.0)
    run_metrics(out, 0, 1000)
    m = json.loads((out / "metrics.json").read_text())
    assert (m["design"], m["arch"], m["latency_cycles"], m["cycles_per_block"]) == ("mx_dot", 0, 6, 4.0)
    assert m["blocks_per_s_per_um2"] == pytest.approx(1e12 / 1000.0 / 4 / 1000.0)


@pytest.mark.parametrize("dirty", [False, True])
def test_metrics_provenance(tmp_path, dirty):
    """Review I18: metrics.json says which commit, tree state and ORFS image produced it."""
    out = fake_run(tmp_path)
    sha, img = "0123456789abcdef0123456789abcdef01234567", "openroad/orfs@sha256:" + "ab" * 32
    r = run_metrics(out, "mx_dot8", 1, 1100, "--commit", sha, "--dirty", str(dirty).lower(), "--orfs-image", img)
    m = json.loads((out / "metrics.json").read_text())
    assert (m["commit"], m["dirty"], m["orfs_image"]) == (sha, dirty, img)
    assert f"commit={sha}" in r.stdout and f"dirty={str(dirty).lower()}" in r.stdout and f"orfs_image={img}" in r.stdout
    assert (m["design"], m["latency_cycles"]) == ("mx_dot8", 3)


def dry(*args, root=ROOT, **env):
    env = dict(os.environ, SYNTH_DRY_RUN="1", **env)
    r = subprocess.run(["bash", str(root / "scripts/synth.sh"), *map(str, args)], capture_output=True, text=True,
                       env=env)
    return r


def git(*args, cwd=ROOT):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def env_orfs_image():
    return re.search(r'^ORFS_IMAGE="([^"]+)"', (ROOT / "scripts/env.sh").read_text(), re.M).group(1)


def test_synth_dry_run_shows_provenance():
    """Review I18: by default synth.sh synthesises the committed rtl/ and synth/ (git archive of HEAD, extracted into
    the output dir), so the commit alone identifies the design; the dry run prints what metrics.json will record."""
    r = dry("mx_tile_axi", 0, 1100)
    assert r.returncode == 0, r.stderr
    assert f"commit={git('rev-parse', 'HEAD')} dirty=false orfs_image={env_orfs_image()}" in r.stdout
    assert f"src={ROOT / 'build/synth/mx_tile_axi_f0_p1100/src'}" in r.stdout


def test_synth_worktree_is_flagged_dirty(tmp_path):
    """SYNTH_WORKTREE=1 mounts the live tree; dirty is true when rtl/ or synth/ differ from HEAD (untracked files
    included). Run on a throwaway repository holding copies of the scripts."""
    (tmp_path / "scripts").mkdir()
    for s in ("synth.sh", "env.sh"):
        (tmp_path / "scripts" / s).write_text((ROOT / "scripts" / s).read_text())
    for d in ("rtl", "synth"):
        (tmp_path / d).mkdir()
        (tmp_path / d / "x").write_text("x\n")
    git("init", "-q", cwd=tmp_path)
    git("add", ".", cwd=tmp_path)
    git("-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "commit", "-q", "--no-verify",
        "-m", "t", cwd=tmp_path)
    sha = git("rev-parse", "HEAD", cwd=tmp_path)

    def state(**env):
        r = dry("mx_dot8", 1, root=tmp_path, **env)
        assert r.returncode == 0, r.stderr
        return re.search(r"commit=(\S+) dirty=(\S+) .* src=(\S+)$", r.stdout, re.M).groups()

    assert state(SYNTH_WORKTREE="1") == (sha, "false", str(tmp_path))
    (tmp_path / "synth/new.mk").write_text("y\n")
    assert state(SYNTH_WORKTREE="1") == (sha, "true", str(tmp_path))
    assert state() == (sha, "false", str(tmp_path / "build/synth/mx_dot8_f1_p1000/src")), "HEAD is synthesised"
    (tmp_path / "synth/new.mk").unlink()
    (tmp_path / "rtl/x").write_text("changed\n")
    assert state(SYNTH_WORKTREE="1")[1] == "true"
    (tmp_path / "rtl/x").write_text("x\n")
    (tmp_path / "other").write_text("z\n")
    assert state(SYNTH_WORKTREE="1")[1] == "false", "only rtl/ and synth/ count"


@pytest.mark.parametrize("args,out,cfg,env", [
    ((1, 1100), "build/synth/arch1_p1100", "synth/config.mk", "MX_ARCH=1"),
    (("mx_dot", 0), "build/synth/arch0_p1000", "synth/config.mk", "MX_ARCH=0"),
    (("mx_dot8", 2, 1050), "build/synth/mx_dot8_f2_p1050", "synth/config_p3.mk", "MX_TOP=mx_dot8 MX_FMT=2"),
    (("mx_tile_axi", 0, 1200), "build/synth/mx_tile_axi_f0_p1200", "synth/config_p3.mk",
     "MX_TOP=mx_tile_axi MX_FMT=0"),
])
def test_synth_sh_designs(args, out, cfg, env):
    r = dry(*args)
    assert r.returncode == 0, r.stderr
    assert f"out={ROOT / out}" in r.stdout
    assert f"config=/mx/{cfg}" in r.stdout
    assert env in r.stdout


@pytest.mark.parametrize("args", [("mx_dot8", 0), ("mx_tile_axi", 3), ("mx_dot", 2), ("nope", 1)])
def test_synth_sh_rejects(args):
    assert dry(*args).returncode != 0


def test_config_p3_lists_rtl():
    cfg = (ROOT / "synth/config_p3.mk").read_text()
    for f in ("mx_dot", "mx_dot8", "fp32_add", "mx_pe", "mx_tile", "mx_csr", "mx_tile_axi"):
        assert f"/mx/rtl/{f}.sv" in cfg, f
        assert (ROOT / f"rtl/{f}.sv").exists()
    assert not re.search(r"/mx/rtl/\w+_props\.sv", cfg), "properties are not synthesised"
    sdc = (ROOT / "synth/constraint_p3.sdc").read_text()
    assert "MX_CLK_PORT" in sdc and "MX_TOP" in sdc
