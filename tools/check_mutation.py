"""Compare a fresh mutation summary with the recorded docs/results/mutation.md.

Usage: check_mutation.py SUMMARY.md [MUTATION.md]
Exit 0 only when:
- the baseline row is clean;
- no fresh row is 'invalid', 'PATCH FAILED' or 'CLASSIFY-FAILED';
- every fresh row matches the recorded row for that run, and every recorded row is in the fresh run.

A phase-2 summary (first line contains 'ARCH=<n>, noprops=<0|1>') is checked against the '## ' section whose
heading ends '(ARCH=n)' or '(ARCH=n, noprops)'. A phase-3 summary (first line contains 'FMT=<n>') is checked
against the heading for that FMT. The recorded phase-3 table has an extra FMT column; the summary does not.
"""
import re
import sys
from pathlib import Path

BAD_RESULTS = ("invalid", "PATCH FAILED", "CLASSIFY-FAILED")


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _is_row(line, cells):
    return line.startswith("| ") and cells and cells[0] not in ("mutant",) and not cells[0].startswith("-")


def rows5(text):
    """Five-column rows keyed by mutant name. The value is the cells rejoined, so spacing in the file does not matter."""
    out = {}
    for line in text.splitlines():
        cells = _cells(line)
        if _is_row(line, cells) and len(cells) == 5:
            out[cells[0]] = " | ".join(cells)
    return out


def rows_fmt(text, fmt):
    """Six-column recorded rows for one FMT, returned in the five-column shape of the summary.

    A FMT cell that is not this run's FMT does not match the summary.
    """
    out = {}
    for line in text.splitlines():
        cells = _cells(line)
        if not _is_row(line, cells) or len(cells) != 6:
            continue
        body = " | ".join([cells[0], *cells[2:]])
        if cells[1] == str(fmt):
            out[cells[0]] = body
        else:
            out[cells[0]] = "FMT " + cells[1] + " | " + body
    return out


def section_arch(md, arch, noprops):
    """Text under '## ' headings ending '(ARCH=a)' or '(ARCH=a, noprops)'."""
    tag = f"(ARCH={arch}, noprops)" if noprops else f"(ARCH={arch})"
    keep, out = False, []
    for line in md.splitlines():
        if line.startswith("## "):
            keep = line.rstrip().endswith(tag)
        elif keep:
            out.append(line)
    return "\n".join(out)


def section_fmt(md, fmt):
    """Text under the heading for this FMT, until the next heading of the same or higher level."""
    head = re.compile(rf"^#{{1,6}}\s.*(?<![0-9])FMT={re.escape(str(fmt))}(?!\d)")
    keep, level, out = False, 0, []
    for line in md.splitlines():
        m = re.match(r"^(#+)\s", line)
        if m:
            if keep and len(m.group(1)) <= level:
                keep = False
            if not keep and head.match(line):
                keep = True
                level = len(m.group(1))
            continue
        if keep:
            out.append(line)
    return "\n".join(out)


def recorded_rows(md, summary):
    first = summary.splitlines()[0] if summary else ""
    arch = re.search(r"ARCH=(\d+), noprops=(\d+)", first)
    if arch:
        body = section_arch(md, arch.group(1), arch.group(2) == "1")
        return rows5(body)
    fmt = re.search(r"(?<![0-9])FMT=(\d+)(?!\d)", first)
    if fmt:
        body = section_fmt(md, fmt.group(1))
        return rows_fmt(body, fmt.group(1))
    return {}


def bad_result(row):
    return any(f"| {word} |" in f"| {row} |" for word in BAD_RESULTS)


def main(argv):
    summary = Path(argv[0]).read_text()
    md_path = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parents[1] / "docs/results/mutation.md"
    md = md_path.read_text()
    got = rows5(summary)
    rec = recorded_rows(md, summary)
    bad = []
    if "baseline" not in got or "| clean (expected) |" not in f"| {got['baseline']} |":
        bad.append("baseline is not clean")
    for name in sorted(set(got) | set(rec)):
        row, rec_row = got.get(name), rec.get(name)
        if row is not None and bad_result(row):
            bad.append(f"{name}: {row}")
        elif row != rec_row:
            bad.append(f"{name}: got [{row}] recorded [{rec_row}]")
    print(summary.splitlines()[0] if summary else "empty summary")
    for item in bad:
        print("MISMATCH", item)
    print(f"{len(got) - len(bad)}/{len(got)} rows match")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
