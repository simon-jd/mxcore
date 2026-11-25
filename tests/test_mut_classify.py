"""tools/mut_classify.py (independent review M5): build failures are 'invalid', not 'caught'; a formal run that
does not report every task is 'invalid'; the baseline must be clean."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import mut_classify as mc  # noqa: E402

XML_OK = '<testsuites><testsuite><testcase name="a"/><testcase name="b"/></testsuite></testsuites>'
XML_BAD = ('<testsuites><testsuite><testcase name="a"><failure/></testcase><testcase name="b"/>'
           '</testsuite></testsuites>')


def test_cocotb_parse(tmp_path):
    p = tmp_path / "r.xml"
    p.write_text(XML_OK)
    assert mc.cocotb_failures(p) == []
    p.write_text(XML_BAD)
    assert mc.cocotb_failures(p) == ["a"]
    assert mc.cocotb_failures(tmp_path / "missing.xml") is None  # build failed / no results
    p.write_text("<testsuites/>")
    assert mc.cocotb_failures(p) is None  # zero tests is not a pass


def test_formal_parse():
    log = "prove_a1: PASS\nbmc_a1: FAIL\n"
    assert mc.formal_failures(log, ["prove_a1", "bmc_a1"]) == ["bmc_a1"]
    assert mc.formal_failures("prove_a1: PASS\n", ["prove_a1", "bmc_a1"]) is None  # missing task line
    assert mc.formal_failures("", ["prove_a1"]) is None  # crashed before printing
    assert mc.formal_failures("prove_a1: ERROR\n", ["prove_a1"]) == ["prove_a1"]


def test_uvm_parse():
    assert mc.uvm_failed("  PASS directed_test ARCH=1 seed=1\n") is False
    assert mc.uvm_failed("FAIL directed_test ARCH=1 seed=1 (rc=1)\n") is True
    assert mc.uvm_failed("building ARCH=1\nBUILD FAILED rc=1\n") is None
    assert mc.uvm_failed("") is None


def test_classify():
    assert mc.classify("m1", [], [], []) == "missed"
    assert mc.classify("m1", ["test_directed"], [], []) == "caught"
    assert mc.classify("m1", None, [], []) == "invalid"
    assert mc.classify("m1", [], None, []) == "invalid"
    assert mc.classify("m1", [], [], None) == "invalid"
    assert mc.classify("baseline", [], [], []) == "clean (expected)"
    assert mc.classify("baseline", ["x"], [], []) == "BASELINE FAILS"
    assert mc.classify("baseline", None, [], []) == "BASELINE FAILS"
