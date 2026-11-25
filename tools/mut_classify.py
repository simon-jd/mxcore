"""Classify one mutation-run scratch copy. Used by tools/mutation.sh.

Each checker reports a list of failures, [] for a clean run, or None when it produced no usable result (build
failure, missing results, missing formal task line). Any None makes the mutant 'invalid' rather than 'caught', so
a patch that breaks the build cannot inflate the score.

CLI: mut_classify.py NAME SCRATCH_DIR ARCH UVM_TEST... -- FORMAL_TASK...
prints one markdown table row: | name | result | cocotb | uvm | formal |
"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def cocotb_failures(xml_path):
    try:
        root = ET.parse(xml_path).getroot()
    except (OSError, ET.ParseError):
        return None
    cases = list(root.iter("testcase"))
    if not cases:
        return None
    return [c.get("name") for c in cases if c.find("failure") is not None or c.find("error") is not None]


def uvm_failed(log_text):
    if "BUILD FAILED" in log_text:
        return None
    if any(l.startswith("FAIL ") for l in log_text.splitlines()):
        return True
    if any(l.lstrip().startswith("PASS ") for l in log_text.splitlines()):
        return False
    return None


def formal_failures(log_text, tasks):
    status = {}
    for line in log_text.splitlines():
        name, sep, st = line.partition(": ")
        if sep and name in tasks:
            status[name] = st.strip()
    if set(status) != set(tasks):
        return None
    return [t for t in tasks if not status[t].startswith("PASS")]


def classify(name, coc, uvm, frm):
    invalid = coc is None or uvm is None or frm is None
    failed = not invalid and bool(coc or uvm or frm)
    if name == "baseline":
        return "clean (expected)" if not invalid and not failed else "BASELINE FAILS"
    if invalid:
        return "invalid"
    return "caught" if failed else "missed"


def _fmt(x):
    if x is None:
        return "NO RESULT"
    return " ".join(x) if x else "none"


def main(argv):
    name, scratch, arch = argv[0], Path(argv[1]), argv[2]
    sep = argv.index("--")
    uvm_tests, tasks = argv[3:sep], argv[sep + 1:]
    coc = cocotb_failures(scratch / f"build/cocotb/arch{arch}/results.xml")
    uvm = []
    for t in uvm_tests:
        log = scratch / f"uvm_{t}.log"
        r = uvm_failed(log.read_text() if log.exists() else "")
        if r is None:
            uvm = None
            break
        if r:
            uvm.append(t)
    flog = scratch / "formal.log"
    frm = formal_failures(flog.read_text() if flog.exists() else "", tasks)
    print(f"| {name} | {classify(name, coc, uvm, frm)} | {_fmt(coc)} | {_fmt(uvm)} | {_fmt(frm)} |")


if __name__ == "__main__":
    main(sys.argv[1:])
