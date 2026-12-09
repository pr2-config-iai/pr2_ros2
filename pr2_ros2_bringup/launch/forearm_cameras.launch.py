"""The forearm cameras (WGE100), port of ROS 1's r_forearm_cam.launch and l_forearm_cam.launch.

Runs on c1, whose eth0 (10.68.0.1) is on the cameras' network (D71). Off by default, as in ROS 1.
pr2.launch.py forearm_cameras:=true starts it with the trigger controllers. By hand, in c1's
container:

    ros2 launch pr2_ros2_bringup forearm_cameras.launch.py [camera_interface:=eth0]

camera_interface is the network interface in the camera URLs: "lan1" in ROS 1, now eth0 on c1. The
driver gives each camera the address in its URL; these are the ones the cameras had (D71). The
topics are ROS 1's (/r_forearm_cam/image_raw, ..., image_proc's in the same namespaces).
"""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, GroupAction, IncludeLaunchDescription
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def forearm_camera(side, address, rotate_180):
    name = side + '_forearm_cam'
    return [
        Node(package='wge100_camera', executable='wge100_camera_node', name=name, respawn=True, output='screen',
             parameters=[{
                 'camera_url': ['name://forearm_' + side + '#', LaunchConfiguration('camera_interface'), '@' + address],
                 'camera': name,
                 'camera_alternate': name,
                 'frame_id': name + '_optical_frame',
                 'imager_rate': 25.0,
                 'ext_trig': False,
                 'rotate_180': rotate_180,
             }]),
        GroupAction([
            IncludeLaunchDescription(
                PathJoinSubstitution([FindPackageShare('image_proc'), 'launch', 'image_proc.launch.py']),
                launch_arguments={'namespace': name}.items()),
        ]),
    ]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('camera_interface', default_value='eth0',
                              description="Network interface of the cameras' network"),
        *forearm_camera('r', '10.68.0.42', False),
        *forearm_camera('l', '10.68.0.41', True),
    ])
