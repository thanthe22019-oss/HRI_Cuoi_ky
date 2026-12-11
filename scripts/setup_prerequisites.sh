#!/usr/bin/env bash
# Check or install the Ubuntu and Python prerequisites for this project.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODE="${1:---check}"
if [[ $# -gt 1 || ( "$MODE" != '--check' && "$MODE" != '--install' ) ]]; then
    echo "Usage: $0 [--check|--install]" >&2
    exit 2
fi

if [[ ! -r /etc/os-release ]]; then
    echo 'Cannot identify the operating system.' >&2
    exit 1
fi
# shellcheck source=/dev/null
source /etc/os-release
if [[ "${ID:-}" != ubuntu || "${VERSION_ID:-}" != 22.04 ]]; then
    echo 'This installer supports Ubuntu 22.04 and ROS 2 Humble only.' >&2
    exit 1
fi

packages=(
    ros-humble-desktop ros-humble-turtlebot4-desktop ros-humble-turtlebot4-simulator
    ros-humble-navigation2 ros-humble-nav2-bringup ros-humble-slam-toolbox
    ros-humble-teleop-twist-keyboard python3-colcon-common-extensions
    python3.10-venv python3-pip python3-yaml python3-numpy python3-pil
    python3-pyqt5 python3-opencv libportaudio2 alsa-utils curl git
)
missing=()
for package in "${packages[@]}"; do
    if [[ "$(dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null || true)" == installed ]]; then
        echo "[OK] $package"
    else
        echo "[MISSING] $package"
        missing+=("$package")
    fi
done

if [[ "$MODE" == '--install' && ${#missing[@]} -gt 0 ]]; then
    echo 'Installing missing APT packages; sudo may request your Ubuntu password.'
    sudo apt-get update
    sudo apt-get install -y "${missing[@]}"
fi

check_python_requirements() {
    local interpreter="$1" requirements="$2"
    [[ -x "$interpreter" ]] || return 1
    "$interpreter" - "$requirements" <<'PY'
from importlib import metadata
import importlib
from pathlib import Path
import sys
from pip._vendor.packaging.requirements import Requirement

for line in Path(sys.argv[1]).read_text(encoding='utf-8').splitlines():
    line = line.strip()
    if not line or line.startswith('#'):
        continue
    requirement = Requirement(line)
    if requirement.marker and not requirement.marker.evaluate():
        continue
    try:
        version = metadata.version(requirement.name)
    except metadata.PackageNotFoundError:
        raise SystemExit(1)
    if version not in requirement.specifier:
        raise SystemExit(1)

modules = ('google.genai', 'sounddevice') if Path(sys.argv[1]).name == 'requirements-speech.txt' else ('cv2', 'mediapipe')
for module in modules:
    try:
        importlib.import_module(module)
    except Exception:
        raise SystemExit(1)
PY
}

check_gesture_model() {
    local model_dir="$ROOT/.gesture-model"
    [[ -s "$model_dir/gesture_recognizer.task" &&
       -f "$model_dir/gesture_recognizer.task.sha256" ]] || return 1
    (cd "$model_dir" && sha256sum --check --status gesture_recognizer.task.sha256)
}

speech_ready=false
gesture_ready=false
if check_python_requirements "$ROOT/.venv-speech/bin/python" "$ROOT/requirements-speech.txt"; then
    speech_ready=true
    echo '[OK] Speech Python environment'
else
    echo '[MISSING] Speech Python environment'
fi
if check_python_requirements "$ROOT/.venv-gesture/bin/python" "$ROOT/requirements-gesture.txt" && check_gesture_model; then
    gesture_ready=true
    echo '[OK] Gesture Python environment and model'
else
    echo '[MISSING] Gesture Python environment or model'
fi

if [[ "$MODE" == '--install' ]]; then
    if [[ "$speech_ready" != true ]]; then
        "$ROOT/scripts/setup_speech_venv.sh"
        check_python_requirements "$ROOT/.venv-speech/bin/python" "$ROOT/requirements-speech.txt"
    fi
    if [[ "$gesture_ready" != true ]]; then
        if [[ -s "$ROOT/.gesture-model/gesture_recognizer.task" &&
              -f "$ROOT/.gesture-model/gesture_recognizer.task.sha256" ]] && ! check_gesture_model; then
            echo 'Gesture model checksum mismatch; inspect or replace the model before retrying.' >&2
            exit 1
        fi
        "$ROOT/scripts/setup_gesture_venv.sh"
        check_python_requirements "$ROOT/.venv-gesture/bin/python" "$ROOT/requirements-gesture.txt"
        check_gesture_model
    fi
    echo 'Prerequisites installed. Build the workspace as described in README.md.'
elif [[ ${#missing[@]} -gt 0 || "$speech_ready" != true || "$gesture_ready" != true ]]; then
    echo 'Run ./scripts/setup_prerequisites.sh --install to install missing prerequisites.'
    exit 1
else
    echo 'All listed prerequisites are installed.'
fi
