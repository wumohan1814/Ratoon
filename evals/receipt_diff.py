"""Compare the approved target with an offline readback. Never query a remote."""
import json
from pathlib import Path
import sys


def compare(approved, observed):
    changes = {}
    for key, expected in approved.items():
        if key not in observed or observed[key] is None:
            changes[key] = '无回读'
        elif isinstance(expected, list):
            a, b = set(expected), set(observed[key])
            if a != b:
                changes[key] = {'缺少': sorted(a-b), '多出': sorted(b-a)}
        elif observed[key] != expected:
            changes[key] = [expected, observed[key]]
    return changes


if __name__ == '__main__':
    data = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    for name, case in data.items():
        print(name, json.dumps(compare(case['批准'],case['回读']),ensure_ascii=False))
