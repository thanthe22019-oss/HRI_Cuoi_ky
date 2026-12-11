"""Run the application against an existing physical-robot Nav2 stack."""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration


def generate_launch_description():
    """Require real-map regions and reuse the shared UI and gesture runtime."""
    share = get_package_share_directory('tb4_voice_control')
    options = (
        ('start_voice_ui', 'true'),
        ('start_gesture', 'false'),
        ('gesture_camera_index', '0'),
        ('gesture_show_window', 'false'),
        ('gesture_model_path', '.gesture-model/gesture_recognizer.task'),
        ('gesture_config', os.path.join(share, 'config', 'gesture.yaml')),
        ('voice_config', os.path.join(share, 'config', 'voice.yaml')),
    )
    voice = ExecuteProcess(
        cmd=[os.path.join(share, 'scripts', 'run_voice_control.sh'),
             '--regions', LaunchConfiguration('regions_file'),
             '--voice-config', LaunchConfiguration('voice_config'),
             '--ros-args', '-p', 'use_sim_time:=false'],
        output='screen', condition=IfCondition(LaunchConfiguration('start_voice_ui')))
    gesture = ExecuteProcess(
        cmd=[os.path.join(share, 'scripts', 'run_gesture_recognition.sh'),
             '--config', LaunchConfiguration('gesture_config'), '--ros-args',
             '-p', ['camera_index:=', LaunchConfiguration('gesture_camera_index')],
             '-p', ['model_path:=', LaunchConfiguration('gesture_model_path')],
             '-p', ['show_window:=', LaunchConfiguration('gesture_show_window')]],
        output='screen', condition=IfCondition(LaunchConfiguration('start_gesture')))
    return LaunchDescription([
        DeclareLaunchArgument('regions_file', description='Regions for the real map'),
        *(DeclareLaunchArgument(name, default_value=default) for name, default in options),
        voice,
        gesture,
    ])
