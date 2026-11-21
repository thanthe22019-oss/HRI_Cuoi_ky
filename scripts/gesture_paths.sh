#!/usr/bin/env bash

gesture_resolve_paths() {
    local script_dir="$1"
    local source_candidate prefix candidate
    source_candidate="$(cd "$script_dir/.." && pwd)"
    if [[ -f "$source_candidate/setup.py" ]]; then
        GESTURE_REPO_ROOT="${TB4_VOICE_CONTROL_ROOT:-$source_candidate}"
        GESTURE_PACKAGE_SHARE="$GESTURE_REPO_ROOT"
        return
    fi

    GESTURE_PACKAGE_SHARE="$(cd "$script_dir/.." && pwd)"
    if [[ -n "${TB4_VOICE_CONTROL_ROOT:-}" ]]; then
        GESTURE_REPO_ROOT="$TB4_VOICE_CONTROL_ROOT"
        return
    fi

    if [[ -n "${COLCON_PREFIX_PATH:-}" ]]; then
        IFS=: read -r -a prefixes <<< "$COLCON_PREFIX_PATH"
        for candidate in "${prefixes[@]}"; do
            [[ -n "$candidate" ]] || continue
            if [[ "$(basename "$candidate")" == tb4_voice_control ]]; then
                prefix="$(cd "$candidate" && pwd)"
                GESTURE_REPO_ROOT="$(cd "$prefix/../.." && pwd)"
                return
            fi
            if [[ -f "$candidate/setup.bash" ]]; then
                prefix="$(cd "$candidate" && pwd)"
                GESTURE_REPO_ROOT="$(cd "$prefix/.." && pwd)"
                return
            fi
        done
    fi

    prefix="$(cd "$script_dir/../../.." && pwd)"
    if [[ "$(basename "$prefix")" == tb4_voice_control ]]; then
        GESTURE_REPO_ROOT="$(cd "$prefix/../.." && pwd)"
    else
        GESTURE_REPO_ROOT="$(cd "$prefix/.." && pwd)"
    fi
}
