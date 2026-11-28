"""The Kinect 2, port of ROS 1's kinect2_bridge.launch (pr2_bringup/config).

ROS 1 ran it on the computer pr2-head, and its include in pr2.launch was commented out. Neither
pr2-head nor a Kinect 2 is on the robot now, so pr2.launch.py does not start this. By hand, on the
computer with the sensor (kinect2_bridge needs libfreenect2, see the README):

    ros2 launch pr2_ros2_bringup kinect2.launch.py [sensor:=<serial>] [calib_path:=<directory>]

The topics are ROS 1's (/kinect2/sd, /kinect2/qhd and /kinect2/hd with images and points).
"""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration, PythonExpression
from launch_ros.actions import ComposableNodeContainer, Node
from launch_ros.descriptions import ComposableNode
from launch_ros.parameter_descriptions import ParameterValue


def bridge(condition, **parameters):
    # A process of its own, so that it can respawn (a component would not be loaded again).
    return Node(
        package='kinect2_bridge', executable='kinect2_bridge', name='kinect2_bridge',
        respawn=True, respawn_delay=2.0, output='screen', condition=IfCondition(condition),
        parameters=[{
            'base_name': 'kinect2',
            'base_name_tf': 'head_mount_kinect2',
            'publish_tf': False,
            'sensor': ParameterValue(LaunchConfiguration('sensor'), value_type=str),
            'depth_method': 'default',
            'fps_limit': -1.0,
            'max_depth': 12.0,
            'min_depth': 0.1,
            'queue_size': 5,
            'worker_threads': 4,
            **parameters,
        }])


def points(resolution):
    ns = '/kinect2/' + resolution
    return ComposableNode(
        package='depth_image_proc', plugin='depth_image_proc::PointCloudXyzrgbNode',
        name='kinect2_points_xyzrgb_' + resolution,
        parameters=[{'queue_size': 5}],
        remappings=[
            ('rgb/camera_info', ns + '/camera_info'),
            ('rgb/image_rect_color', ns + '/image_color_rect'),
            ('depth_registered/image_rect', ns + '/image_depth_rect'),
            ('points', ns + '/points'),
        ])


def generate_launch_description():
    calib_path = LaunchConfiguration('calib_path')
    return LaunchDescription([
        DeclareLaunchArgument('sensor', default_value='', description='Serial number, empty for the first sensor'),
        DeclareLaunchArgument('calib_path', default_value='',
                              description="Directory with a <serial>/calib_*.yaml, empty for kinect2_bridge's own"),
        bridge(PythonExpression(["'", calib_path, "' == ''"])),
        bridge(PythonExpression(["'", calib_path, "' != ''"]),
               calib_path=ParameterValue(calib_path, value_type=str)),
        ComposableNodeContainer(
            package='rclcpp_components', executable='component_container', name='kinect2', namespace='',
            output='screen', composable_node_descriptions=[points(r) for r in ('sd', 'qhd', 'hd')]),
    ])
