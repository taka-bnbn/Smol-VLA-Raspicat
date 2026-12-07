"""Export recorded ROS episodes to a local LeRobot v3 training dataset."""

import argparse
import json
import math
from pathlib import Path

from .contract import ACTION, HEIGHT, IMAGE, STATE, VELOCITY_NAMES, WIDTH, velocity


def read_episode(folder):
    meta = json.loads((folder / "episode.json").read_text(encoding="utf-8"))
    rows = [json.loads(line) for line in (folder / "frames.jsonl").read_text(encoding="utf-8").splitlines()]
    if len(rows) < 2 or len(rows) != meta["frames"] or meta["fps"] < 1 or not meta["task"].strip():
        raise ValueError(f"Incomplete episode: {folder}")
    for index, row in enumerate(rows):
        if row["image"] != f"{index:06d}.png" or not (folder / row["image"]).is_file():
            raise ValueError(f"Missing frame {index}: {folder}")
        velocity(row["action"])
        velocity(row["state"])
        if not math.isfinite(row["elapsed"]):
            raise ValueError(f"Invalid timestamp: {folder}")
        if index:
            delta = row["elapsed"] - rows[index - 1]["elapsed"]
            if not 0 < delta <= 2.5 / meta["fps"]:
                raise ValueError(f"Recording gap near frame {index}: {folder}")
    return meta, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repo-id", default="local/raspicat360")
    parser.add_argument("episodes", type=Path, nargs="+")
    args = parser.parse_args()
    episodes = [(folder, *read_episode(folder)) for folder in args.episodes]
    fps = episodes[0][1]["fps"]
    if any(meta["fps"] != fps for _, meta, _ in episodes):
        parser.error("All episodes must be recorded with the same FPS")

    import numpy as np
    from PIL import Image
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    features = {
        IMAGE: {"dtype": "image", "shape": (HEIGHT, WIDTH, 3), "names": ["height", "width", "channels"]},
        STATE: {"dtype": "float32", "shape": (2,), "names": VELOCITY_NAMES},
        ACTION: {"dtype": "float32", "shape": (2,), "names": VELOCITY_NAMES},
    }
    dataset = LeRobotDataset.create(repo_id=args.repo_id, root=args.output, fps=fps,
                                    features=features, robot_type="raspicat", use_videos=False)
    try:
        for folder, meta, rows in episodes:
            for row in rows:
                with Image.open(folder / row["image"]) as image:
                    if image.size != (WIDTH, HEIGHT):
                        raise ValueError(f"Unexpected image size: {folder / row['image']}")
                    rgb = np.array(image.convert("RGB"))
                dataset.add_frame({IMAGE: rgb, STATE: np.asarray(row["state"], dtype=np.float32),
                                   ACTION: np.asarray(row["action"], dtype=np.float32), "task": meta["task"]})
            dataset.save_episode()
    finally:
        dataset.finalize()


if __name__ == "__main__":
    main()
