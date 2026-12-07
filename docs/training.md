# デモ収録と学習

先に [セットアップと運用](setup.md) の手順で、`make doctor` からカメラとオドメトリを確認します。収録にはROS環境、データ変換と学習にはLeRobot環境を使います。

## デモを1本収録する

通常のキーボードやジョイスティックを使って、人が目的地まで走らせます。収録コマンドは画像、オドメトリ上の速度、操縦者が送ったTwistを受け取ります。目的地の前でゼロ速度の指令も記録し、停止を含む一連の走行を1エピソードとして保存します。操縦中は速度指令が継続して届く状態にします。収録を止めるには Ctrl+C を押します。

研究室の標準キーボード操作を使う場合は、RasPiCatのワークスペースを読み込んだ別端末で起動します。 [標準の手動操作手順](https://cit-autonomous-robot-lab.github.io/raspicat_documentation/document/real_machine/basic_operation/basic_operation/)

```bash
ros2 launch raspicat_bringup teleop.launch.py teleop:=key
```

```bash
make record TASK="Go to the elevator lobby." EPISODE=data/demo_001 FPS=10
```

録画後に `data/demo_001/episode.json` とPNGがあることを確認します。別のエピソードは `EPISODE=data/demo_002` のように新しい名前で収録します。

カメラのトピックが異なる場合は `IMAGE_TOPIC=/camera/live_preview` などを付けます。操縦指令が別トピックなら `TELEOP_TOPIC` を指定します。画像と速度はROSの受信時刻で近い組を採用します。取得周期が足りないときは収録FPSを落とし、エピソード間でそろえてください。学習と評価はエピソード単位で分けます。

## LeRobot形式に変換する

学習マシンで次を実行します。

```bash
python3 -m venv .venv-ml
.venv-ml/bin/python -m pip install -r requirements-ml.txt
.venv-ml/bin/python -m raspicat_smolvla.export_dataset \
  --output data/raspicat360 data/demo_001 data/demo_002
```

## SmolVLAを学習する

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

## メンバー間で引き継ぐ内容

- 学習済みの `pretrained_model/` 一式と、使用した指示文。
- 収録FPS、カメラのトピック、学習と評価に使ったエピソード名、結果のメモ。
- デモデータは研究室内で利用権限のある保存先に置きます。収録画像、重み、学習出力は既定の保存先でGitの管理対象外です。

受け取った側は [学習済みモデルを試す](setup.md#学習済みモデルを試す) から始めます。
