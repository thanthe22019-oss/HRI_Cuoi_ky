"""Keep multimodal launch recognition-only and opt-in."""

import importlib.util
from pathlib import Path

from launch.actions import DeclareLaunchArgument, ExecuteProcess


ROOT = Path(__file__).resolve().parents[1]
LAUNCH_FILE = ROOT / 'launch' / 'voice_navigation.launch.py'


def load_description(monkeypatch):
    spec = importlib.util.spec_from_file_location('voice_navigation_launch', LAUNCH_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, 'get_package_share_directory', lambda _: str(ROOT))
    return module.generate_launch_description()


def test_launch_starts_recognizer_not_direct_motion_controller(monkeypatch):
    description = load_description(monkeypatch)
    declarations = {
        action.name: action.default_value
        for action in description.entities
        if isinstance(action, DeclareLaunchArgument)
    }
    processes = [action for action in description.entities
                 if isinstance(action, ExecuteProcess)]

    def leaves(value):
        if isinstance(value, (list, tuple)):
            return [leaf for item in value for leaf in leaves(item)]
        return [getattr(value, 'text', str(value))]

    rendered = ' '.join(
        leaf for action in processes for part in action.cmd for leaf in leaves(part))

    assert declarations['start_gesture'][0].text == 'false'
    assert {
        'gesture_show_window', 'gesture_camera_index', 'gesture_model_path'
    } <= declarations.keys()
    assert 'run_gesture_recognition.sh' in rendered
    assert 'robot_behavior_node' not in rendered
    assert 'emotion_controller_node' not in rendered
    assert 'camera_index:=' in rendered
    assert 'model_path:=' in rendered
