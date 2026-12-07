"""Offline SmolVLA inference in a separate LeRobot Python environment."""

import argparse
import base64
from contextlib import redirect_stdout
from io import BytesIO
import json
import os
from pathlib import Path
import sys

from .contract import HEIGHT, IMAGE, STATE, WIDTH, check_policy, velocity


def run(args, output):
    import numpy as np
    from PIL import Image
    import torch
    from lerobot.configs.policies import PreTrainedConfig
    from lerobot.policies.factory import make_pre_post_processors
    from lerobot.policies.smolvla.modeling_smolvla import SmolVLAPolicy

    checkpoint = args.checkpoint.resolve(strict=True)
    if (checkpoint / "UNTRAINED_RASPICAT").exists():
        raise ValueError("Use the exported checkpoint after training on RasPiCat demonstrations.")
    path = str(checkpoint)
    config = PreTrainedConfig.from_pretrained(path, local_files_only=True)
    check_policy(config)
    config.device = args.device
    policy = SmolVLAPolicy.from_pretrained(path, config=config, local_files_only=True)
    policy.to(args.device).eval()
    preprocess, postprocess = make_pre_post_processors(
        policy.config, pretrained_path=path,
        preprocessor_overrides={"device_processor": {"device": args.device}},
        postprocessor_overrides={"device_processor": {"device": "cpu"}},
    )

    for line in sys.stdin:
        try:
            request = json.loads(line)
            frame = Image.open(BytesIO(base64.b64decode(request["image"], validate=True)))
            if frame.size != (WIDTH, HEIGHT):
                raise ValueError(f"Expected {WIDTH}x{HEIGHT} image")
            rgb = np.array(frame.convert("RGB"), copy=True)
            observation = {
                IMAGE: torch.from_numpy(rgb).permute(2, 0, 1).float().div_(255),
                STATE: torch.tensor(velocity(request["state"]), dtype=torch.float32),
                "task": request["task"],
            }
            with torch.inference_mode():
                policy.reset()
                action = postprocess(policy.select_action(preprocess(observation)))
            pair = velocity(action.detach().cpu().reshape(-1).tolist())
            result = {"action": pair}
        except Exception as error:
            result = {"error": str(error)}
        print(json.dumps(result, allow_nan=False), file=output, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", required=True, type=Path)
    parser.add_argument("--device", default="cuda")
    args = parser.parse_args()
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    with redirect_stdout(sys.stderr):
        run(args, sys.__stdout__)


if __name__ == "__main__":
    main()
