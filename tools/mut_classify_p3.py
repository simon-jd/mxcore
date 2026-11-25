"""Classify one phase-3 mutation-run scratch copy. Used by tools/mutation_p3.sh; same rules as tools/mut_classify.py
(any checker without a usable result makes the mutant 'invalid', never 'caught').

CLI: mut_classify_p3.py NAME SCRATCH_DIR --cocotb DIR... --uvm TEST... --formal TASK...
  DIR: cocotb output directory under SCRATCH_DIR/build/cocotb (dot8_f1, tile_f0, axi_f2, fp32_add, ...)
  UVM logs: SCRATCH_DIR/uvm_<TEST>.log; formal log: SCRATCH_DIR/formal.log (no tasks: formal not applicable)
prints one markdown table row: | name | result | cocotb | uvm | formal |
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mut_classify import classify, cocotb_failures, formal_failures, uvm_failed, _fmt  # noqa: E402


def split_args(argv):
    groups, cur = {"--cocotb": [], "--uvm": [], "--formal": []}, None
    for a in argv:
        if a in groups:
            cur = a
        else:
            groups[cur].append(a)
    return groups["--cocotb"], groups["--uvm"], groups["--formal"]


def main(argv):
    name, scratch = argv[0], Path(argv[1])
    dirs, uvm_tests, tasks = split_args(argv[2:])
    coc = []
    for d in dirs:
        r = cocotb_failures(scratch / "build/cocotb" / d / "results.xml")
        if r is None:
            coc = None
            break
        coc += [f"{d}:{t}" for t in r]
    uvm = []
    for t in uvm_tests:
        log = scratch / f"uvm_{t}.log"
        r = uvm_failed(log.read_text() if log.exists() else "")
        if r is None:
            uvm = None
            break
        if r:
            uvm.append(t)
    if tasks:
        flog = scratch / "formal.log"
        frm = formal_failures(flog.read_text() if flog.exists() else "", tasks)
        frm_s = _fmt(frm)
    else:
        frm, frm_s = [], "n/a"
    print(f"| {name} | {classify(name, coc, uvm, frm)} | {_fmt(coc)} | {_fmt(uvm)} | {frm_s} |")


if __name__ == "__main__":
    main(sys.argv[1:])
