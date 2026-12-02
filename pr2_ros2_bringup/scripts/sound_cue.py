#!/usr/bin/env python3
"""Plays the launch's sound cues on the speaker (D64).

    sound_cue.py ready [--sound ~/pr2_sounds/ready.wav] [--timeout 30]
        Plays the file through sound_play (the action /sound_play, on c2) and waits until it has
        played; without the file, sound_play's built-in bell (NEEDS_UNPLUGGING). pr2.launch.py runs
        this once all controllers have started. The file stays outside the repository (it need not
        be free to share); the home directory is shared, so c2 finds it at the same path. Any format
        sound_play's GStreamer can decode.

    sound_cue.py on-stop [--device default:CARD=Speaker]
        Waits for SIGINT or SIGTERM, then plays one .wav, at random, from sounds/shutdown/ with
        aplay, straight to the speaker, and exits. sound.launch.py runs this next to sound_play: on
        Ctrl-C, sound_play stops too, so this does not go through it.

A missing sound_play, speaker, aplay or sound is reported and skipped: a cue never stops the launch.
"""
import argparse
import glob
import os
import random
import signal
import subprocess
import sys
import threading

from ament_index_python.packages import get_package_share_directory

PACKAGE = 'pr2_ros2_bringup'
# Below pr2b_run.py's stop timeout (4 s), with the longest sound (3.2 s, sounds/README.md) inside it.
APLAY_TIMEOUT = 3.5


def share(*parts):
    return os.path.join(get_package_share_directory(PACKAGE), *parts)


def ready(sound, timeout):
    """Plays the ready sound, or the built-in bell without it, through sound_play's action."""
    sound = os.path.abspath(os.path.expanduser(sound))
    import rclpy
    from rclpy.action import ActionClient
    from sound_play_msgs.action import SoundRequest as SoundRequestAction
    from sound_play_msgs.msg import SoundRequest

    rclpy.init()
    node = rclpy.create_node('sound_cue')
    client = ActionClient(node, SoundRequestAction, 'sound_play')
    try:
        if not client.wait_for_server(timeout_sec=timeout):
            node.get_logger().warning('sound_play is not running, no ready sound')
            return 0
        goal = SoundRequestAction.Goal()
        if os.path.isfile(sound):
            node.get_logger().info(f'Playing {sound}')
            goal.sound_request = SoundRequest(sound=SoundRequest.PLAY_FILE, command=SoundRequest.PLAY_ONCE,
                                              volume=1.0, arg=sound)
        else:
            node.get_logger().info(f'No {sound}, playing the built-in bell')
            goal.sound_request = SoundRequest(sound=SoundRequest.NEEDS_UNPLUGGING,
                                              command=SoundRequest.PLAY_ONCE, volume=1.0)
        sent = client.send_goal_async(goal)
        rclpy.spin_until_future_complete(node, sent, timeout_sec=timeout)
        handle = sent.result()
        if handle is None or not handle.accepted:
            node.get_logger().warning('sound_play did not accept the ready sound')
            return 0
        rclpy.spin_until_future_complete(node, handle.get_result_async(), timeout_sec=timeout)
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


def on_stop(device):
    """Blocks until SIGINT or SIGTERM, then plays a random shut down sound with aplay."""
    stop = threading.Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: stop.set())
    sounds = sorted(glob.glob(share('sounds', 'shutdown', '*.wav')))
    if not sounds:
        print(f"sound_cue: no shut down sounds in {share('sounds', 'shutdown')}", file=sys.stderr)
    while not stop.wait(1.0):
        pass
    if not sounds:
        return 0
    try:
        subprocess.run(['aplay', '-q', '-D', device, random.choice(sounds)], timeout=APLAY_TIMEOUT, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f'sound_cue: could not play the shut down sound: {error}', file=sys.stderr)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = parser.add_subparsers(dest='mode', required=True)
    r = sub.add_parser('ready', help='play the ready sound now, through sound_play')
    r.add_argument('--sound', default='~/pr2_sounds/ready.wav', help='file (default: %(default)s)')
    r.add_argument('--timeout', type=float, default=30.0, help='seconds to wait for sound_play and the sound')
    s = sub.add_parser('on-stop', help='play a random shut down sound on SIGINT or SIGTERM, with aplay')
    s.add_argument('--device', default='default:CARD=Speaker', help='ALSA device (aplay -L)')
    args = parser.parse_args()
    if args.mode == 'ready':
        return ready(args.sound, args.timeout)
    return on_stop(args.device)


if __name__ == '__main__':
    sys.exit(main())
