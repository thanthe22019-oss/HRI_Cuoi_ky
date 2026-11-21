#!/usr/bin/env bash
set -euo pipefail

SCRIPT_PATH="$(readlink -f "${BASH_SOURCE[0]}")"
SCRIPT_DIR="$(dirname "$SCRIPT_PATH")"
source "$SCRIPT_DIR/gesture_paths.sh"
gesture_resolve_paths "$SCRIPT_DIR"
REPO_ROOT="$GESTURE_REPO_ROOT"
PACKAGE_SHARE="$GESTURE_PACKAGE_SHARE"
VENV_PATH="$REPO_ROOT/.venv-gesture"
MODEL_DIR="$REPO_ROOT/.gesture-model"
MODEL="$MODEL_DIR/gesture_recognizer.task"
MODEL_URL="https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task"

python3 -m venv --system-site-packages "$VENV_PATH"
"$VENV_PATH/bin/python" -m pip install -r "$PACKAGE_SHARE/requirements-gesture.txt"
mkdir -p "$MODEL_DIR"
if [[ ! -s "$MODEL" ]]; then
    curl --fail --location --silent --show-error "$MODEL_URL" --output "$MODEL"
fi
"$VENV_PATH/bin/python" - "$MODEL" "$MODEL_URL" <<'PY'
import hashlib
import json
from pathlib import Path
import sys
model, url = Path(sys.argv[1]), sys.argv[2]
digest = hashlib.sha256(model.read_bytes()).hexdigest()
model.with_suffix(model.suffix + '.sha256').write_text(
    f'{digest}  {model.name}\n', encoding='ascii')
model.with_suffix(model.suffix + '.metadata.json').write_text(
    json.dumps({'source': url, 'sha256': digest}, indent=2) + '\n',
    encoding='utf-8')
print(f'MediaPipe model SHA-256: {digest}')
PY
"$VENV_PATH/bin/python" -c 'import mediapipe; print("MediaPipe import: OK")'
echo "Gesture environment ready: $VENV_PATH"
echo "Run: $REPO_ROOT/scripts/run_gesture_recognition.sh"
