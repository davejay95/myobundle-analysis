import os
import subprocess
import sys

import numpy as np
import pytest

import myobundle_analysis as ma
from myobundle_analysis import open_recording, FPS, PIXEL_TO_UM_RATIO

# Folder holding the two sample ND2 files, set with MYOBUNDLE_ND2_DIR.
# The real-file tests are skipped when it is unset or the files are absent.
ND2_DIR = os.environ.get("MYOBUNDLE_ND2_DIR", "")
SAMPLES = {
    "C2C12-GCAMP+MN-Chronos+DRG-RCAMP_DIV18_10x_ach_003.nd2": 4684,
    "C2C12-GCAMP+MN-Chronos+DRG-RCAMP_DIV18_10x_glut_2_002.nd2": 4419,
}


def never_asked(*args):
    raise AssertionError("unexpected prompt")


# --------------------------------------------------------------------------
# Real sample files (skipped when absent)
# --------------------------------------------------------------------------
@pytest.mark.parametrize("name,n_frames", SAMPLES.items())
def test_sample_nd2_file_opens_with_calibration_from_the_file(name, n_frames):
    path = os.path.join(ND2_DIR, name)
    if not os.path.isfile(path):
        pytest.skip(f"sample ND2 file not found: {path} (set MYOBUNDLE_ND2_DIR)")

    with open_recording(path, ask_channel=never_asked) as rec:
        assert rec.source_type == "ND2 file"
        assert rec.display_name == name
        assert rec.n_frames == n_frames
        assert rec.shape == (512, 512)
        assert rec.pixel_size_um == pytest.approx(2.486, abs=1e-3)
        assert rec.fps == pytest.approx(15.00, abs=0.005)
        assert rec.metadata["channel"] == "Al488"
        assert rec.metadata["significant_bits"] == 12
        frame0, last = rec.frame(0), rec.frame(n_frames - 1)
        for f in (frame0, last):
            assert f.ndim == 2 and f.dtype == np.uint8 and f.shape == (512, 512)
        assert frame0.max() == 255                        # raw 4095 >> 4
        # Raw metadata for ticket 04: a file-level dict and one event row per frame.
        assert rec.metadata["file"]["attributes"]["bitsPerComponentSignificant"] == 12
        assert len(rec.metadata["frame_metadata"]) == n_frames
        stem = os.path.splitext(name)[0]
        assert os.path.normcase(rec.default_output_dir) == \
            os.path.normcase(os.path.join(ND2_DIR, f"{stem}_results"))


# --------------------------------------------------------------------------
# Stand-in at the ND2 reading boundary (shapes the sample files do not have)
# --------------------------------------------------------------------------
class FakeNd2:
    """Stand-in for the opened ND2 file: the members the loader reads."""

    def __init__(self, sizes=None, channel_names=("Al488",), significant_bits=12,
                 pixel_size_um=2.5, mean_period_ms=50.0, timestamps_ms=(),
                 values=None):
        self.sizes = sizes or {"T": 3, "Y": 4, "X": 5}
        self.channel_names = list(channel_names)
        self.significant_bits = significant_bits
        self.pixel_size_um = pixel_size_um
        self.mean_period_ms = mean_period_ms
        self._timestamps = list(timestamps_ms)
        # values[c][t] is the raw value of every pixel of frame t in channel c.
        self._values = values or [[100 * (t + 1) for t in range(self.sizes["T"])]
                                  for _ in self.channel_names]
        self.closed = False

    def timestamps_ms(self):
        return self._timestamps

    def read(self, t, channel_index):
        return np.full((4, 5), self._values[channel_index][t], np.uint16)

    def file_metadata(self):
        return {"attributes": {"bitsPerComponentSignificant": self.significant_bits}}

    def frame_metadata(self):
        return [{"Time [s]": t * 0.05} for t in range(self.sizes["T"])]

    def close(self):
        self.closed = True


@pytest.fixture
def nd2_file(tmp_path, monkeypatch):
    """Open `scan.nd2` through the loader with the given stand-in."""
    def _open(fake, **kwargs):
        path = tmp_path / "scan.nd2"
        path.write_bytes(b"")
        monkeypatch.setattr(ma, "_open_nd2_source", lambda p: fake)
        return open_recording(str(path), **kwargs)
    return _open


def test_single_channel_is_used_without_a_prompt(nd2_file):
    rec = nd2_file(FakeNd2(), ask_channel=never_asked)

    assert rec.metadata["channel"] == "Al488"
    assert rec.n_frames == 3 and rec.shape == (4, 5)


def test_multi_channel_file_lists_names_and_uses_the_picked_channel(nd2_file):
    fake = FakeNd2(sizes={"T": 2, "C": 2, "Y": 4, "X": 5}, channel_names=["GCaMP", "RCaMP"],
                   significant_bits=8, values=[[10, 11], [20, 21]])
    offered = []

    rec = nd2_file(fake, ask_channel=lambda names: offered.append(names) or "RCaMP")

    assert offered == [["GCaMP", "RCaMP"]]
    assert rec.metadata["channel"] == "RCaMP"
    assert [int(rec.frame(i)[0, 0]) for i in range(2)] == [20, 21]


def test_picking_a_channel_that_does_not_exist_is_an_error_and_closes_the_file(nd2_file):
    fake = FakeNd2(sizes={"T": 2, "C": 2, "Y": 4, "X": 5}, channel_names=["GCaMP", "RCaMP"])

    with pytest.raises(ValueError, match="GCaMP, RCaMP"):
        nd2_file(fake, ask_channel=lambda names: "DAPI")
    assert fake.closed


@pytest.mark.parametrize("dim,word", [("P", "stage positions"), ("Z", "Z planes")])
def test_more_than_one_position_or_z_plane_is_an_error_naming_the_dimension(nd2_file, dim, word):
    fake = FakeNd2(sizes={"T": 3, dim: 2, "Y": 4, "X": 5})

    with pytest.raises(ValueError, match=f"2 {word} \\(ND2 dimension {dim}\\)"):
        nd2_file(fake, ask_channel=never_asked)
    assert fake.closed


@pytest.mark.parametrize("bits,raw,expected", [
    (12, [4095, 2048, 15], [255, 128, 0]),
    (10, [1023, 512, 3], [255, 128, 0]),
    (8, [255, 7, 300], [255, 7, 255]),          # out-of-range raw values are clipped
])
def test_frames_are_scaled_by_the_significant_bit_depth(nd2_file, bits, raw, expected):
    rec = nd2_file(FakeNd2(significant_bits=bits, values=[raw]), ask_channel=never_asked)

    frames = [rec.frame(i) for i in range(3)]
    assert all(f.dtype == np.uint8 for f in frames)
    assert [int(f[0, 0]) for f in frames] == expected


def test_calibration_comes_from_the_file_and_is_printed(nd2_file, capsys):
    rec = nd2_file(FakeNd2(pixel_size_um=1.25, mean_period_ms=40.0), ask_channel=never_asked)

    assert rec.pixel_size_um == 1.25
    assert rec.fps == pytest.approx(25.0)
    out = capsys.readouterr().out
    assert "1.2500 um/px" in out and "25.00 fps" in out
    assert "WARNING" not in out


def test_frame_rate_falls_back_to_per_frame_timestamps(nd2_file):
    fake = FakeNd2(mean_period_ms=None, timestamps_ms=[5.0, 105.0, 205.0])

    rec = nd2_file(fake, ask_channel=never_asked)

    assert rec.fps == pytest.approx(10.0)


def test_missing_calibration_falls_back_to_the_constants_with_warnings(nd2_file, capsys):
    fake = FakeNd2(pixel_size_um=None, mean_period_ms=0.0, timestamps_ms=[])

    rec = nd2_file(fake, ask_channel=never_asked)

    assert rec.pixel_size_um == PIXEL_TO_UM_RATIO
    assert rec.fps == FPS
    out = capsys.readouterr().out
    assert f"WARNING: 'scan.nd2' has no calibrated pixel size; using PIXEL_TO_UM_RATIO = " \
           f"{PIXEL_TO_UM_RATIO:g} um/px" in out
    assert f"WARNING: 'scan.nd2' has no frame interval; using FPS = {FPS:g} fps" in out


def test_closing_the_recording_closes_the_nd2_file(nd2_file):
    fake = FakeNd2()

    with nd2_file(fake, ask_channel=never_asked) as rec:
        rec.frame(2)
        assert not fake.closed
    assert fake.closed


def test_nd2_recording_exposes_raw_file_and_frame_metadata(nd2_file):
    rec = nd2_file(FakeNd2(), ask_channel=never_asked)

    assert rec.metadata["file"] == {"attributes": {"bitsPerComponentSignificant": 12}}
    assert len(rec.metadata["frame_metadata"]) == 3
    assert rec.metadata["significant_bits"] == 12


# --------------------------------------------------------------------------
# Without the nd2 package, and with a file that is not ND2
# --------------------------------------------------------------------------
def test_without_nd2_installed_an_nd2_file_says_to_install_it(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "nd2", None)          # `import nd2` now fails
    path = tmp_path / "scan.nd2"
    path.write_bytes(b"")

    with pytest.raises(ImportError, match="pip install nd2"):
        open_recording(str(path), ask_channel=never_asked)


def test_without_nd2_installed_frame_folders_and_videos_still_open(
        tmp_path, monkeypatch, write_frames, write_video):
    monkeypatch.setitem(sys.modules, "nd2", None)
    folder = write_frames(tmp_path / "rec", {"a_1.png": 1, "a_2.png": 2})
    video = write_video(tmp_path / "movie.avi", [(0, 0, 0), (99, 99, 99)])

    assert open_recording(folder, ask_pattern=lambda names: "").n_frames == 2
    with open_recording(video, ask_fps=lambda fps: fps) as rec:
        assert rec.n_frames == 2


def test_the_module_does_not_import_nd2_until_an_nd2_file_is_opened():
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    code = "import sys, myobundle_analysis; print('nd2' in sys.modules)"

    out = subprocess.run([sys.executable, "-c", code], cwd=repo,
                         capture_output=True, text=True, check=True).stdout

    assert out.strip() == "False"


def test_a_file_that_is_not_nd2_is_a_clear_error(tmp_path):
    pytest.importorskip("nd2")
    path = tmp_path / "scan.ND2"
    path.write_bytes(b"not an nd2 file")

    with pytest.raises(ValueError, match="as an ND2 file"):
        open_recording(str(path), ask_channel=never_asked)
