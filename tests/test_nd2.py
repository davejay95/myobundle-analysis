import io
import json
import os
import subprocess
import sys

import numpy as np
import pandas as pd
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


# --------------------------------------------------------------------------
# Metadata outputs (ticket 04)
# --------------------------------------------------------------------------
class RichFakeNd2(FakeNd2):
    """Stand-in whose metadata looks like the sample files' (NumPy values,
    nested parts, a named tuple, and the garbled µ some files show)."""

    def file_metadata(self):
        return {
            "sizes": dict(self.sizes),
            "attributes": {"bitsPerComponentSignificant": self.significant_bits,
                           "bitsPerComponentInMemory": 16},
            "experiment": [{"type": "TimeLoop", "count": self.sizes["T"],
                            "parameters": {"periodDiff": {"avg": np.float64(50.0)}}}],
            "channels": [{"channel": {"name": "Al488", "color": Colour(0, 255, 0)},
                          "microscope": {"objectiveNumericalAperture": 0.45,
                                         "objectiveName": "Plan Apo λ 10x"},
                          "volume": {"axesCalibrated": (True, True, False)}}],
            "voxel_size": {"x": 2.5, "y": 2.5, "z": 1.0},
            "text_info": {"description": "Metadata:\r\nCamera Name: Nikon A1plus\r\n"
                                         "Numerical Aperture: 0.45\r\n",
                          "date": "5/15/2026  4:03:47 PM"},
            "metadata": {"contents": {"frameCount": self.sizes["T"]}},
            "unstructured_metadata": {"Pinhole [�m]": np.array([44.7, 1.0])},
        }

    def frame_metadata(self):
        return [{"Time [s]": 0.112 + 0.05 * t, "Index": t,
                 "Laser Power; 2.channel [%]": np.float64(20.0),
                 "High Voltage; 2.channel": np.int32(30),
                 "X Coord [�m]": np.float64(-2152.2),
                 "PFS Status": np.int32(3)} for t in range(self.sizes["T"])]


Colour = __import__("collections").namedtuple("Colour", "r g b")


def test_metadata_json_holds_file_metadata_and_frame_table_with_readable_mu(nd2_file, tmp_path):
    rec = nd2_file(RichFakeNd2(), ask_channel=never_asked)
    out = tmp_path / "out"
    out.mkdir()

    ma.write_nd2_metadata(rec, str(out))

    with open(out / "scan_nd2_metadata.json", encoding="utf-8") as fh:
        data = json.load(fh)
    for part in ("attributes", "experiment", "channels", "voxel_size", "text_info",
                 "metadata", "unstructured_metadata"):
        assert part in data
    assert data["experiment"][0]["parameters"]["periodDiff"]["avg"] == 50.0
    assert data["channels"][0]["channel"]["color"] == {"r": 0, "g": 255, "b": 0}
    assert data["channels"][0]["microscope"]["objectiveName"] == "Plan Apo λ 10x"
    assert data["unstructured_metadata"] == {"Pinhole [µm]": [44.7, 1.0]}
    assert len(data["frame_metadata"]) == 3
    assert data["frame_metadata"][1]["X Coord [µm]"] == -2152.2
    assert data["frame_metadata"][1]["High Voltage; 2.channel"] == 30
    assert "�" not in (out / "scan_nd2_metadata.json").read_text(encoding="utf-8")


def test_frame_metadata_csv_has_one_row_per_frame_with_readable_mu(nd2_file, tmp_path):
    rec = nd2_file(RichFakeNd2(), ask_channel=never_asked)

    ma.write_nd2_metadata(rec, str(tmp_path))

    table = pd.read_csv(tmp_path / "scan_nd2_frame_metadata.csv", encoding="utf-8-sig")
    assert len(table) == 3
    assert list(table.columns) == ["Time [s]", "Index", "Laser Power; 2.channel [%]",
                                   "High Voltage; 2.channel", "X Coord [µm]", "PFS Status"]
    assert table["Time [s]"].tolist() == pytest.approx([0.112, 0.162, 0.212])
    assert table["X Coord [µm]"].tolist() == [-2152.2] * 3


def test_nd2_workbook_gains_metadata_and_frame_metadata_sheets(nd2_file, tmp_path):
    rec = nd2_file(RichFakeNd2(), ask_channel=never_asked)

    ma.save_excel(str(tmp_path), "results.xlsx",
                  [("Kinematics", {"Time (s)": [0.1, 0.2]})] + ma.metadata_sheets(rec))

    book = pd.read_excel(tmp_path / "results.xlsx", sheet_name=None)
    assert list(book) == ["Kinematics", "Metadata", "Frame_Metadata"]
    meta = dict(zip(book["Metadata"]["Key"], book["Metadata"]["Value"]))
    assert meta["text_info / date"] == "5/15/2026  4:03:47 PM"
    assert meta["channels / 0 / microscope / objectiveNumericalAperture"] == 0.45
    assert meta["unstructured_metadata / Pinhole [µm] / 1"] == 1.0
    frames = book["Frame_Metadata"]
    assert len(frames) == 3 and "X Coord [µm]" in frames.columns


def test_metadata_values_longer_than_an_excel_cell_are_truncated_with_a_note(nd2_file):
    class LongText(RichFakeNd2):
        def file_metadata(self):
            return {"text_info": {"description": "x" * 40000}}

    rec = nd2_file(LongText(), ask_channel=never_asked)

    (_, meta), _ = ma.metadata_sheets(rec)
    value = meta["Value"][meta["Key"].index("text_info / description")]
    assert len(value) <= 32767
    assert value.startswith("xxx") and value.endswith("[truncated: 40000 characters in full; see the JSON file]")


def test_frame_folders_and_videos_get_no_metadata_files_or_sheets(tmp_path, write_frames, write_video):
    folder = write_frames(tmp_path / "rec", {"a_1.png": 1, "a_2.png": 2})
    video = write_video(tmp_path / "movie.avi", [(0, 0, 0), (99, 99, 99)])
    out = tmp_path / "out"
    out.mkdir()

    for rec in (open_recording(folder, ask_pattern=lambda names: ""),
                open_recording(video, ask_fps=lambda fps: fps)):
        with rec:
            assert ma.metadata_sheets(rec) == []
            assert ma.write_nd2_metadata(rec, str(out)) == []
    assert list(out.iterdir()) == []


def test_terminal_summary_shows_the_acquisition_at_a_glance(nd2_file, capsys):
    rec = nd2_file(RichFakeNd2(pixel_size_um=2.4859, mean_period_ms=66.66), ask_channel=never_asked)
    capsys.readouterr()

    ma.print_nd2_summary(rec)

    out = capsys.readouterr().out
    for line in ("Dimensions:   3 frames of 5 x 4 px (T=3, Y=4, X=5)",
                 "Channel:      Al488",
                 "Pixel size:   2.4859 um/px",
                 "Frame rate:   15.00 fps",
                 "Bit depth:    12-bit (stored in 16-bit)",
                 "Camera:       Nikon A1plus",
                 "Objective NA: 0.45 (Plan Apo λ 10x)",
                 "Capture date: 5/15/2026  4:03:47 PM"):
        assert line in out


def test_terminal_summary_shows_unknown_for_missing_items(nd2_file, capsys):
    rec = nd2_file(FakeNd2(), ask_channel=never_asked)        # almost no file metadata
    capsys.readouterr()

    ma.print_nd2_summary(rec)

    out = capsys.readouterr().out
    for label in ("Camera:", "Objective NA:", "Capture date:"):
        assert f"{label} ".ljust(14) + "unknown" in out
    assert "Bit depth:    12-bit\n" in out


def test_terminal_summary_survives_a_console_that_cannot_show_greek_letters(nd2_file, monkeypatch):
    rec = nd2_file(RichFakeNd2(), ask_channel=never_asked)
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252"))

    ma.print_nd2_summary(rec)

    sys.stdout.flush()
    assert b"Objective NA: 0.45 (Plan Apo ? 10x)" in raw.getvalue()


class BundleNd2(RichFakeNd2):
    """Stand-in whose frames show a bright bar (a 'bundle') the analyses can find."""

    def read(self, t, channel_index):
        img = np.zeros((40, 60), np.uint16)
        img[16:24, 10:50] = 4000
        return img


ANALYSES = {
    "wave": ("run_wave_analysis", "Glutamate_Wave_Master_Output.xlsx",
             ["All_Data", "A_Kinematics", "B_Zones_1_3_5", "C_Waterfall", "D_Kymograph"]),
    "constriction": ("run_constriction_analysis", "ACh_kinematics_output.xlsx",
                     ["All_Data", "1_Constriction", "2_Axial_Strain", "3_Angular_Bending"]),
    "kinematics": ("run_kinematics_analysis", "Glutamate_test_kinematics_output.xlsx",
                   ["Kinematics"]),
}


@pytest.fixture
def run_analysis(tmp_path, monkeypatch):
    """Run an analysis through its menu entry on `path`, with every prompt answered."""
    import matplotlib
    matplotlib.use("Agg")
    monkeypatch.setattr(ma.plt, "show", lambda: None)
    out = tmp_path / "out"

    def _run(analysis, path, input_type):
        monkeypatch.setattr(ma, "ask_input_type", lambda: input_type)
        monkeypatch.setattr(ma, "pick_file", lambda *a: str(path))
        monkeypatch.setattr(ma, "pick_folder", lambda *a: str(path))
        monkeypatch.setattr(ma, "ask_frame_pattern", lambda names: "")
        monkeypatch.setattr(ma, "ask_axis_orientation", lambda: "horizontal")
        monkeypatch.setattr(ma, "get_output_dir", lambda rec: os.makedirs(out) or str(out))
        getattr(ma, ANALYSES[analysis][0])()
        return out
    return _run


@pytest.mark.filterwarnings("ignore:Tight layout not applied")  # tiny synthetic frames
@pytest.mark.parametrize("analysis", ANALYSES)
def test_an_nd2_run_saves_the_metadata_and_adds_both_sheets(analysis, run_analysis, tmp_path,
                                                             monkeypatch, capsys):
    path = tmp_path / "scan.nd2"
    path.write_bytes(b"")
    monkeypatch.setattr(ma, "_open_nd2_source", lambda p: BundleNd2(sizes={"T": 4, "Y": 40, "X": 60}))

    out = run_analysis(analysis, path, "file")

    assert "ND2 metadata summary:" in capsys.readouterr().out
    assert (out / "scan_nd2_metadata.json").is_file()
    assert len(pd.read_csv(out / "scan_nd2_frame_metadata.csv", encoding="utf-8-sig")) == 4
    _, workbook, sheets = ANALYSES[analysis]
    assert pd.ExcelFile(out / workbook).sheet_names == sheets + ["Metadata", "Frame_Metadata"]


@pytest.mark.filterwarnings("ignore:Tight layout not applied")  # tiny synthetic frames
@pytest.mark.parametrize("analysis", ANALYSES)
def test_a_frame_folder_run_writes_no_metadata_and_keeps_its_workbook(analysis, run_analysis,
                                                                       tmp_path, write_frames, capsys):
    bar = np.zeros((40, 60), np.uint8)
    bar[16:24, 10:50] = 250
    folder = write_frames(tmp_path / "rec", {f"f_{i}.png": bar for i in range(4)})

    out = run_analysis(analysis, folder, "folder")

    assert "ND2 metadata" not in capsys.readouterr().out
    assert not any(p.name.endswith(("_nd2_metadata.json", "_nd2_frame_metadata.csv"))
                   for p in out.iterdir())
    _, workbook, sheets = ANALYSES[analysis]
    assert pd.ExcelFile(out / workbook).sheet_names == sheets


def test_picking_an_nd2_file_without_nd2_installed_prints_how_to_install_it(tmp_path, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "nd2", None)
    path = tmp_path / "scan.nd2"
    path.write_bytes(b"")
    monkeypatch.setattr("builtins.input", lambda prompt="": "3")
    monkeypatch.setattr(ma, "ask_input_type", lambda: "file")
    monkeypatch.setattr(ma, "pick_file", lambda *a: str(path))

    ma.main()                                   # no traceback

    out = capsys.readouterr().out
    assert "needs the 'nd2' package" in out and "pip install nd2" in out


def test_unreadable_per_frame_metadata_is_reported_not_silently_dropped(capsys):
    class FileWithoutEvents:
        def events(self):
            raise RuntimeError("corrupt events block")

    rows = ma._Nd2Source(FileWithoutEvents()).frame_metadata()

    assert rows == []
    out = capsys.readouterr().out
    assert "WARNING" in out and "per-frame metadata" in out and "corrupt events block" in out


@pytest.mark.parametrize("name,n_frames", SAMPLES.items())
def test_sample_nd2_metadata_is_saved_and_loads_back_with_readable_mu(name, n_frames, tmp_path):
    path = os.path.join(ND2_DIR, name)
    if not os.path.isfile(path):
        pytest.skip(f"sample ND2 file not found: {path} (set MYOBUNDLE_ND2_DIR)")
    stem = os.path.splitext(name)[0]

    with open_recording(path, ask_channel=never_asked) as rec:
        ma.write_nd2_metadata(rec, str(tmp_path))
        sheets = dict(ma.metadata_sheets(rec))

    text = (tmp_path / f"{stem}_nd2_metadata.json").read_text(encoding="utf-8")
    data = json.loads(text)
    assert "�" not in text
    assert data["text_info"]["date"]
    assert data["voxel_size"]["x"] == pytest.approx(2.486, abs=1e-3)
    assert len(data["frame_metadata"]) == n_frames
    assert "X Coord [µm]" in data["frame_metadata"][0]
    table = pd.read_csv(tmp_path / f"{stem}_nd2_frame_metadata.csv", encoding="utf-8-sig")
    assert len(table) == n_frames
    for column in ("Time [s]", "X Coord [µm]", "Y Coord [µm]", "Z Coord [µm]", "PFS Status"):
        assert column in table.columns
    assert any(c.startswith("Laser Power") for c in table.columns)
    assert any(c.startswith("High Voltage") for c in table.columns)
    assert len(sheets["Frame_Metadata"]["Time [s]"]) == n_frames
    assert all(len(str(v)) <= 32767 for v in sheets["Metadata"]["Value"])
