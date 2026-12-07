# セットアップと運用

## リポジトリを取得する

アクセス権のあるGitHubアカウントで作業します。既存のクローンがあれば、そのディレクトリを使います。

```bash
git clone git@github.com:taka-bnbn/Smol-VLA-Raspicat.git
cd Smol-VLA-Raspicat
```

| 機器 | 役割 |
| --- | --- |
| RasPiCatまたはGazebo | 標準ドライバで `/odom` を配信し、`/cmd_vel` を受信 |
| JetsonまたはUbuntu PC | ROSブリッジ、カメラ画像取得、速度予測 |
| 学習用GPUマシン | LeRobot形式への変換と学習 |

ROS側はUbuntu 22.04とROS 2 Humbleを想定しています。依存パッケージが足りないときは、ROS側のマシンでインストールします。

```bash
sudo apt install make python3-venv python3-opencv ros-humble-cv-bridge
make test
make smoke
```

`make smoke` はROSドメイン108とローカル通信を使う模擬テストです。学習済みモデルや実機接続を用意する前に実行できます。

## Gazeboまたは実機を起動する

ROSコマンドを実行する端末では `source /opt/ros/humble/setup.bash` を実行し、同じ実験の端末間で `ROS_DOMAIN_ID` をそろえます。別のロボットと並行して使う場合は、研究室内で割り当てられたドメインを使ってください。

### Gazeboの場合

研究室のRasPiCatシミュレータを起動し、既存の360度カメラオーバーレイと合成ノードを使います。下記は従来のワークスペース名で導入済みの場合の例です。実際の配置に合わせてパスを読み替えます。各端末で環境を読み込んでから、Gazeboと合成ノードを別々に起動します。

```bash
source /opt/ros/humble/setup.bash
source ~/raspicat2/install/setup.bash
source ~/raspicat2/camera360_install/setup.bash
source ~/Graduation_research/selective-vla-navigation/install/setup.bash
export ROS_DOMAIN_ID=96 ROS_LOCALHOST_ONLY=1
```

```bash
# Gazeboの端末
ros2 launch raspicat_gazebo raspicat_with_iscas_museum.launch.py rviz:=false
```

```bash
# 360度画像合成の端末
ros2 run selective_vla_navigation sim_panorama_node --ros-args \
  --params-file ~/Graduation_research/selective-vla-navigation/config/sim_360.yaml
```

シミュレータ本体とカメラの導入は研究室の既存手順を参照してください。SmolVLAを起動する端末にもドメイン96とローカル通信の設定を入れます。 [研究室のシミュレータ手順](https://cit-autonomous-robot-lab.github.io/raspicat_documentation/document/simulator/raspicat_simulator/) · [360度カメラとシミュレーションの手順](https://github.com/taka-bnbn/raspicat-360-vla/blob/main/docs/ros_workflows.md)

### 実機の場合

RasPiCat標準ドライバを起動し、Jetson側のカメラサーバーからRICOHの全周画像を配信します。JetsonとRasPiCatが別マシンの場合は `ROS_LOCALHOST_ONLY=0` で通信します。標準ドライバの起動、操縦、電源操作は既存手順に従います。以前の実験GUI用カメラサーバーを起動すると、配信先は `/camera/live_preview` になります。 [研究室のRasPiCat実機操作](https://cit-autonomous-robot-lab.github.io/raspicat_documentation/document/real_machine/basic_operation/basic_operation/) · [RICOHカメラの起動手順](https://github.com/taka-bnbn/raspicat-360-vla/blob/main/docs/experiment_gui.md#jetson)

## カメラとオドメトリを確認する

```bash
make doctor
```

全周画像が別名で配信されている場合は、以降の `make` コマンドにも同じ指定を付けます。下記は既存の実験GUIと同じカメラサーバーを使う例です。

```bash
make doctor IMAGE_TOPIC=/camera/live_preview
ros2 run rqt_image_view rqt_image_view /camera/live_preview
```

映像の左右に機体の周囲が一周分入っているかを確認します。`/camera/color/image_raw` などの名前でも、カメラサーバーの設定によって正面だけの場合と全周の場合があります。

## 学習済みモデルを試す

カメラとオドメトリを受信できたら、学習した `pretrained_model` ディレクトリを `checkpoints/raspicat-trained` に配置し、まず速度プレビューを起動します。重みがない場合は [デモ収録と学習](training.md) へ進みます。

```bash
python3 -m venv .venv-ml
.venv-ml/bin/python -m pip install -r requirements-ml.txt
.venv-ml/bin/hf download HuggingFaceTB/SmolVLM2-500M-Video-Instruct

make preview CHECKPOINT=checkpoints/raspicat-trained TASK="Go to the elevator lobby."
```

JetsonではJetPackと互換性のあるPyTorchとtorchvisionを使います。CUDAを使わずに確認するときは `DEVICE=cpu`、既存のPython環境を使うときは `ML_PYTHON=/path/to/venv/bin/python` を付けます。推論はローカルの重みとキャッシュを読み込みます。

別端末で速度候補を確認します。

```bash
ros2 topic echo /smolvla/cmd_vel_preview
```

モデルを再起動せずに指示を変更できます。

```bash
ros2 topic pub --once /smolvla/instruction std_msgs/msg/String \
  "{data: 'Go to the elevator lobby.'}"
```

Gazeboで速度出力を確認できたら、操縦ノードや他の制御ノードを終了し、走行用トピックに出力します。既定値は `/cmd_vel` です。実機では研究室の手順でモーター電源を操作します。

```bash
ros2 topic info -v /cmd_vel
make drive CHECKPOINT=checkpoints/raspicat-trained TASK="Go to the elevator lobby."
```

速度上限の既定値は前後0.15 m/s、旋回0.45 rad/sです。画像やオドメトリ、推論が途切れるとゼロ速度になります。同じ速度トピックに別の発行元がいる場合は出力を中断します。走行を終えるときはブリッジを `Ctrl+C` で終了し、標準ドライバの手順でモーター電源を切ります。

## トラブル時に確認すること

| 症状 | 確認 |
| --- | --- |
| 画像だけ受信できない | 画像トピック名を `ros2 topic list` で確認し、`IMAGE_TOPIC` に指定 |
| カメラとオドメトリの両方が受信できない | 端末ごとの `ROS_DOMAIN_ID`、`ROS_LOCALHOST_ONLY`、ドライバ起動を確認 |
| 収録中にフレームが飛ぶ | `ros2 topic hz` で画像・オドメトリ・操縦指令を確認し、収録FPSを落とす |
| チェックポイントの入出力が合わない | RasPiCat用の学習済み `pretrained_model` を指定 |
| デバイスやキャッシュのエラー | 推論環境から `torch.cuda.is_available()` とエンコーダーのキャッシュを確認 |
| 速度候補がゼロのまま | カメラとオドメトリの更新、タスク文字列、推論ログを確認 |
| 走行用トピックに出力されない | `ros2 topic info -v /cmd_vel` で他の速度発行元を確認し、停止してから再起動 |
