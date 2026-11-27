"""tools/mut_classify_p3.py: one phase-3 row. A missing log is invalid, not caught. No formal task is n/a."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
XML_OK = '<testsuites><testsuite><testcase name="a"/><testcase name="b"/></testsuite></testsuites>'
XML_BAD = ('<testsuites><testsuite><testcase name="a"><failure/></testcase><testcase name="b"/>'
           '</testsuite></testsuites>')


def write_xml(scratch, directory, xml):
    path = scratch / "build/cocotb" / directory / "results.xml"
    path.parent.mkdir(parents=True)
    path.write_text(xml)


def classify(scratch, *args):
    return subprocess.run([sys.executable, str(ROOT / "tools/mut_classify_p3.py"), *args],
                          capture_output=True, text=True)


def test_cocotb_failure_is_qualified_with_its_directory(tmp_path):
    write_xml(tmp_path, "axi_f0", XML_BAD)
    write_xml(tmp_path, "tile_f0", XML_OK)
    (tmp_path / "uvm_tile_err_test.log").write_text("  PASS tile_err_test FMT=0 seed=1\n")
    (tmp_path / "formal.log").write_text("tile_prove_f0: PASS\ntile_bmc_f0: PASS\n")
    r = classify(tmp_path, "p3_x", str(tmp_path), "--cocotb", "axi_f0", "tile_f0",
                 "--uvm", "tile_err_test", "--formal", "tile_prove_f0", "tile_bmc_f0")
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "| p3_x | caught | axi_f0:a | none | none |"


def test_uvm_and_formal_failures(tmp_path):
    write_xml(tmp_path, "axi_f1", XML_OK)
    (tmp_path / "uvm_tile_err_test.log").write_text("FAIL tile_err_test FMT=1 seed=1 (rc=1)\n")
    (tmp_path / "formal.log").write_text("tile_prove_f1: FAIL\n")
    r = classify(tmp_path, "p3_x", str(tmp_path), "--cocotb", "axi_f1", "--uvm", "tile_err_test",
                 "--formal", "tile_prove_f1")
    assert r.stdout.strip() == "| p3_x | caught | none | tile_err_test | tile_prove_f1 |"


def test_no_formal_task_is_not_applicable(tmp_path):
    write_xml(tmp_path, "axi_f2", XML_OK)
    (tmp_path / "uvm_t.log").write_text("PASS t FMT=2 seed=1\n")
    r = classify(tmp_path, "baseline", str(tmp_path), "--cocotb", "axi_f2", "--uvm", "t", "--formal")
    assert r.stdout.strip() == "| baseline | clean (expected) | none | none | n/a |"


def test_missing_results_are_invalid(tmp_path):
    (tmp_path / "uvm_t.log").write_text("PASS t\n")
    (tmp_path / "formal.log").write_text("tile_prove_f0: PASS\n")
    r = classify(tmp_path, "p3_x", str(tmp_path), "--cocotb", "axi_f0", "--uvm", "t",
                 "--formal", "tile_prove_f0")
    assert "| p3_x | invalid |" in r.stdout
    assert "NO RESULT" in r.stdout


def test_missing_formal_task_line_is_invalid(tmp_path):
    write_xml(tmp_path, "axi_f0", XML_OK)
    (tmp_path / "uvm_t.log").write_text("PASS t\n")
    (tmp_path / "formal.log").write_text("tile_prove_f0: PASS\n")
    r = classify(tmp_path, "p3_x", str(tmp_path), "--cocotb", "axi_f0", "--uvm", "t",
                 "--formal", "tile_prove_f0", "tile_bmc_f0")
    assert "| p3_x | invalid |" in r.stdout


def test_uvm_build_failure_is_invalid(tmp_path):
    write_xml(tmp_path, "axi_f0", XML_OK)
    (tmp_path / "uvm_t.log").write_text("building FMT=0\nBUILD FAILED rc=1\n")
    r = classify(tmp_path, "baseline", str(tmp_path), "--cocotb", "axi_f0", "--uvm", "t", "--formal")
    assert "| baseline | BASELINE FAILS |" in r.stdout


def test_baseline_with_a_failing_test(tmp_path):
    write_xml(tmp_path, "fp32_add", XML_BAD)
    (tmp_path / "uvm_t.log").write_text("PASS t\n")
    r = classify(tmp_path, "baseline", str(tmp_path), "--cocotb", "fp32_add", "--uvm", "t", "--formal")
    assert r.stdout.strip() == "| baseline | BASELINE FAILS | fp32_add:a | none | n/a |"
