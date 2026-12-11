from glob import glob
import os

from setuptools import find_packages, setup

package_name = 'tb4_voice_control'

setup(
    name=package_name,
    version='0.0.0',
    packages=find_packages(),
    package_data={package_name: ['assets/*.ttf', 'assets/*-LICENSE.txt']},
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        (os.path.join('share', package_name, 'launch'), glob('launch/*.launch.py')),
        (os.path.join('share', package_name, 'config'), glob('config/*.yaml')),
        (os.path.join('share', package_name, 'config'), glob('config/*.rviz')),
        (os.path.join('share', package_name, 'maps'),
            [path for path in glob('maps/*') if os.path.isfile(path)]),
        (os.path.join('share', package_name, 'artifacts'), glob('artifacts/*')),
        (os.path.join('share', package_name, 'scripts'), glob('scripts/*.sh')),
        (os.path.join('share', package_name, 'docs'), glob('docs/*.md')),
        (os.path.join('share', package_name), ['requirements-speech.txt']),
        (os.path.join('share', package_name), ['requirements-gesture.txt']),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='sumika',
    maintainer_email='sumika@todo.todo',
    description='Semantic mapping and multimodal delivery for TurtleBot 4',
    license='Apache-2.0',
    entry_points={
        'console_scripts': [
            'navigate_goals = tb4_voice_control.navigate_goals:main',
            'record_goal = tb4_voice_control.goal_recorder:main',
            'validate_regions = tb4_voice_control.validate_regions:main',
            'map_editor = tb4_voice_control.map_editor:main',
            'render_segmented_map = tb4_voice_control.map_render:main',
            'region_markers = tb4_voice_control.region_markers:main',
            'voice_control = tb4_voice_control.voice_app:main',
            'gesture_recognition = tb4_voice_control.gesture_recognition_node:main',
        ],
    },
)
