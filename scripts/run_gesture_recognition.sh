#!/usr/bin/env bash
set -euo pipefail

SCRIPT_PATH="$(readlink -f "${BASH_SOURCE[0]}")"
SCRIPT_DIR="$(dirname "$SCRIPT_PATH")"
SOURCE_CANDIDATE="$(cd "$SCRIPT_DIR/.." && pwd)"
if [[ -f "$SOURCE_CANDIDATE/setup.py" ]]; then
    REPO_ROOT="$SOURCE_CANDIDATE"
else
    PACKAGE_PREFIX="$(cd "$SCRIPT_DIR/../../.." && pwd)"
    REPO_ROOT="${TB4_VOICE_CONTROL_ROOT:-$(cd "$PACKAGE_PREFIX/.." && pwd)}"
fi
ROS_SETUP="${ROS_SETUP:-/opt/ros/humble/setup.bash}"
WORKSPACE_SETUP="$REPO_ROOT/install/setup.bash"
VENV_PATH="$REPO_ROOT/.venv-gesture"
MODEL="$REPO_ROOT/.gesture-model/gesture_recognizer.task"
MODEL_SHA="$MODEL.sha256"

for prerequisite in "$ROS_SETUP" "$WORKSPACE_SETUP" "$VENV_PATH/bin/activate" "$MODEL" "$MODEL_SHA"; do
    if [[ ! -f "$prerequisite" ]]; then
        echo "Gesture prerequisite not found: $prerequisite" >&2
        echo "Run $REPO_ROOT/scripts/setup_gesture_venv.sh and build the workspace." >&2
        exit 1
    fi
done
if ! sha256sum --check --status "$MODEL_SHA"; then
    echo "Gesture model checksum mismatch: $MODEL" >&2
    exit 1
fi
set +u
source "$ROS_SETUP"
source "$WORKSPACE_SETUP"
source "$VENV_PATH/bin/activate"
set -u
VENV_SITE="$("$VENV_PATH/bin/python" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"
export PYTHONPATH="$VENV_SITE${PYTHONPATH:+:$PYTHONPATH}"
exec ros2 run tb4_voice_control gesture_recognition "$@"
