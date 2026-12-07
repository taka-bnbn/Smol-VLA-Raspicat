# SmolVLA for RasPiCat

RasPiCatをHugging FaceのSmolVLAにつなぐためのROS 2ブリッジです。360度RGB画像、開始時に与える指示、オドメトリの速度から、前進速度と旋回速度を予測します。走行時の推論はJetsonなどのローカル環境で実行します。

```text
360度画像と /odom ── ROS 2ブリッジ ── SmolVLA
                          ↑ 指示             │
                          └── 速度候補 ──────┘
```

標準の `lerobot/smolvla_base` はアーム用のカメラ・状態・行動の構成です。本ブリッジはRasPiCatのデモで学習したチェックポイントを読み込みます。入力は1台の360度カメラと機体の速度、出力は `[linear.x (m/s), angular.z (rad/s)]` です。位置、地図、LiDARはモデルに入力しません。実機ではオドメトリが速度を更新していることを確認してください。

## 1. セットアップ

ROS 2 Humbleが動作するJetsonまたはUbuntu PCでリポジトリを開きます。ROS側には `cv_bridge` とOpenCVが必要です。推論・データ変換・学習はLeRobot 0.4.4の環境を使います。JetsonではJetPackと互換性のあるPyTorch・torchvisionを使用してください。

```bash
cd ~/Documents/Smol-VLA-Raspicat
source /opt/ros/humble/setup.bash
python3 -m venv .venv-ml
.venv-ml/bin/python -m pip install -r requirements-ml.txt
```

ROS側のコマンドはHumbleのシステムPythonで実行します。学習用仮想環境は、推論時にはブリッジが子プロセスとして起動します。

RasPiCat標準ドライバまたはシミュレータと、既存のカメラサーバーを起動します。ROSドメインは各端末で合わせます。RICOHの全周画像を `/camera360/image_raw` に出す構成を既定としています。別トピックで全周映像を配信する場合は、以下のコマンドに `--image-topic <トピック>` を追加します。

```bash
ros2 topic hz /camera360/image_raw
ros2 topic echo /odom --once --field twist.twist
```

## 2. デモを収集

通常のキーボードやジョイスティックを使って、人が目的地まで走らせます。収録コマンドは画像、オドメトリ上の速度、操縦者が送ったTwistを受け取ります。目的地の前でゼロ速度の指令も記録し、停止を含む一連の走行を1エピソードとして保存します。操縦中は速度指令が継続して届く状態にします。収録を止めるには Ctrl+C を押します。

```bash
source /opt/ros/humble/setup.bash
python3 -m raspicat_smolvla.ros_bridge record \
  --task "Go to the elevator lobby." --episode data/demo_001 --fps 10
```

操縦側で別のトピックを使う場合は `--teleop-topic <トピック>` を指定します。画像と速度はROSの受信時刻で近い組を採用します。取得周期が足りないときは収録FPSを落とし、エピソード間でそろえてください。学習と評価はエピソード単位で分けます。

```bash
.venv-ml/bin/python -m raspicat_smolvla.export_dataset \
  --output data/raspicat360 data/demo_001 data/demo_002
```

## 3. 学習

以下は学習経路を通すための短い試験です。学内GPUなどを使う場合は、収録したエピソードを利用権限のある保存先へコピーして、変換と学習をそこで実行します。ベースモデルと画像・言語エンコーダーの重みは初回に取得します。

```bash
.venv-ml/bin/hf download lerobot/smolvla_base --local-dir checkpoints/smolvla_base
.venv-ml/bin/hf download HuggingFaceTB/SmolVLM2-500M-Video-Instruct
.venv-ml/bin/python -m raspicat_smolvla.prepare_checkpoint \
  checkpoints/smolvla_base checkpoints/raspicat-init

.venv-ml/bin/lerobot-train \
  --policy.path=checkpoints/raspicat-init \
  --dataset.repo_id=local/raspicat360 --dataset.root=data/raspicat360 \
  --policy.device=cuda --batch_size=1 --steps=100 --save_freq=100 \
  --policy.push_to_hub=false --wandb.enable=false \
  --output_dir=outputs/raspicat-smoke
```

初期化ディレクトリでは入出力の名前と次元だけを設定します。学習後は `outputs/raspicat-smoke/checkpoints/last/pretrained_model` を使います。Jetsonに移す場合はプロセッサ設定を含む `pretrained_model` ディレクトリ全体をコピーし、同じエンコーダーのキャッシュを用意します。デモで学習した後、開始位置や見え方の異なる場所で評価します。

## 4. 速度予測を確認

```bash
source /opt/ros/humble/setup.bash
python3 -m raspicat_smolvla.ros_bridge preview \
  --checkpoint checkpoints/raspicat-trained \
  --task "Go to the elevator lobby."
```

別端末で `ros2 topic echo /smolvla/cmd_vel_preview` を確認します。`--worker-python` でLeRobot環境のPythonを、`--device cpu` でCPUを指定できます。運用中に指示を変更するときは以下を使います。

```bash
ros2 topic pub --once /smolvla/instruction std_msgs/msg/String \
  "{data: 'Go to the elevator lobby.'}"
```

シミュレータで速度指令を確認したら、`preview` を `drive` に変えると `/cmd_vel` に出力します。標準ドライバのモーター電源は既存の手順で操作します。デフォルトの速度上限は前後0.15 m/s、旋回0.45 rad/sです。カメラ、オドメトリ、推論の更新が途切れたらゼロ速度を出します。同じ速度トピックに別の発行元がいる場合は、発行を中断してエラーを表示します。

## 確認済みの範囲

ROS 2の模擬画像・速度トピックを使う接続テストで録画、予測速度の受信、入力が途切れたときのゼロ速度出力を確認しました。SmolVLAを学習してRasPiCatを走らせるには収録済みデモと学習済みチェックポイントが必要です。

```bash
python3 -m unittest discover -s tests
source /opt/ros/humble/setup.bash
ROS_DOMAIN_ID=108 ROS_LOCALHOST_ONLY=1 PYTHONPATH="$PWD:${PYTHONPATH:-}" python3 tests/ros_smoke.py
```

[SmolVLA公式ガイド](https://huggingface.co/docs/lerobot/main/smolvla)
