import os

import numpy as np
import pytest

from myobundle_analysis import open_recording, FPS, PIXEL_TO_UM_RATIO


def keep_all(names):
    return ""


def test_frame_folder_recording_reports_frames_and_calibration(tmp_path, write_frames):
    folder = write_frames(tmp_path / "rec", {"a_0.png": 10, "a_1.png": 20, "a_2.png": 30})

    rec = open_recording(folder, ask_pattern=keep_all)

    assert rec.n_frames == 3
    assert rec.fps == FPS
    assert rec.pixel_size_um == PIXEL_TO_UM_RATIO
    assert rec.source_type == "frame folder"
    assert rec.display_name == "rec"
    frame = rec.frame(1)
    assert frame.ndim == 2 and frame.dtype == np.uint8 and frame.shape == (20, 30)
    assert frame[0, 0] == 20


def test_frames_are_in_natural_number_order(tmp_path, write_frames):
    folder = write_frames(tmp_path / "rec", {"frame_10.png": 100, "frame_2.png": 2, "frame_1.png": 1})

    rec = open_recording(folder, ask_pattern=keep_all)

    assert [rec.frame(i)[0, 0] for i in range(rec.n_frames)] == [1, 2, 100]


def test_every_image_extension_is_found_in_any_case_without_a_pattern(tmp_path, write_frames):
    folder = write_frames(tmp_path / "rec", {
        "f1.png": 1, "f2.tif": 2, "f3.tiff": 3, "f4.bmp": 4, "f5.jpg": 50, "f6.jpeg": 60,
    })
    # Upper-case extensions and a non-image file in the same folder.
    (tmp_path / "rec" / "f7.PNG").write_bytes((tmp_path / "rec" / "f1.png").read_bytes())
    (tmp_path / "rec" / "notes.txt").write_text("not a frame")

    rec = open_recording(folder, ask_pattern=keep_all)

    assert rec.n_frames == 7
    assert [rec.frame(i)[0, 0] for i in (0, 1, 2, 3, 6)] == [1, 2, 3, 4, 1]


def test_user_sees_count_and_first_last_names_and_pattern_narrows(tmp_path, write_frames, capsys):
    folder = write_frames(tmp_path / "rec", {
        "glut_1.png": 1, "glut_2.png": 2, "ach_1.png": 10, "ach_2.png": 20, "ach_3.png": 30,
    })
    offered = []

    def narrow_to_ach(names):
        offered.append(list(names))
        return "ACH_*.png"   # matching ignores case

    rec = open_recording(folder, ask_pattern=narrow_to_ach)

    assert offered == [["ach_1.png", "ach_2.png", "ach_3.png", "glut_1.png", "glut_2.png"]]
    out = capsys.readouterr().out
    assert "5 frames (ach_1.png ... glut_2.png)" in out
    assert rec.n_frames == 3
    assert [rec.frame(i)[0, 0] for i in range(3)] == [10, 20, 30]


def test_pattern_matching_nothing_is_an_error(tmp_path, write_frames):
    folder = write_frames(tmp_path / "rec", {"a_1.png": 1, "a_2.png": 2})

    with pytest.raises(ValueError, match="match"):
        open_recording(folder, ask_pattern=lambda names: "zzz*.png")


def test_fewer_than_two_frames_is_an_error(tmp_path, write_frames):
    one = write_frames(tmp_path / "one", {"a_1.png": 1})
    (tmp_path / "none").mkdir()

    with pytest.raises(ValueError, match="at least two"):
        open_recording(one, ask_pattern=keep_all)
    with pytest.raises(ValueError, match="No image files"):
        open_recording(str(tmp_path / "none"), ask_pattern=keep_all)


def test_frame_of_a_different_size_is_an_error(tmp_path, write_frames):
    folder = write_frames(tmp_path / "rec", {
        "f_1.png": np.zeros((20, 30), np.uint8),
        "f_2.png": np.zeros((20, 30), np.uint8),
        "f_3.png": np.zeros((25, 30), np.uint8),
    })
    rec = open_recording(folder, ask_pattern=keep_all)

    rec.frame(1)
    with pytest.raises(ValueError, match="same size"):
        rec.frame(2)


def test_16_bit_frames_are_read_as_8_bit_divided_by_256(tmp_path, write_frames):
    img16 = np.full((20, 30), 51200, np.uint16)          # 51200 / 256 = 200
    folder = write_frames(tmp_path / "rec", {"f_1.png": img16, "f_2.tif": img16})

    rec = open_recording(folder, ask_pattern=keep_all)

    for i in range(2):
        frame = rec.frame(i)
        assert frame.dtype == np.uint8
        assert frame[0, 0] == 200


def test_default_output_folder_is_results_inside_the_frame_folder(tmp_path, write_frames):
    folder = write_frames(tmp_path / "rec", {"a_1.png": 1, "a_2.png": 2})

    rec = open_recording(folder, ask_pattern=keep_all)

    assert os.path.normcase(rec.default_output_dir) == os.path.normcase(str(tmp_path / "rec" / "results"))


@pytest.mark.parametrize("name", ["movie.avi", "stack.tif", "scan.ND2"])
def test_single_files_are_not_supported_yet(tmp_path, name):
    path = tmp_path / name
    path.write_bytes(b"")

    with pytest.raises(NotImplementedError, match="not supported yet"):
        open_recording(str(path), ask_pattern=keep_all)


def test_missing_path_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        open_recording(str(tmp_path / "nope"), ask_pattern=keep_all)
