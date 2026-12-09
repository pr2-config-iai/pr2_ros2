#!/usr/bin/env python3
"""Activates the default controllers and stops calibrate_pr2.py's hold controllers in one switch (D69).

    hand_over_controllers.py CONTROLLER...

pr2.launch.py loads and configures the default controllers with `spawner --inactive` and runs this
once every spawner has exited. calibrate_pr2.py --keep_holding leaves its hold controllers active
after a calibration (<joint>_position_controller for the torso and the arms' upper four joints),
so the arms and the torso are never without a controller: the controller manager deactivates the
holds and activates the defaults in the same control cycle.

- One STRICT switch: activate every given controller that is inactive, deactivate the active holds
  of those controllers. Then the holds are unloaded.
- If that switch fails, each controller is switched on its own with its holds, so one bad controller
  does not keep the others from starting. A hold whose controller did not start stays active and
  keeps its joint where it is.
- Exits 0 when every given controller is active at the end, 1 otherwise (naming them).
"""
import sys

import rclpy
from controller_manager.controller_manager_services import list_controllers, switch_controllers, unload_controller
from controller_manager_msgs.srv import SwitchController

CONTROLLER_MANAGER = '/controller_manager'
STRICT = SwitchController.Request.STRICT
ARM_HOLD_JOINTS = ['shoulder_pan', 'elbow_flex', 'upper_arm_roll', 'shoulder_lift']  # calibrate_pr2.py's hold_position
HOLDS = {  # default controller -> the hold controllers it takes over from
    'r_arm_velocity_controller': ['r_%s_position_controller' % j for j in ARM_HOLD_JOINTS],
    'l_arm_velocity_controller': ['l_%s_position_controller' % j for j in ARM_HOLD_JOINTS],
    'torso_velocity_controller': ['torso_lift_position_controller'],
}


def states(node):
    return {c.name: c.state for c in list_controllers(node, CONTROLLER_MANAGER).controller}


def switch(node, activate, deactivate):
    try:
        return switch_controllers(node, CONTROLLER_MANAGER, deactivate, activate, STRICT, False, 5.0).ok
    except Exception as e:
        node.get_logger().error('Switching controllers (activate %s, deactivate %s): %s' % (activate, deactivate, e))
        return False


def unload(node, names):
    for name in names:
        try:
            unload_controller(node, CONTROLLER_MANAGER, name)
        except Exception as e:
            node.get_logger().error('Unloading %s: %s' % (name, e))


def main():
    rclpy.init(args=sys.argv)
    node = rclpy.create_node('hand_over_controllers')
    controllers = rclpy.utilities.remove_ros_args(sys.argv)[1:]
    log = node.get_logger()
    try:
        state = states(node)
        to_activate = [c for c in controllers if state.get(c) == 'inactive']

        def holds_of(c):
            return [h for h in HOLDS.get(c, []) if state.get(h) == 'active']

        holds = [h for c in to_activate for h in holds_of(c)]
        if to_activate:
            if switch(node, to_activate, holds):
                log.info('Activated %s%s' % (', '.join(to_activate),
                                            ', in place of ' + ', '.join(holds) if holds else ''))
                unload(node, holds)
            else:
                log.warning('Activating them together failed; one at a time')
                for c in to_activate:
                    if switch(node, [c], holds_of(c)):
                        log.info('Activated %s%s' % (c, ', in place of ' + ', '.join(holds_of(c)) if holds_of(c) else ''))
                        unload(node, holds_of(c))
                    else:
                        log.error('Could not activate %s' % c)

        state = states(node)
        for h in sorted(h for hs in HOLDS.values() for h in hs if state.get(h) == 'active'):
            log.warning('%s is still active and holds its joint where it is' % h)
        not_active = [c for c in controllers if state.get(c) != 'active']
        if not_active:
            log.error('Not active: %s' % ', '.join(not_active))
        return 1 if not_active else 0
    except KeyboardInterrupt:
        return 1
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    sys.exit(main())
