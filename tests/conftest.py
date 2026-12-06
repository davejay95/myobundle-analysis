import os
import sys

import cv2
import numpy as np
import pytest

# Make the single-script module importable from the tests folder.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture
def write_frames():
    """Write synthetic grayscale frames into a folder.

    Takes a folder and a mapping of file name -> pixel value (or array).
    """
    def _write(folder, frames, shape=(20, 30)):
        os.makedirs(folder, exist_ok=True)
        for name, value in frames.items():
            img = value if isinstance(value, np.ndarray) else np.full(shape, value, np.uint8)
            assert cv2.imwrite(os.path.join(folder, name), img), name
        return str(folder)
    return _write


@pytest.fixture
def write_video():
    """Write a small synthetic colour video (MJPG in AVI, or mp4v in MP4/MOV).

    Takes a path and a list of BGR colours, one per frame; returns the path.
    """
    def _write(path, colours, fps=12.0, size=(32, 24)):
        fourcc = "mp4v" if str(path).lower().endswith((".mp4", ".mov")) else "MJPG"
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*fourcc), fps, size, True)
        assert writer.isOpened(), path
        for colour in colours:
            writer.write(np.full((size[1], size[0], 3), colour, np.uint8))
        writer.release()
        return str(path)
    return _write
