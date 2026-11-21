#!/usr/bin/env bash
set -euo pipefail

SCRIPT_PATH="$(readlink -f "${BASH_SOURCE[0]}")"
SCRIPT_DIR="$(dirname "$SCRIPT_PATH")"
source "$SCRIPT_DIR/gesture_paths.sh"
gesture_resolve_paths "$SCRIPT_DIR"
REPO_ROOT="$GESTURE_REPO_ROOT"
PACKAGE_SHARE="$GESTURE_PACKAGE_SHARE"
ROS_SETUP="${ROS_SETUP:-/opt/ros/humble/setup.bash}"
WORKSPACE_SETUP="$REPO_ROOT/install/setup.bash"
VENV_PATH="$REPO_ROOT/.venv-gesture"
MODEL="$REPO_ROOT/.gesture-model/gesture_recognizer.task"
MODEL_SHA="$MODEL.sha256"
CONFIG="$PACKAGE_SHARE/config/gesture.yaml"

for prerequisite in "$ROS_SETUP" "$WORKSPACE_SETUP" "$VENV_PATH/bin/activate" "$MODEL" "$MODEL_SHA" "$CONFIG"; do
    if [[ ! -f "$prerequisite" ]]; then
        echo "Gesture prerequisite not found: $prerequisite" >&2
        echo "Run $REPO_ROOT/scripts/setup_gesture_venv.sh and build the workspace." >&2
        exit 1
    fi
done
if ! (cd "$(dirname "$MODEL")" &&
      sha256sum --check --status "$(basename "$MODEL_SHA")"); then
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
exec ros2 run tb4_voice_control gesture_recognition --config "$CONFIG" \
    --ros-args -p "model_root:=$REPO_ROOT" "$@"
