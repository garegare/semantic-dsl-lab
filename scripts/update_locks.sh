#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

runtime_venv="$TMP_DIR/runtime-venv"
dev_venv="$TMP_DIR/dev-venv"

normalize_freeze() {
  local freeze_file="$1"
  python3 - "$freeze_file" <<'PY'
from pathlib import Path
import re
import sys

path = Path(sys.argv[1])
lines = path.read_text(encoding="utf-8").splitlines()
normalized: list[str] = []
for line in lines:
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        continue
    if stripped.startswith("-e ") or "@ file://" in stripped:
        continue
    if re.match(r"^semantic-dsl-lab==", stripped):
        continue
    normalized.append(stripped)
for line in sorted(set(normalized), key=str.lower):
    print(line)
PY
}

printf '# Locked runtime dependencies for CI and local reproducible installs.\n' \
  > "$ROOT_DIR/requirements.lock"
python3 -m venv "$runtime_venv"
"$runtime_venv/bin/python" -m pip install --upgrade pip >/dev/null
"$runtime_venv/bin/python" -m pip install -r "$ROOT_DIR/requirements.in" >/dev/null
"$runtime_venv/bin/python" -m pip freeze > "$TMP_DIR/runtime-freeze.txt"
normalize_freeze "$TMP_DIR/runtime-freeze.txt" >> "$ROOT_DIR/requirements.lock"

printf '%s\n\n%s\n' \
  '-r requirements.lock' \
  '# Locked dev/build dependencies for CI and local reproducible installs.' \
  > "$ROOT_DIR/requirements-dev.lock"
python3 -m venv "$dev_venv"
"$dev_venv/bin/python" -m pip install --upgrade pip >/dev/null
"$dev_venv/bin/python" -m pip install -r "$ROOT_DIR/requirements-dev.in" >/dev/null
"$dev_venv/bin/python" -m pip freeze > "$TMP_DIR/dev-freeze.txt"
"$runtime_venv/bin/python" -m pip freeze > "$TMP_DIR/runtime-freeze.txt"
python3 - "$TMP_DIR/runtime-freeze.txt" "$TMP_DIR/dev-freeze.txt" \
  >> "$ROOT_DIR/requirements-dev.lock" <<'PY'
from pathlib import Path
import re
import sys

runtime = {
    line.strip().split("==", 1)[0].lower()
    for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()
    if "==" in line
}
dev_lines = Path(sys.argv[2]).read_text(encoding="utf-8").splitlines()
normalized: list[str] = []
for line in dev_lines:
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        continue
    if stripped.startswith("-e ") or "@ file://" in stripped:
        continue
    if re.match(r"^semantic-dsl-lab==", stripped):
        continue
    if "==" in stripped and stripped.split("==", 1)[0].lower() in runtime:
        continue
    normalized.append(stripped)
for line in sorted(set(normalized), key=str.lower):
    print(line)
PY

echo "Updated requirements.lock and requirements-dev.lock"
