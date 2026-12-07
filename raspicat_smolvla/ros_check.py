"""Read camera and odometry once to verify the RasPiCat ROS connection."""

import argparse
import os
import time

from cv_bridge import CvBridge
from nav_msgs.msg import Odometry
import rclpy
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image

from .contract import velocity


def check(args):
    node = rclpy.create_node("raspicat_smolvla_check")
    received = {}
    node.create_subscription(Image, args.image_topic,
                             lambda msg: received.update(image=msg), qos_profile_sensor_data)
    node.create_subscription(Odometry, args.odom_topic,
                             lambda msg: received.update(odom=msg), qos_profile_sensor_data)
    try:
        deadline = time.monotonic() + 6.0
        while len(received) < 2 and time.monotonic() < deadline:
            rclpy.spin_once(node, timeout_sec=.15)
        print(f"ROS_DOMAIN_ID={os.getenv('ROS_DOMAIN_ID', '0')} "
              f"ROS_LOCALHOST_ONLY={os.getenv('ROS_LOCALHOST_ONLY', '0')}")
        problems = []
        image = received.get("image")
        if image is None:
            problems.append(f"{args.image_topic}: 画像が届きません。カメラの起動、トピック名、ROSドメインを確認してください。")
        else:
            try:
                frame = CvBridge().imgmsg_to_cv2(image, desired_encoding="bgr8")
                height, width = frame.shape[:2]
                if not width or not height:
                    raise ValueError("Empty image")
                print(f"{args.image_topic}: {width}×{height} ({image.encoding})")
            except Exception as error:
                problems.append(f"{args.image_topic}: 画像を変換できませんでした。 {error}")

        odom = received.get("odom")
        if odom is None:
            problems.append(f"{args.odom_topic}: オドメトリが届きません。標準ドライバまたはGazeboを確認してください。")
        else:
            twist = odom.twist.twist
            try:
                linear, angular = velocity((twist.linear.x, twist.angular.z))
                print(f"{args.odom_topic}: {linear:.3f} m/s, {angular:.3f} rad/s")
            except ValueError as error:
                problems.append(f"{args.odom_topic}: {error}")

        print(f"{args.cmd_topic}: publishers={node.count_publishers(args.cmd_topic)}, "
              f"subscribers={node.count_subscribers(args.cmd_topic)}")
        for problem in problems:
            print(problem)
        if not problems:
            print("画像とオドメトリを受信しました。全周画像になっていることは画像ビューアで確認してください。")
        return 1 if problems else 0
    finally:
        node.destroy_node()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image-topic", default="/camera360/image_raw")
    parser.add_argument("--odom-topic", default="/odom")
    parser.add_argument("--cmd-topic", default="/cmd_vel")
    args = parser.parse_args()
    rclpy.init(args=[])
    try:
        return check(args)
    finally:
        rclpy.try_shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
