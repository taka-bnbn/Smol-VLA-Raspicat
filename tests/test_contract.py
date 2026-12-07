import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from raspicat_smolvla.contract import ACTION, HEIGHT, IMAGE, STATE, WIDTH, check_policy, clip
from raspicat_smolvla.episodes import Episode
from raspicat_smolvla.export_dataset import read_episode
from raspicat_smolvla.prepare_checkpoint import prepare


class ContractTests(unittest.TestCase):
    def test_only_mobile_shape_is_accepted(self):
        config = SimpleNamespace(
            type="smolvla", n_obs_steps=1, adapt_to_pi_aloha=False,
            input_features={IMAGE: SimpleNamespace(shape=(3, HEIGHT, WIDTH)),
                            STATE: SimpleNamespace(shape=(2,))},
            output_features={ACTION: SimpleNamespace(shape=(2,))},
        )
        check_policy(config)
        config.output_features[ACTION].shape = (6,)
        with self.assertRaisesRegex(ValueError, "Train with RasPiCat"):
            check_policy(config)

    def test_nonfinite_velocity_rejected(self):
        with self.assertRaisesRegex(ValueError, "Non-finite"):
            clip((float("nan"), 0), .15, .45)
        self.assertEqual(clip((.5, -.9), .15, .45), (.15, -.45))

    def test_record_and_validate(self):
        with TemporaryDirectory() as root:
            directory = Path(root) / "episode"
            episode = Episode(directory, "Go straight.", 10)
            episode.add(b"image", (0, 0), (.1, 0), .05, 111)
            episode.add(b"image", (.09, 0), (0, 0), .15, 222)
            episode.close()
            metadata, rows = read_episode(directory)
            self.assertEqual(metadata["task"], "Go straight.")
            self.assertEqual(rows[1]["action"], [0., 0.])
            file = directory / "frames.jsonl"
            rows[1]["elapsed"] = .8
            file.write_text("".join(json.dumps(row) + "\n" for row in rows))
            with self.assertRaisesRegex(ValueError, "Recording gap"):
                read_episode(directory)

    def test_prepared_checkpoint_preserves_base_weights(self):
        with TemporaryDirectory() as root:
            source = Path(root) / "base"
            source.mkdir()
            config = {"type": "smolvla", "input_features": {"observation.state": {"shape": [6]}}}
            (source / "config.json").write_text(json.dumps(config))
            for file in ("model.safetensors", "policy_preprocessor.json", "policy_postprocessor.json"):
                (source / file).write_text("base")
            target = Path(root) / "initial"
            prepare(source, target)
            self.assertEqual(json.loads((source / "config.json").read_text()), config)
            self.assertEqual((target / "model.safetensors").resolve(), source / "model.safetensors")
            self.assertTrue((target / "UNTRAINED_RASPICAT").is_file())
            self.assertEqual(json.loads((target / "config.json").read_text())["output_features"][ACTION]["shape"], [2])
