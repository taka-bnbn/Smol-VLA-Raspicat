SHELL := /bin/bash
.DEFAULT_GOAL := help

ROS_SETUP ?= /opt/ros/humble/setup.bash
ROS_PYTHON ?= /usr/bin/python3
ROS_LOG_DIR ?= $(CURDIR)/outputs/ros
ML_PYTHON ?= .venv-ml/bin/python
IMAGE_TOPIC ?= /camera360/image_raw
ODOM_TOPIC ?= /odom
TELEOP_TOPIC ?= /cmd_vel
CMD_TOPIC ?= /cmd_vel
TASK ?= Go to the elevator lobby.
FPS ?= 10
DEVICE ?= cuda

export ROS_SETUP ROS_PYTHON ROS_LOG_DIR ML_PYTHON IMAGE_TOPIC ODOM_TOPIC TELEOP_TOPIC CMD_TOPIC
export TASK FPS DEVICE EPISODE CHECKPOINT

.PHONY: help doctor record preview drive test smoke

help:
	@printf '%s\n' \
	  'make doctor                        カメラとオドメトリを受信できるか確認' \
	  'make smoke                         模擬ROSトピックで接続を確認' \
	  'make record EPISODE=data/demo_001  手動走行を1本収録' \
	  'make preview CHECKPOINT=...         速度予測を確認' \
	  'make drive CHECKPOINT=...           走行用トピックに速度を出力' \
	  'make test                          Pythonテスト' \
	  '変更できる項目: TASK, IMAGE_TOPIC, ODOM_TOPIC, TELEOP_TOPIC, CMD_TOPIC, FPS, DEVICE'

doctor:
	@mkdir -p "$$ROS_LOG_DIR" && source "$$ROS_SETUP" && "$$ROS_PYTHON" -m raspicat_smolvla.ros_check \
	  --image-topic "$$IMAGE_TOPIC" --odom-topic "$$ODOM_TOPIC" --cmd-topic "$$CMD_TOPIC"

record:
	@test -n "$$EPISODE" || { echo '収録先を EPISODE=data/demo_001 のように指定してください。' >&2; exit 2; }
	@mkdir -p "$$ROS_LOG_DIR" && source "$$ROS_SETUP" && "$$ROS_PYTHON" -m raspicat_smolvla.ros_bridge record \
	  --task "$$TASK" --episode "$$EPISODE" --fps "$$FPS" \
	  --image-topic "$$IMAGE_TOPIC" --odom-topic "$$ODOM_TOPIC" --teleop-topic "$$TELEOP_TOPIC"

preview drive:
	@test -n "$$CHECKPOINT" || { echo '学習済みモデルを CHECKPOINT=checkpoints/raspicat-trained のように指定してください。' >&2; exit 2; }
	@mkdir -p "$$ROS_LOG_DIR" && source "$$ROS_SETUP" && "$$ROS_PYTHON" -m raspicat_smolvla.ros_bridge $@ \
	  --task "$$TASK" --checkpoint "$$CHECKPOINT" --worker-python "$$ML_PYTHON" --device "$$DEVICE" \
	  --image-topic "$$IMAGE_TOPIC" --odom-topic "$$ODOM_TOPIC" $(if $(filter drive,$@),--command-topic "$$CMD_TOPIC")

test:
	@"$$ROS_PYTHON" -m unittest discover -s tests -v

smoke:
	@mkdir -p "$$ROS_LOG_DIR" && source "$$ROS_SETUP" && ROS_DOMAIN_ID=108 ROS_LOCALHOST_ONLY=1 PYTHONPATH="$$PWD:$${PYTHONPATH:-}" \
	  "$$ROS_PYTHON" tests/ros_smoke.py
