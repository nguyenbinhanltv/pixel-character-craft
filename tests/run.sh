#!/usr/bin/env bash
# Run every test, one process for each group, four at a time. Usage: tests/run.sh [python]
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
PYTHON=${1:-python3}
LOGS=$(mktemp -d)
trap 'rm -r "$LOGS"' EXIT
export PYTHONDONTWRITEBYTECODE=1

"$PYTHON" -c 'import numpy, PIL' || { echo "NumPy and Pillow are needed; pass a Python that has them" >&2; exit 3; }
"$PYTHON" - <<'PY' > "$LOGS/groups"
import unittest

def walk(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from walk(item)
        else:
            yield item

for test in walk(unittest.defaultTestLoader.discover(".")):
    print(test.id())
PY
status=0
xargs -P 4 -n 1 bash -c '"$0" -m unittest "$2" > "$1/$2.log" 2>&1 || { cat "$1/$2.log"; exit 1; }' "$PYTHON" "$LOGS" < "$LOGS/groups" || status=1
echo "$(wc -l < "$LOGS/groups" | tr -d ' ') tests, $([ $status = 0 ] && echo 'all passed' || echo 'some failed')"
exit $status
