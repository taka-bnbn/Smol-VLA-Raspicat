"""Create a local SmolVLA initialization directory for the RasPiCat feature schema."""

import argparse
import json
from pathlib import Path
import shutil
import tempfile

from .contract import ACTION, HEIGHT, IMAGE, STATE, WIDTH


def prepare(source, target):
    source = source.resolve(strict=True)
    config = json.loads((source / "config.json").read_text(encoding="utf-8"))
    if config.get("type") != "smolvla":
        raise ValueError("Expected a local SmolVLA base checkpoint")
    for name in ("model.safetensors", "policy_preprocessor.json", "policy_postprocessor.json"):
        if not (source / name).is_file():
            raise ValueError(f"Missing {name} in {source}")
    config.update(
        input_features={IMAGE: {"type": "VISUAL", "shape": [3, HEIGHT, WIDTH]},
                        STATE: {"type": "STATE", "shape": [2]}},
        output_features={ACTION: {"type": "ACTION", "shape": [2]}},
        n_obs_steps=1,
        adapt_to_pi_aloha=False,
        empty_cameras=0,
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise FileExistsError(target)
    with tempfile.TemporaryDirectory(dir=target.parent) as staging:
        initial = Path(staging) / "initial"
        initial.mkdir()
        for file in source.iterdir():
            if file.name == "config.json" or file.name.startswith("."):
                continue
            if file.is_file():
                if file.suffix == ".safetensors":
                    (initial / file.name).symlink_to(file.resolve(strict=True))
                else:
                    shutil.copyfile(file, initial / file.name)
        (initial / "config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
        (initial / "UNTRAINED_RASPICAT").touch()
        initial.rename(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    prepare(args.source, args.target)


if __name__ == "__main__":
    main()
