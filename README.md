# SmolVLA for RasPiCat

360度RGB映像と指示でRasPiCatを動かすためのROS 2ブリッジです。研究室内で、手動走行のデモ収録、SmolVLAの学習、学習したモデルの速度確認を同じ手順で行えます。実行時の推論はJetsonなどのローカル環境で行います。

| やりたいこと | 最初に読む場所 |
| --- | --- |
| 初めてつなぐ・Gazeboで試す | [セットアップと接続確認](docs/setup.md) |
| 操縦デモを録る・H100で学習する | [デモ収録と学習](docs/training.md) |
| 受け取った学習済みモデルを試す | [プレビューと走行](docs/setup.md#学習済みモデルを試す) |

## 最初の3コマンド

ROS 2 Humble環境で、このリポジトリのトップから実行します。

```bash
make help
make smoke
make doctor
```

`make smoke` は模擬ROSトピックを使う接続テストです。`make doctor` は実際のカメラとRasPiCatまたはGazeboを起動したあとに使います。手元の構成でトピック名が違う場合は `IMAGE_TOPIC=/camera/live_preview` などを付けます。

## 入出力

| 入出力 | 内容 | 既定のトピック |
| --- | --- | --- |
| 観測 | 360度RGB画像 | `/camera360/image_raw` |
| 機体状態 | オドメトリから取得した前進・旋回速度 | `/odom` |
| 指示 | 目的地や動作を指定する文字列 | `/smolvla/instruction` |
| デモ収録 | 操作者が送った前進・旋回速度 | `/cmd_vel` |
| プレビュー | モデルが予測した前進・旋回速度 | `/smolvla/cmd_vel_preview` |
| 走行 | 明示的に走行モードを選んだときの速度指令 | `/cmd_vel` |

標準の `lerobot/smolvla_base` はアーム用です。このリポジトリでは、RasPiCat用に学習した **2次元の速度出力を持つチェックポイント**を使います。

**確認済み**の範囲は、ROS 2 Humbleでの模擬トピックを使ったデモ収録、速度候補の出力、入力断時のゼロ速度です。学習、Jetson上でのSmolVLA推論、実機での自律走行は未検証です。

[SmolVLA公式ガイド](https://huggingface.co/docs/lerobot/main/smolvla)
