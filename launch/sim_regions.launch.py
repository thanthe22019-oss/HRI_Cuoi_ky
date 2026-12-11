"""Show named regions in RViz, optionally starting the warehouse simulator."""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    """Launch the simulation and its saved RViz profile and region markers."""
    share = get_package_share_directory('tb4_voice_control')
    simulation = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(share, 'launch', 'tb4_nav2.launch.py')),
        launch_arguments={'rviz': 'false'}.items(),
        condition=IfCondition(LaunchConfiguration('start_sim')))
    marker = Node(package='tb4_voice_control', executable='region_markers',
                  arguments=['--regions', LaunchConfiguration('regions_file')],
                  output='screen')
    rviz = Node(package='rviz2', executable='rviz2',
                arguments=['-d', os.path.join(share, 'config', 'regions.rviz')],
                parameters=[{'use_sim_time': True}], output='screen')
    return LaunchDescription([
        DeclareLaunchArgument('start_sim', default_value='true', choices=['true', 'false']),
        DeclareLaunchArgument('regions_file', default_value=os.path.join(
            share, 'config', 'regions.yaml')),
        simulation, marker, rviz,
    ])
