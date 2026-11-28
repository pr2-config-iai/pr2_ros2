"""The Prosilica camera (GigE, 10.68.0.20), port of the prosilica group of ROS 1's pr2.launch.

Runs on c1, as in ROS 1, and is off by default, also as in ROS 1 (no-prosilica). By hand:

    ros2 launch pr2_ros2_bringup prosilica.launch.py

The topics are ROS 1's (/prosilica/image_raw, /prosilica/camera_info). The node and its
request_image service are in /prosilica too; in ROS 1 they were in the root namespace.
"""
from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    return LaunchDescription([
        # Camera isn't robust to dropped links, so it should respawn
        Node(package='prosilica_camera', executable='prosilica_node', name='prosilica_driver',
             namespace='prosilica', respawn=True, output='screen',
             parameters=[{
                 'ip_address': '10.68.0.20',
                 'trigger_mode': 'streaming',
                 'frame_id': 'high_def_optical_frame',
             }]),
    ])
