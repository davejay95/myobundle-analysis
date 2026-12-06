import os

import cv2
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


def test_missing_path_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        open_recording(str(tmp_path / "nope"), ask_pattern=keep_all)


# --------------------------------------------------------------------------
# Video files
# --------------------------------------------------------------------------
def keep_reported_fps(default_fps):
    return default_fps


def test_colour_avi_opens_as_video_file_with_grayscale_frames(tmp_path, write_video):
    # Pure blue, green and red frames: their grayscale values differ.
    path = write_video(tmp_path / "movie.avi", [(255, 0, 0), (0, 255, 0), (0, 0, 255), (0, 0, 0)])

    rec = open_recording(path, ask_fps=keep_reported_fps)

    assert rec.n_frames == 4
    assert rec.source_type == "video file"
    assert rec.display_name == "movie.avi"
    frames = [rec.frame(i) for i in range(4)]
    for f in frames:
        assert f.ndim == 2 and f.dtype == np.uint8 and f.shape == (24, 32)
    # OpenCV BGR->gray weights: B 0.114, G 0.587, R 0.299 (MJPG is lossy: allow slack).
    assert [int(f[12, 16]) for f in frames] == pytest.approx([29, 150, 76, 0], abs=6)


@pytest.mark.parametrize("name", ["broken.avi", "broken.tif"])
def test_unreadable_video_file_is_an_error_before_any_prompt(tmp_path, name):
    path = tmp_path / name
    path.write_bytes(b"not a video")

    def never_asked(default_fps):
        raise AssertionError("FPS prompt shown for an unreadable file")

    with pytest.raises(ValueError):
        open_recording(str(path), ask_fps=never_asked)


def test_reported_fps_is_offered_and_the_confirmed_value_is_used(tmp_path, write_video):
    path = write_video(tmp_path / "movie.avi", [(0, 0, 0), (50, 50, 50), (99, 99, 99)], fps=12.0)
    offered = []

    def type_twenty(default_fps):
        offered.append(default_fps)
        return 20.0

    rec = open_recording(path, ask_fps=type_twenty)

    assert offered == [pytest.approx(12.0)]
    assert rec.fps == 20.0
    assert rec.metadata["reported_fps"] == pytest.approx(12.0)


def test_video_file_uses_constant_pixel_size_and_stem_results_folder(tmp_path, write_video):
    path = write_video(tmp_path / "day1.movie.avi", [(0, 0, 0), (99, 99, 99)])

    rec = open_recording(path, ask_fps=keep_reported_fps)

    assert rec.pixel_size_um == PIXEL_TO_UM_RATIO
    assert os.path.normcase(rec.default_output_dir) == \
        os.path.normcase(str(tmp_path / "day1.movie_results"))


@pytest.mark.parametrize("name", ["movie.mp4", "movie.MOV"])
def test_mp4_and_mov_open_as_video_files(tmp_path, write_video, name):
    path = write_video(tmp_path / name, [(v, v, v) for v in (0, 60, 120, 180, 240)])

    rec = open_recording(path, ask_fps=keep_reported_fps)

    assert rec.n_frames == 5
    assert rec.source_type == "video file"
    assert [int(rec.frame(i)[12, 16]) for i in range(5)] == pytest.approx([0, 60, 120, 180, 240], abs=8)


def test_frames_can_be_read_out_of_order(tmp_path, write_video):
    levels = [0, 50, 100, 150, 200, 250]
    path = write_video(tmp_path / "movie.avi", [(v, v, v) for v in levels])
    rec = open_recording(path, ask_fps=keep_reported_fps)

    order = [0, 1, 2, 5, 3, 0, 4]
    got = [int(rec.frame(i)[12, 16]) for i in order]

    assert got == pytest.approx([levels[i] for i in order], abs=6)
    with pytest.raises(IndexError):
        rec.frame(6)


def test_multi_page_tiff_opens_as_video_file_with_one_frame_per_page(tmp_path):
    pages = [np.full((20, 30, 3), (v, 0, 0), np.uint8) for v in (10, 100, 200)]   # colour pages
    pages.append(np.full((20, 30), 7, np.uint8))                                     # gray page
    path = str(tmp_path / "stack.tiff")
    assert cv2.imwritemulti(path, pages)
    offered = []

    rec = open_recording(path, ask_fps=lambda d: offered.append(d) or 9.0)

    assert rec.n_frames == 4
    assert rec.source_type == "video file"
    assert offered == [FPS]                       # a TIFF reports no frame rate
    assert rec.fps == 9.0
    assert rec.metadata["reported_fps"] is None
    frames = [rec.frame(i) for i in range(4)]
    for f in frames:
        assert f.ndim == 2 and f.dtype == np.uint8 and f.shape == (20, 30)
    # Lossless: exact BGR->gray of pure blue (0.114 * v), then the gray page.
    assert [int(f[0, 0]) for f in frames] == [1, 11, 23, 7]


def test_16_bit_multi_page_tiff_is_scaled_like_a_frame_folder(tmp_path):
    path = str(tmp_path / "stack16.tif")
    assert cv2.imwritemulti(path, [np.full((20, 30), 51200, np.uint16)] * 2)   # 51200 / 256 = 200

    rec = open_recording(path, ask_fps=keep_reported_fps)

    assert [int(rec.frame(i)[0, 0]) for i in range(2)] == [200, 200]


def test_closing_a_video_recording_releases_the_file(tmp_path, write_video):
    path = write_video(tmp_path / "movie.avi", [(0, 0, 0), (50, 50, 50), (99, 99, 99)])

    with open_recording(path, ask_fps=keep_reported_fps) as rec:
        rec.frame(2)
    os.remove(path)                       # fails on Windows while a capture holds the file

    assert not os.path.exists(path)


def test_reading_an_earlier_frame_after_the_video_vanished_is_a_clear_error(tmp_path, write_video):
    path = write_video(tmp_path / "movie.avi", [(0, 0, 0), (50, 50, 50), (99, 99, 99)])
    rec = open_recording(path, ask_fps=keep_reported_fps)
    rec.frame(2)
    rec.close()
    os.remove(path)

    with pytest.raises(ValueError, match="could not re-open"):
        rec.frame(0)
