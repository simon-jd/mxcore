"""Fail unless a cocotb results.xml has exactly N test cases and none failed. Usage: check_results.py FILE N"""
import sys
import xml.etree.ElementTree as ET

path, n = sys.argv[1], int(sys.argv[2])
cases = ET.parse(path).getroot().iter("testcase")
total = failed = 0
for c in cases:
    total += 1
    bad = c.find("failure") is not None or c.find("error") is not None
    failed += bad
    print(f"  {'FAIL' if bad else 'PASS'} {c.get('name')} ({float(c.get('time', 0)):.1f}s)")
print(f"{path}: {total - failed}/{total} passed (expected {n} tests)")
sys.exit(0 if total == n and failed == 0 else 1)
