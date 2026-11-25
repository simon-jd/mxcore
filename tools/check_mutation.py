"""Compare a fresh mutation summary (tools/mutation.sh) with the recorded docs/results/mutation.md.

Usage: check_mutation.py SUMMARY.md [MUTATION.md]
Exit 0 only if the baseline is clean, no row is 'invalid' or 'PATCH FAILED', and every result row of the summary
appears verbatim in MUTATION.md (so the recorded table still describes what the flow produces now), inside the
section whose heading ends '(ARCH=a)' (or '(ARCH=a, noprops)' for a --noprops summary).
"""
import re
import sys
from pathlib import Path


def rows(text):
    out = {}
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("| ") and len(cells) == 5 and cells[0] not in ("mutant",) and not cells[0].startswith("-"):
            out[cells[0]] = " | ".join(cells)
    return out


def section(md, arch, noprops):
    """Text of the '## ' sections recorded for this ARCH: headings ending '(ARCH=a)', or '(ARCH=a, noprops)'."""
    tag = f"(ARCH={arch}, noprops)" if noprops else f"(ARCH={arch})"
    keep, out = False, []
    for line in md.splitlines():
        if line.startswith("## "):
            keep = line.rstrip().endswith(tag)
        elif keep:
            out.append(line)
    return "\n".join(out)


def main(argv):
    summary = Path(argv[0]).read_text()
    md = Path(argv[1] if len(argv) > 1 else Path(__file__).resolve().parents[1] / "docs/results/mutation.md").read_text()
    m = re.search(r"ARCH=(\d), noprops=(\d)", summary.splitlines()[0] if summary else "")
    got = rows(summary)
    rec = rows(section(md, m.group(1), m.group(2) == "1")) if m else {}
    bad = []
    if "baseline" not in got or "| clean (expected) |" not in f"| {got['baseline']} |":
        bad.append("baseline is not clean")
    for name, row in got.items():
        if any(f"| {w} |" in f"| {row} |" for w in ("invalid", "PATCH FAILED")):
            bad.append(f"{name}: {row}")
        elif rec.get(name) != row:
            bad.append(f"{name}: got [{row}] recorded [{rec.get(name)}]")
    print(summary.splitlines()[0] if summary else "empty summary")
    for b in bad:
        print("MISMATCH", b)
    print(f"{len(got) - len(bad)}/{len(got)} rows match")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
