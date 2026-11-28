#!/usr/bin/env python3
"""Exits (0) once calibrate_pr2.py has published true on the latched /calibrated topic.

ROS 1 pr2.launch spawned the default controllers with `spawner --wait-for=calibrated`; the ROS 2
spawner has no such option, so pr2.launch.py starts the spawners when this exits (D47). With
`--no-wait` (pr2.launch.py calibrate:=false) it exits at once. Exits 1 when interrupted.
"""
import sys

import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import Bool


def main():
    if '--no-wait' in sys.argv[1:]:
        return 0
    rclpy.init(args=sys.argv)
    node = rclpy.create_node('wait_for_calibrated')
    done = []
    qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)
    node.create_subscription(Bool, 'calibrated', lambda msg: done.append(True) if msg.data else None, qos)
    node.get_logger().info('Waiting for the calibration (true on /calibrated)')
    try:
        while rclpy.ok() and not done:
            rclpy.spin_once(node, timeout_sec=0.5)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    if done:
        node.get_logger().info('Calibrated')
    node.destroy_node()
    rclpy.try_shutdown()
    return 0 if done else 1


if __name__ == '__main__':
    sys.exit(main())
