"""Store a ROS demonstration as one timestamped, local episode."""

import json
from pathlib import Path

from .contract import velocity


class Episode:
    def __init__(self, directory, task, fps):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=False)
        self.task = task
        self.fps = fps
        self.count = 0
        self.stream = (self.directory / "frames.jsonl").open("x", encoding="utf-8")

    def add(self, frame, state, action, elapsed, stamp_ns):
        name = f"{self.count:06d}.png"
        line = json.dumps(dict(image=name, state=velocity(state), action=velocity(action),
                               elapsed=elapsed, stamp_ns=stamp_ns), allow_nan=False)
        (self.directory / name).write_bytes(frame)
        self.stream.write(line + "\n")
        self.stream.flush()
        self.count += 1

    def close(self):
        self.stream.close()
        if self.count >= 2:
            marker = self.directory / "episode.json.tmp"
            marker.write_text(json.dumps(dict(task=self.task, fps=self.fps, frames=self.count)) + "\n",
                              encoding="utf-8")
            marker.replace(self.directory / "episode.json")
