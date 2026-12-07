import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import signal

from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
import rclpy
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image
from std_msgs.msg import String

from raspicat_smolvla.export_dataset import read_episode

def stop(process):
    if process.poll() is None:
        process.send_signal(signal.SIGINT)
    assert process.wait(timeout=8) == 0

if os.environ.get("ROS_LOCALHOST_ONLY") != "1" or os.environ.get("ROS_DOMAIN_ID") != "108":
    raise RuntimeError("Run in the isolated test domain: ROS_DOMAIN_ID=108 ROS_LOCALHOST_ONLY=1")
rclpy.init()
node = rclpy.create_node("smol_test")
camera = node.create_publisher(Image, "/camera360/image_raw", 10)
odom = node.create_publisher(Odometry, "/odom", 10)
teleop = node.create_publisher(Twist, "/cmd_vel", 10)
instruction = node.create_publisher(String, "/smolvla/instruction", 1)
predictions = []
node.create_subscription(Twist, "/smolvla/cmd_vel_preview",
                         lambda msg: predictions.append((msg.linear.x, msg.angular.z)), 10)
frame = Image(width=16, height=8, step=48, encoding="rgb8", data=bytes([60,90,150])*128)

def spin(seconds, feed=True):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if feed:
            t = node.get_clock().now().to_msg()
            frame.header.stamp = t
            camera.publish(frame)
            state = Odometry()
            state.header.stamp = t
            state.twist.twist.linear.x = .06
            odom.publish(state)
            command = Twist()
            command.linear.x, command.angular.z = .11, -.12
            teleop.publish(command)
        rclpy.spin_once(node, timeout_sec=.01)
        time.sleep(.025)

doctor = subprocess.Popen([sys.executable, "-m", "raspicat_smolvla.ros_check"],
                          stdout=subprocess.PIPE, text=True)
try:
    deadline = time.monotonic() + 8.
    while doctor.poll() is None and time.monotonic() < deadline:
        spin(.15)
    output, _ = doctor.communicate(timeout=1.)
    assert doctor.returncode == 0 and "16×8 (rgb8)" in output and "0.060 m/s" in output, output
finally:
    if doctor.poll() is None:
        stop(doctor)

with TemporaryDirectory() as root:
    path = Path(root)
    demo = path / "demo"
    common = [sys.executable, "-m", "raspicat_smolvla.ros_bridge"]
    recorder = subprocess.Popen([*common, "record", "--task", "Go straight.",
                                 "--episode", str(demo), "--fps", "10"])
    try:
        spin(2.)
    finally:
        stop(recorder)
    info, frames = read_episode(demo)
    assert info["frames"] >= 8 and frames[-1]["action"] == [.11, -.12]
    assert frames[-1]["state"] == [.06, 0.]
    fake = path / "worker"
    fake.write_text("""#!/usr/bin/env python3
import json, sys
for line in sys.stdin:
    assert json.loads(line)["state"] == [.06, 0.]
    print('{"action":[0.21,-0.5]}', flush=True)
""")
    fake.chmod(0o700)
    preview = subprocess.Popen([*common, "preview", "--task", "Go straight.",
                                "--checkpoint", str(path), "--worker-python", str(fake)])
    try:
        spin(2.)
        assert (.15, -.45) in predictions, predictions
        assert node.count_publishers("/cmd_vel") == 1
        spin(1.2, feed=False)
        assert predictions[-1] == (0., 0.), predictions
        spin(.55)
        assert predictions[-1] == (.15, -.45)
        instruction.publish(String(data=""))
        spin(.5)
        assert predictions[-1] == (0., 0.)
    finally:
        stop(preview)
node.destroy_node()
rclpy.shutdown()
print("PASS: live ROS 2 recording, preview only, clipping, input timeout and blank instruction")
