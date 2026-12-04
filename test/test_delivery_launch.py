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
        return [value]

    def launch_names(values):
        return {
            substitution.variable_name[0].text
            for value in values for substitution in leaves(value)
            if hasattr(substitution, 'variable_name')
        }

    gesture_process = next(
        action for action in processes
        if any('run_gesture_recognition.sh' in getattr(leaf, 'text', '')
               for part in action.cmd for leaf in leaves(part)))
    command_text = [
        leaf.text for part in gesture_process.cmd for leaf in leaves(part)
        if hasattr(leaf, 'text')
    ]
    command_launch_names = launch_names(gesture_process.cmd)
    condition_launch_names = launch_names(
        gesture_process.condition._IfCondition__predicate_expression)
    all_commands = [
        leaf.text for action in processes for part in action.cmd
        for leaf in leaves(part) if hasattr(leaf, 'text')
    ]

    assert declarations['start_gesture'][0].text == 'false'
    assert declarations['gesture_show_window'][0].text == 'false'
    assert 'gesture_show_window' in command_launch_names
    assert 'show_window:=' in command_text
    assert {'gesture_camera_index', 'gesture_model_path', 'gesture_config'} <= declarations.keys()
    assert {'gesture_config', 'gesture_camera_index', 'gesture_model_path'} <= command_launch_names
    assert condition_launch_names == {'start_gesture'}
    assert '--config' in command_text
    assert 'robot_behavior_node' not in all_commands
    assert 'emotion_controller_node' not in all_commands
    assert 'camera_index:=' in command_text
    assert 'model_path:=' in command_text
