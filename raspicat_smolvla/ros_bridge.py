"""Record ROS 2 demonstrations or run a local SmolVLA checkpoint on RasPiCat."""

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import signal
import time

import cv2
from cv_bridge import CvBridge
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from rclpy.signals import SignalHandlerOptions
from sensor_msgs.msg import Image
from std_msgs.msg import String

from .contract import HEIGHT, WIDTH, clip, velocity
from .episodes import Episode


def pair(twist):
    return velocity((twist.linear.x, twist.angular.z))


class Worker:
    def __init__(self, interpreter, checkpoint, device):
        self.process = subprocess.Popen(
            [str(interpreter), "-u", "-m", "raspicat_smolvla.policy_worker",
             "--checkpoint", str(checkpoint), "--device", device],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8")
        self.pool = ThreadPoolExecutor(max_workers=1)

    def infer(self, image, state, task):
        request = {"image": base64.b64encode(image).decode("ascii"), "state": state, "task": task}
        self.process.stdin.write(json.dumps(request, allow_nan=False) + "\n")
        self.process.stdin.flush()
        response = self.process.stdout.readline()
        if not response:
            raise RuntimeError("SmolVLA worker exited; check its stderr.")
        data = json.loads(response)
        if "error" in data:
            raise RuntimeError(data["error"])
        return velocity(data["action"])

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.pool.shutdown()
        self.process.stdin.close()
        self.process.stdout.close()


class Bridge(Node):
    def __init__(self, args):
        super().__init__("raspicat_smolvla")
        self.args = args
        self.bridge = CvBridge()
        self.frame = None
        self.state = None
        self.command = None
        self.task = args.task
        self.generation = 0
        self.last_image = None
        self.pending = None
        self.latest_action = None
        self.failed = False
        self.warned = False
        self.started_at = time.monotonic()
        self.create_subscription(Image, args.image_topic, self.on_image, qos_profile_sensor_data)
        self.create_subscription(Odometry, args.odom_topic, self.on_odom, qos_profile_sensor_data)
        if args.mode == "record":
            self.episode = Episode(args.episode, args.task, args.fps)
            self.create_subscription(Twist, args.teleop_topic, self.on_teleop, qos_profile_sensor_data)
            self.create_timer(1 / args.fps, self.record)
        else:
            self.worker = Worker(args.worker_python, args.checkpoint, args.device)
            self.output = self.create_publisher(Twist, args.command_topic, 1)
            self.create_subscription(String, args.prompt_topic, self.on_task, 1)
            self.create_timer(0.05, self.drive)

    def on_image(self, message):
        self.frame = time.monotonic(), message

    def on_odom(self, message):
        received = time.monotonic()
        try:
            self.state = received, pair(message.twist.twist)
        except ValueError:
            self.state = None

    def on_teleop(self, message):
        try:
            self.command = time.monotonic(), pair(message)
        except ValueError:
            self.command = None

    def on_task(self, message):
        self.task = message.data.strip()
        self.generation += 1
        self.latest_action = None

    def encode(self, message):
        frame = self.bridge.imgmsg_to_cv2(message, desired_encoding="bgr8")
        h, w = frame.shape[:2]
        scale = min(WIDTH / w, HEIGHT / h)
        width = max(1, round(w * scale))
        height = max(1, round(h * scale))
        frame = cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)
        top = (HEIGHT - height) // 2
        left = (WIDTH - width) // 2
        padded = cv2.copyMakeBorder(frame, top, HEIGHT-height-top, left, WIDTH-width-left,
                                   cv2.BORDER_CONSTANT)
        ok, result = cv2.imencode(".png", padded, [cv2.IMWRITE_PNG_COMPRESSION, 1])
        if not ok:
            raise ValueError("Could not encode camera frame")
        return result.tobytes()

    def observation(self, now):
        if (self.frame is None or self.state is None
                or now - min(self.frame[0], self.state[0]) > self.args.sensor_age
                or abs(self.frame[0] - self.state[0]) > self.args.sample_skew):
            return None
        return self.frame, self.state[1]

    def record(self):
        now = time.monotonic()
        observation = self.observation(now)
        if observation is None or self.command is None or now - self.command[0] > self.args.sensor_age:
            return
        (captured, frame), state = observation
        if self.last_image == captured or abs(captured - self.command[0]) > self.args.sample_skew:
            return
        stamp = frame.header.stamp
        try:
            image = self.encode(frame)
        except (ValueError, RuntimeError, cv2.error) as error:
            self.get_logger().warning(str(error), throttle_duration_sec=2.)
            return
        self.episode.add(image, state, self.command[1], now-self.started_at,
                         stamp.sec * 1_000_000_000 + stamp.nanosec)
        self.last_image = captured

    def publish(self, action):
        message = Twist()
        message.linear.x, message.angular.z = action
        self.output.publish(message)

    def drive(self):
        now = time.monotonic()
        observation = self.observation(now)
        if self.args.mode == "drive" and self.count_publishers(self.output.topic_name) > 1:
            self.failed = True
            if not self.warned:
                self.warned = True
                self.get_logger().error("Another velocity publisher exists. Stop the bridge and remove the conflict.")
            return
        if self.pending is not None:
            future, captured, generation = self.pending
            if future.done():
                self.pending = None
                try:
                    action = future.result()
                except (ValueError, RuntimeError, OSError, KeyError) as error:
                    self.failed = True
                    self.latest_action = None
                    self.get_logger().error(str(error))
                else:
                    if generation == self.generation and now-captured < self.args.action_age:
                        self.latest_action = captured, clip(action, self.args.max_linear, self.args.max_angular)
        if observation is not None and self.task and self.pending is None and not self.failed:
            (captured, frame), state = observation
            if self.last_image != captured:
                try:
                    image = self.encode(frame)
                except (ValueError, RuntimeError, cv2.error) as error:
                    self.get_logger().warning(str(error), throttle_duration_sec=2.)
                else:
                    future = self.worker.pool.submit(self.worker.infer, image, state, self.task)
                    self.pending = future, captured, self.generation
                    self.last_image = captured
        if (self.failed or not self.task or observation is None or self.latest_action is None
                or now-self.latest_action[0] > self.args.action_age):
            self.publish((0., 0.))
        else:
            self.publish(self.latest_action[1])

    def shutdown(self):
        if self.args.mode == "record":
            self.episode.close()
            print(f"Recorded {self.episode.count} frames in {self.episode.directory}", flush=True)
        else:
            if rclpy.ok() and (self.args.mode != "drive" or self.count_publishers(self.output.topic_name) < 2):
                self.publish((0., 0.))
            self.worker.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("record", "preview", "drive"))
    parser.add_argument("--task", required=True, type=str.strip)
    parser.add_argument("--image-topic", default="/camera360/image_raw")
    parser.add_argument("--odom-topic", default="/odom")
    parser.add_argument("--teleop-topic", default="/cmd_vel")
    parser.add_argument("--prompt-topic", default="/smolvla/instruction")
    parser.add_argument("--command-topic")
    parser.add_argument("--episode", type=Path)
    parser.add_argument("--fps", type=int, default=10)
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument("--worker-python", type=Path, default=Path(".venv-ml/bin/python"))
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--sensor-age", type=float, default=.6)
    parser.add_argument("--sample-skew", type=float, default=.15)
    parser.add_argument("--action-age", type=float, default=1.5)
    parser.add_argument("--max-linear", type=float, default=.15)
    parser.add_argument("--max-angular", type=float, default=.45)
    args = parser.parse_args()
    if not args.task or not 1 <= args.fps <= 30:
        parser.error("Expected a nonempty task and an FPS between 1 and 30")
    if not all(0 < value < float("inf") for value in
               (args.sensor_age, args.sample_skew, args.action_age, args.max_linear, args.max_angular)):
        parser.error("Timeouts and speed limits must be positive and finite")
    if args.mode == "record":
        if args.episode is None:
            parser.error("record requires --episode")
    else:
        if args.checkpoint is None or not args.checkpoint.is_dir() or not args.worker_python.is_file():
            parser.error("Prediction requires a local --checkpoint directory and --worker-python interpreter")
        if args.mode == "preview":
            if args.command_topic not in (None, "/smolvla/cmd_vel_preview"):
                parser.error("preview publishes only /smolvla/cmd_vel_preview")
            args.command_topic = "/smolvla/cmd_vel_preview"
        else:
            args.command_topic = args.command_topic or "/cmd_vel"
        args.worker_python = args.worker_python.absolute()

    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)

    def interrupt(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    node = None
    try:
        node = Bridge(args)
        rclpy.spin(node)
    except (KeyboardInterrupt, rclpy.executors.ExternalShutdownException):
        pass
    finally:
        if node is not None:
            node.shutdown()
            node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
