"""Observation and action contract shared by ROS, data export and SmolVLA."""

import math

WIDTH = 320
HEIGHT = 160
IMAGE = "observation.images.camera360"
STATE = "observation.state"
ACTION = "action"
VELOCITY_NAMES = ["linear_x_mps", "angular_z_radps"]


def velocity(values):
    if not isinstance(values, (list, tuple)) or len(values) != 2:
        raise ValueError("Expected [linear_x_mps, angular_z_radps]")
    pair = tuple(float(value) for value in values)
    if not all(math.isfinite(value) for value in pair):
        raise ValueError("Non-finite velocity")
    return pair


def clip(values, max_linear, max_angular):
    linear, angular = velocity(values)
    return (max(-max_linear, min(max_linear, linear)),
            max(-max_angular, min(max_angular, angular)))


def check_policy(config):
    if config.type != "smolvla":
        raise ValueError("Expected a SmolVLA checkpoint")
    expected = {IMAGE: (3, HEIGHT, WIDTH), STATE: (2,)}
    actual = {key: tuple(value.shape) for key, value in config.input_features.items()}
    outputs = {key: tuple(value.shape) for key, value in config.output_features.items()}
    if actual != expected or outputs != {ACTION: (2,)}:
        raise ValueError(f"Checkpoint needs {expected} -> {{'action': (2,)}}. "
                         f"Got {actual} -> {outputs}. Train with RasPiCat data first.")
    if config.n_obs_steps != 1 or config.adapt_to_pi_aloha:
        raise ValueError("Use one observation step and disable ALOHA action adaptation")
