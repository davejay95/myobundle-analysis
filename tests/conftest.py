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
