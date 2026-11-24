#!/usr/bin/env python3
"""Print selected 1-bit/small signals of a VCD as a per-timestep table (debug aid for formal traces).

usage: tools/vcd_table.py trace.vcd name1 name2 ...   (names match the last path component)
"""
import sys


def main():
    path, names = sys.argv[1], sys.argv[2:]
    ids, scope, vals, rows, t = {}, [], {}, [], None
    for line in open(path):
        tok = line.split()
        if not tok:
            continue
        if tok[0] == "$scope":
            scope.append(tok[2])
        elif tok[0] == "$upscope":
            scope.pop()
        elif tok[0] == "$var":
            ref = tok[4]
            if ref in names and tok[3] not in ids:
                ids[tok[3]] = ref
        elif tok[0].startswith("#"):
            if t is not None:
                rows.append((t, dict(vals)))
            t = int(tok[0][1:])
        elif tok[0][0] in "01xz" and len(tok) == 1:
            if tok[0][1:] in ids:
                vals[ids[tok[0][1:]]] = tok[0][0]
        elif tok[0][0] == "b" and len(tok) == 2 and tok[1] in ids:
            vals[ids[tok[1]]] = str(int(tok[0][1:].replace("x", "0"), 2))
    if t is not None:
        rows.append((t, dict(vals)))
    print("time  " + " ".join(f"{n:>10}" for n in names))
    for t, v in rows:
        print(f"{t:<5} " + " ".join(f"{v.get(n, '-'):>10}" for n in names))


if __name__ == "__main__":
    main()
