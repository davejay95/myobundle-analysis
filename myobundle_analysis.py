"""
================================================================================
 MYOBUNDLE CALCIUM & KINEMATICS ANALYSIS
================================================================================

  ANALYSIS 1 : "wave"        Spatiotemporal calcium wave (zonal kymograph) + kinematics
  ANALYSIS 2 : "constriction" Multi-node global constriction & axial strain (ACh)
  ANALYSIS 3 : "kinematics"  Single-midpoint radial/angular displacement (Glutamate)

HOW TO RUN  (in VS Code)
  1. Install the libraries once:
         pip install -r requirements.txt
     (tkinter ships with standard Python; on Linux: sudo apt install python3-tk)
  2. Run:  python myobundle_analysis.py
  3. Pick an analysis from the menu, say whether the recording is a frame folder
     or a single file, select it, and choose an output folder.

FRAME FOLDERS
  Every image in the folder (.png .tif .tiff .jpg .jpeg .bmp) is loaded.
  You can type an optional pattern (e.g. *_ach_*.png) to narrow the set;
  pressing Enter keeps all frames.
  Frames are ordered by the numbers in their names (frame_2 before frame_10).

VIDEO FILES
  AVI, MP4, MOV and multi-page TIFF files are read one frame at a time and
  converted to grayscale. You confirm the frame rate (the file's own value is
  the default); the pixel size is PIXEL_TO_UM_RATIO. Results go by default to
  <file name>_results next to the file.

ND2 FILES  (needs:  pip install nd2)
  Frames are read one at a time and scaled to 8-bit using the file's real bit
  depth (12-bit data is divided by 16). Pixel size and frame rate come from the
  file; if either is missing, the constant below is used and a warning printed.
  A file with several channels asks which channel to analyse. Files with more
  than one stage position or Z plane are not supported.
  A metadata summary is printed, and all of the file's metadata is saved to
  the output folder: <file name>_nd2_metadata.json, a per-frame table in
  <file name>_nd2_frame_metadata.csv, and Metadata / Frame_Metadata sheets in
  each Excel workbook.

See README.md for the method, sign conventions and outputs.
================================================================================
"""

import dataclasses
import datetime
import enum
import json
import math
import os
import fnmatch
import re
import sys
from contextlib import contextmanager

import cv2
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.cm as cm

# tkinter is only used for the convenience file/folder dialogs.
try:
    import tkinter as tk
    from tkinter import filedialog, simpledialog
    _HAS_TK = True
except Exception:
    _HAS_TK = False


# ==========================================================================
# SHARED PARAMETERS  (edit these if your acquisition settings differ)
# ==========================================================================
FPS = 15.0                 # frames per second (used for frame folders; default)
PIXEL_TO_UM_RATIO = 2.49   # microns per pixel (used for frame folders; default)
NUM_ZONES = 5              # number of longitudinal zones (used by "wave" analysis)

# Identical Farneback parameters used by every analysis.
_FARNEBACK = dict(pyr_scale=0.5, levels=3, winsize=15,
                  iterations=3, poly_n=5, poly_sigma=1.2, flags=0)


# ==========================================================================
# TKINTER / INPUT HELPERS
# ==========================================================================
@contextmanager
def _hidden_root():
    """Yield a hidden, top-most Tk root and guarantee it is destroyed."""
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        yield root
    finally:
        root.destroy()


def pick_folder(prompt_title, must_exist=True):
    if _HAS_TK:
        with _hidden_root():
            path = filedialog.askdirectory(title=prompt_title)
        if path:
            return path
    path = input(f"\n{prompt_title}\nEnter folder path: ").strip().strip('"').strip("'")
    if must_exist and not os.path.isdir(path):
        raise ValueError(f"Folder does not exist: {path}")
    return path


def pick_file(prompt_title, extensions):
    """Pick one existing file; the dialog lists files with the given extensions."""
    if _HAS_TK:
        patterns = " ".join(f"*{ext}" for ext in extensions)
        with _hidden_root():
            path = filedialog.askopenfilename(
                title=prompt_title,
                filetypes=[("Recordings (" + patterns + ")", patterns), ("All files", "*.*")])
        if path:
            return path
    path = input(f"\n{prompt_title}\n({' '.join(extensions)})\nEnter file path: ")
    path = path.strip().strip('"').strip("'")
    if not os.path.isfile(path):
        raise ValueError(f"File does not exist: {path}")
    return path


def ask_input_type():
    """Ask whether the recording is a frame folder or a single file.

    Returns "folder" or "file"."""
    question = ("Is the recording a frame folder or a single file?\n\n"
                "Type 1 for a FRAME FOLDER (one image per frame)\n"
                "Type 2 for a SINGLE FILE (ND2, AVI, MP4, MOV, multi-page TIFF)")
    if _HAS_TK:
        with _hidden_root():
            val = simpledialog.askstring("Recording input", question, initialvalue="1")
    else:
        val = input("\n" + question.replace("\n\n", "\n") + "\nEnter 1 or 2 [default: 1]: ").strip()
    if val and val.strip().lower() in ("2", "file", "single file"):
        return "file"
    return "folder"


def ask_text(prompt_title, default_value):
    if _HAS_TK:
        with _hidden_root():
            val = simpledialog.askstring(prompt_title, prompt_title, initialvalue=default_value)
        if val:
            return val
    val = input(f"{prompt_title} [default: {default_value}]: ").strip()
    return val if val else default_value


def ask_axis_orientation():
    """Ask whether the 0-degree reference axis runs horizontally or vertically.

    The axis passes through the BUNDLE'S resting position (its frame-0 centroid),
    not the image center.
      horizontal -> axis runs left-right; motion ABOVE it is positive.
      vertical   -> axis runs top-bottom; motion to the RIGHT is positive.
    """
    if _HAS_TK:
        with _hidden_root():
            val = simpledialog.askstring(
                "Reference axis orientation",
                "Reference axis for 0 degrees (runs through the bundle's resting position):\n\n"
                "Type 'h' for HORIZONTAL axis (above = +, below = -)\n"
                "Type 'v' for VERTICAL axis   (right = +, left = -)",
                initialvalue="h",
            )
    else:
        val = input(
            "\nReference axis for 0 degrees (runs through the bundle's resting position):\n"
            "  h = HORIZONTAL axis (above = +, below = -)\n"
            "  v = VERTICAL axis   (right = +, left = -)\n"
            "Enter h or v [default: h]: "
        ).strip()
    if val and val.strip().lower().startswith("v"):
        print("Reference axis: VERTICAL, through bundle rest position (right = +, left = -).")
        return "vertical"
    print("Reference axis: HORIZONTAL, through bundle rest position (above = +, below = -).")
    return "horizontal"


# ==========================================================================
# RECORDING LOADER
# ==========================================================================
IMAGE_EXTENSIONS = (".png", ".tif", ".tiff", ".jpg", ".jpeg", ".bmp")
RECORDING_FILE_EXTENSIONS = (".nd2", ".avi", ".mp4", ".mov", ".tif", ".tiff")

# Recording.source_type values.
SOURCE_FRAME_FOLDER = "frame folder"
SOURCE_VIDEO_FILE = "video file"
SOURCE_ND2_FILE = "ND2 file"


class Recording:
    """One time-lapse acquisition, read one frame at a time.

    Frames are 2-D 8-bit grayscale arrays, read on demand (never all held in
    memory). Every frame must have the same size as frame 0.

    A Recording may hold an open file; `close()` (or a `with` block) releases
    it. `close` is the source's optional release callback. It is also called
    when the Recording cannot be created.
    """

    def __init__(self, source_type, display_name, n_frames, read_frame,
                 fps, pixel_size_um, default_output_dir, metadata=None, close=None):
        self.source_type = source_type        # one of the SOURCE_* constants
        self.display_name = display_name
        self.n_frames = n_frames
        self.fps = fps                        # frames per second used by the analyses
        self.pixel_size_um = pixel_size_um    # µm per pixel used by the analyses
        self.default_output_dir = default_output_dir
        self.metadata = metadata if metadata is not None else {}
        self._read_frame = read_frame
        self._close = close
        with self._closed_on_error():
            if n_frames < 2:
                raise ValueError(f"'{display_name}' holds {n_frames} frame(s); "
                                 "at least two are needed.")
            self.shape = self._checked(0, read_frame(0)).shape

    def close(self):
        """Release the source's open file, if any. Safe to call more than once
        (and again after a later read has re-opened a video file)."""
        if self._close is not None:
            self._close()

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()

    @contextmanager
    def _closed_on_error(self):
        """Close the recording if the wrapped block raises, then re-raise."""
        try:
            yield
        except BaseException:
            self.close()
            raise

    def _checked(self, i, frame):
        if frame.ndim != 2:
            raise ValueError(f"Frame {i} of '{self.display_name}' is not a 2-D grayscale image "
                             f"(got {frame.ndim} dimensions).")
        if frame.dtype != np.uint8:
            raise ValueError(f"Frame {i} of '{self.display_name}' is {frame.dtype}, expected uint8.")
        return frame

    def __len__(self):
        return self.n_frames

    def frame(self, i):
        """Return frame i as a 2-D uint8 array."""
        if not 0 <= i < self.n_frames:
            raise IndexError(f"Frame {i} is out of range (0..{self.n_frames - 1}).")
        frame = self._checked(i, self._read_frame(i))
        if i and frame.shape != self.shape:
            raise ValueError(f"Frame {i} of '{self.display_name}' is "
                             f"{frame.shape[1]}x{frame.shape[0]} px, but frame 0 is "
                             f"{self.shape[1]}x{self.shape[0]} px. All frames must be the same size.")
        return frame


def open_recording(path, ask_pattern=None, ask_fps=None, ask_channel=None):
    """Open a recording from a path and return a Recording.

    A directory is a frame folder, an `.nd2` file is an ND2 file, and any other
    file is a video file (AVI, MP4, MOV, multi-page TIFF).
    `ask_pattern(names)` is called with the sorted frame names of a frame folder
    and returns an optional pattern to narrow them ("" keeps all).
    `ask_fps(default_fps)` is called for a video file with the file's reported
    frame rate (or `FPS` when the file reports none) and returns the frame rate
    to use. `ask_channel(names)` is called for an ND2 file with more than one
    channel and returns the name of the channel to analyse. All three default
    to user prompts.

    The Recording may hold the file open: close it with `close()` or use it
    in a `with` block.
    """
    path = os.path.normpath(str(path))
    if os.path.isdir(path):
        return _open_frame_folder(path, ask_pattern or ask_frame_pattern)
    if not os.path.exists(path):
        raise FileNotFoundError(f"Recording not found: {path}")
    if path.lower().endswith(".nd2"):
        return _open_nd2_file(path, ask_channel or ask_nd2_channel)
    return _open_video_file(path, ask_fps or ask_video_fps)


def _natural_key(path):
    """Sort key that compares the numbers in a file name as numbers,
    so frame_2.png comes before frame_10.png."""
    name = os.path.basename(path)
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", name)]


def _describe_frames(names):
    return f"{len(names)} frames ({names[0]} ... {names[-1]})" if names else "0 frames"


def _open_frame_folder(folder, ask_pattern):
    names = sorted((f for f in os.listdir(folder)
                    if f.lower().endswith(IMAGE_EXTENSIONS)
                    and os.path.isfile(os.path.join(folder, f))),
                   key=_natural_key)
    print(f"Found {_describe_frames(names)} in '{folder}'.")
    if not names:
        raise ValueError(f"No image files ({', '.join(IMAGE_EXTENSIONS)}) found in '{folder}'.")

    pattern = (ask_pattern(names) or "").strip()
    if pattern:
        names = [f for f in names if fnmatch.fnmatch(f.lower(), pattern.lower())]
        print(f"Pattern '{pattern}' keeps {_describe_frames(names)}.")
        if not names:
            raise ValueError(f"No images in '{folder}' match pattern '{pattern}'.")

    paths = [os.path.join(folder, f) for f in names]

    def read(i):
        frame = cv2.imread(paths[i], cv2.IMREAD_GRAYSCALE)
        if frame is None:
            raise ValueError(f"OpenCV failed to read '{names[i]}'. "
                             "File may be corrupted or 0 bytes.")
        return frame

    rec = Recording(SOURCE_FRAME_FOLDER, os.path.basename(folder), len(paths), read,
                    fps=FPS, pixel_size_um=PIXEL_TO_UM_RATIO,
                    default_output_dir=os.path.join(folder, "results"))
    return rec


def _open_video_file(path, ask_fps):
    """Open a video file (or multi-page TIFF) as a Recording."""
    name = os.path.basename(path)
    if path.lower().endswith((".tif", ".tiff")):
        n_frames, read, reported_fps = _tiff_pages(path)
        close = None
    else:
        n_frames, read, reported_fps, close = _video_frames(path)
    print(f"Found {n_frames} frames in '{name}'"
          + (f" (file reports {reported_fps:g} fps)." if reported_fps else "."))

    stem = os.path.splitext(name)[0]
    rec = Recording(SOURCE_VIDEO_FILE, name, n_frames, read,
                    fps=reported_fps or FPS, pixel_size_um=PIXEL_TO_UM_RATIO,
                    default_output_dir=os.path.join(os.path.dirname(path), f"{stem}_results"),
                    metadata={"reported_fps": reported_fps}, close=close)
    # Ask only once the recording is known to be readable.
    with rec._closed_on_error():
        fps = float(ask_fps(rec.fps))
        if not fps > 0:
            raise ValueError(f"Frame rate must be a positive number, got {fps}.")
    rec.fps = fps
    return rec


def _to_gray(frame):
    return cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame


def _video_frames(path):
    """Frame count, frame reader, reported fps and close callback for a video
    read with OpenCV.

    Frames are decoded one at a time in order. Reading frame i after frame i-1
    is a single decode; any other order re-opens the file (for an earlier frame)
    or skips forward, so random access works but sequential access is fastest.
    The close callback releases the open capture (a later read re-opens it).
    """
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise ValueError(f"OpenCV could not open '{path}' as a video file.")
    n_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    reported_fps = cap.get(cv2.CAP_PROP_FPS) or None
    if n_frames <= 0:                     # container does not store a count: count by decoding
        n_frames = 0
        while cap.grab():
            n_frames += 1
    cap.release()

    state = {"cap": None, "next": 0}      # open capture and the index it will return next

    def close():
        if state["cap"] is not None:
            state["cap"].release()
            state["cap"] = None

    def read(i):
        if state["cap"] is None or i < state["next"]:
            close()
            cap = cv2.VideoCapture(path)
            if not cap.isOpened():
                raise ValueError(f"OpenCV could not re-open '{path}' to read frame {i}. "
                                 "Was the file moved or deleted during the run?")
            state["cap"], state["next"] = cap, 0
        cap = state["cap"]
        while state["next"] < i:          # skip forward without converting
            if not cap.grab():
                break
            state["next"] += 1
        ok, frame = cap.read()
        if not ok or frame is None:
            raise ValueError(f"Could not read frame {i} of '{os.path.basename(path)}' "
                             f"(the file reports {n_frames} frames).")
        state["next"] = i + 1
        return _to_gray(frame)

    return n_frames, read, reported_fps, close


def _tiff_pages(path):
    """Frame count, page reader and reported fps (None) for a multi-page TIFF.

    Each page is read on its own with `cv2.imreadmulti(start=i, count=1)`;
    the whole stack is never loaded. Pages use the same grayscale read as a
    frame folder, so 16-bit pages are scaled to 8-bit the same way.
    """
    n_frames = cv2.imcount(path)

    def read(i):
        ok, pages = cv2.imreadmulti(path, start=i, count=1, flags=cv2.IMREAD_GRAYSCALE)
        if not ok or not pages:
            raise ValueError(f"OpenCV failed to read page {i} of '{os.path.basename(path)}'.")
        return pages[0]

    return n_frames, read, None


ND2_INSTALL_MESSAGE = ("Reading ND2 files needs the 'nd2' package, which is not installed. "
                       "Install it with:  pip install nd2  (then run the script again). "
                       "Frame folders and video files work without it.")


class Nd2NotInstalledError(ImportError):
    """An ND2 file was picked but the `nd2` package is not installed."""


def _open_nd2_file(path, ask_channel):
    """Open an ND2 file as a Recording; frames are read one at a time with `nd2`.

    Pixel size and frame rate come from the file, each falling back to its
    constant with a warning. Raw values are divided by 2^(significant bits - 8)
    and clipped to 0-255. The file stays open until the Recording is closed.

    Recording.metadata holds the raw ND2 metadata: "channel" (name used),
    "significant_bits", "file" (dict: sizes, attributes, experiment, channels,
    voxel_size, text_info, metadata, unstructured_metadata) and
    "frame_metadata" (list of per-frame event dicts, one per frame; keys are
    as `nd2` returns them, so a garbled µ is not yet repaired).
    """
    name = os.path.basename(path)
    src = _open_nd2_source(path)
    try:
        n_frames, channel_index, channel = _nd2_layout(src, name, ask_channel)
        bits = int(src.significant_bits)
        pixel_size_um = _nd2_pixel_size(src, name)
        fps = _nd2_fps(src, name)
        metadata = {"channel": channel, "significant_bits": bits,
                    "file": src.file_metadata(), "frame_metadata": src.frame_metadata()}
    except BaseException:
        src.close()
        raise
    print(f"Found {n_frames} frames in '{name}' (channel {channel}, {bits}-bit).")

    stem = os.path.splitext(name)[0]
    return Recording(SOURCE_ND2_FILE, name, n_frames,
                     lambda i: _scale_to_8_bit(src.read(i, channel_index), bits),
                     fps=fps, pixel_size_um=pixel_size_um,
                     default_output_dir=os.path.join(os.path.dirname(path), f"{stem}_results"),
                     metadata=metadata, close=src.close)


def _nd2_layout(src, name, ask_channel):
    """Check the ND2 dimensions and pick the channel.

    Returns (n_frames, channel_index, channel_name)."""
    sizes = dict(src.sizes)
    for dim, what in (("P", "stage positions"), ("Z", "Z planes")):
        if sizes.get(dim, 1) > 1:
            raise ValueError(f"'{name}' holds {sizes[dim]} {what} (ND2 dimension {dim}). "
                             f"Only recordings with one {what[:-1]} can be analysed.")
    unsupported = {d: n for d, n in sizes.items() if d not in "TCYX" and n > 1}
    if unsupported:
        dims = ", ".join(f"{d}={n}" for d, n in unsupported.items())
        raise ValueError(f"'{name}' has unsupported ND2 dimensions: {dims}.")

    names = list(src.channel_names) or ["(unnamed)"]
    channel = names[0]
    if len(names) > 1:
        channel = ask_channel(names)
        if channel not in names:
            raise ValueError(f"'{channel}' is not a channel of '{name}' "
                             f"(channels: {', '.join(names)}).")
    print(f"Channel: {channel}")
    return sizes.get("T", 1), names.index(channel), channel


def _nd2_pixel_size(src, name):
    um = src.pixel_size_um
    if um and um > 0:
        print(f"Pixel size: {um:.4f} um/px (from the ND2 file).")
        return float(um)
    print(f"WARNING: '{name}' has no calibrated pixel size; "
          f"using PIXEL_TO_UM_RATIO = {PIXEL_TO_UM_RATIO:g} um/px.")
    return PIXEL_TO_UM_RATIO


def _nd2_fps(src, name):
    """Frame rate = 1000 / mean frame interval (ms), from the time-loop period
    statistics or else from the per-frame timestamps; FPS when neither exists."""
    period, origin = src.mean_period_ms, "time-loop period statistics"
    if not (period and period > 0):
        steps = np.diff(np.asarray(src.timestamps_ms(), dtype=np.float64))
        period = float(np.mean(steps)) if steps.size else None
        origin = "frame timestamps"
    if period and period > 0:
        fps = 1000.0 / period
        print(f"Frame rate: {fps:.2f} fps (mean frame interval {period:.2f} ms, from the {origin}).")
        return fps
    print(f"WARNING: '{name}' has no frame interval; using FPS = {FPS:g} fps.")
    return FPS


def _scale_to_8_bit(raw, significant_bits):
    """Divide raw values by 2^(significant bits - 8) and clip to 0-255."""
    scaled = np.asarray(raw, dtype=np.float64) / 2.0 ** (significant_bits - 8)
    return np.clip(scaled, 0, 255).astype(np.uint8)


def _open_nd2_source(path):
    """Open an ND2 file with the `nd2` package (imported here, only when needed)."""
    try:
        import nd2
    except ImportError:
        raise Nd2NotInstalledError(ND2_INSTALL_MESSAGE) from None
    try:
        return _Nd2Source(nd2.ND2File(path))
    except Exception as exc:
        raise ValueError(f"Could not open '{path}' as an ND2 file: {exc}") from exc


def _plain(obj):
    """Dataclass / named tuple -> dict, so the raw metadata holds no nd2 types."""
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return dataclasses.asdict(obj)
    if hasattr(obj, "_asdict"):
        return obj._asdict()
    return obj


class _Nd2Source:
    """The narrow boundary around an open `nd2.ND2File`.

    Everything the ND2 loader needs from the file goes through these members,
    so tests can replace the file with a small stand-in:
    sizes, significant_bits, pixel_size_um, channel_names, mean_period_ms,
    timestamps_ms(), read(t, channel_index), file_metadata(), frame_metadata(), close().
    """

    def __init__(self, f):
        self._f = f

    @property
    def sizes(self):
        return dict(self._f.sizes)

    @property
    def significant_bits(self):
        a = self._f.attributes
        return a.bitsPerComponentSignificant or a.bitsPerComponentInMemory

    @property
    def _channels(self):
        meta = self._f.metadata
        return list(meta.channels or []) if meta is not None else []

    @property
    def pixel_size_um(self):
        """Calibrated X voxel size in µm, or None when X is not calibrated."""
        channels = self._channels
        if not channels or not channels[0].volume.axesCalibrated[0]:
            return None
        return self._f.voxel_size().x

    @property
    def channel_names(self):
        return [c.channel.name for c in self._channels]

    @property
    def mean_period_ms(self):
        """Mean frame interval (ms) from the time loop's period statistics, or None."""
        for loop in self._f.experiment or []:
            if loop.type == "TimeLoop":
                diff = getattr(loop.parameters, "periodDiff", None)
                return diff.avg if diff is not None else None
        return None

    def timestamps_ms(self):
        n = self.sizes.get("T", 1)
        return [self._f.frame_metadata(i).channels[0].time.relativeTimeMs for i in range(n)]

    def read(self, t, channel_index):
        raw = self._f.read_frame(t)
        if raw.ndim == 3:                      # several channels: (C, Y, X)
            raw = raw[channel_index]
        return raw

    def file_metadata(self):
        f = self._f
        parts = {
            "sizes": lambda: dict(f.sizes),
            "attributes": lambda: _plain(f.attributes),
            "experiment": lambda: [_plain(loop) for loop in f.experiment or []],
            "channels": lambda: [_plain(c) for c in self._channels],
            "voxel_size": lambda: _plain(f.voxel_size()),
            "text_info": lambda: dict(f.text_info or {}),
            "metadata": lambda: _plain(f.metadata),
            "unstructured_metadata": lambda: f.unstructured_metadata(),
        }
        out = {}
        for key, get in parts.items():
            try:
                out[key] = get()
            except Exception as exc:           # one unreadable part must not stop the run
                out[key] = f"<unavailable: {exc}>"
        return out

    def frame_metadata(self):
        """Per-frame events table: one dict per frame (time, laser, detector, stage...)."""
        try:
            return list(self._f.events())
        except Exception as exc:               # the run continues without the table
            print(f"WARNING: could not read the per-frame metadata ({exc}); "
                  "the per-frame table will be empty.")
            return []

    def close(self):
        self._f.close()


def ask_nd2_channel(names):
    """Ask which channel of a multi-channel ND2 file to analyse; returns its name."""
    listing = ", ".join(f"{k}) {n}" for k, n in enumerate(names, 1))
    title = f"ND2 channels: {listing}. Type the channel name or number"
    while True:
        val = ask_text(title, names[0]).strip()
        if val in names:
            return val
        if val.isdigit() and 1 <= int(val) <= len(names):
            return names[int(val) - 1]
        print(f"'{val}' is not one of the channels ({', '.join(names)}); please try again.")


def ask_video_fps(default_fps):
    """Ask the user to confirm the frame rate of a video file."""
    title = "Frame rate (fps) of the video file"
    while True:
        val = ask_text(title, f"{default_fps:g}")
        try:
            fps = float(val)
        except ValueError:
            fps = 0.0
        if fps > 0:
            print(f"Frame rate: {fps:g} fps.")
            return fps
        print(f"'{val}' is not a positive number; please enter the frame rate again.")


def ask_frame_pattern(names):
    """Ask for an optional pattern to narrow a frame folder (Enter keeps all)."""
    title = "Optional pattern to narrow the frames (e.g. *_ach_*.png); leave empty to keep all"
    if _HAS_TK:
        with _hidden_root():
            val = simpledialog.askstring(
                "Frame pattern", f"Found {_describe_frames(names)}.\n\n{title}", initialvalue="")
        return val or ""
    return input(f"{title}: ").strip()


def get_output_dir(recording):
    """Choose where to save CSV + plots. Defaults to the recording's default
    output folder ('results' inside a frame folder, '<file stem>_results'
    next to a file)."""
    out = ""
    if _HAS_TK:
        with _hidden_root():
            out = filedialog.askdirectory(
                title="Select OUTPUT folder (Cancel = use the default output folder)")
    out_dir = out or recording.default_output_dir
    os.makedirs(out_dir, exist_ok=True)
    print(f"Output folder: {out_dir}")
    return out_dir


# ==========================================================================
# ND2 METADATA OUTPUTS
# ==========================================================================
def _repair_key(key):
    """Repair a µ that was mis-decoded in a metadata key ('X Coord [\\ufffdm]'
    or 'X Coord [Âµm]' -> 'X Coord [µm]')."""
    return str(key).replace("Âµ", "µ").replace("[�m", "[µm")


def _jsonable(obj):
    """Convert ND2 metadata to plain JSON values: dicts (keys repaired), lists,
    str, int, float, bool and None. NumPy scalars/arrays, dataclasses, named
    tuples, enums, dates and bytes are converted; non-finite floats become None;
    anything else becomes its string."""
    if isinstance(obj, dict):
        return {_repair_key(k): _jsonable(v) for k, v in obj.items()}
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return _jsonable({f.name: getattr(obj, f.name) for f in dataclasses.fields(obj)})
    if isinstance(obj, tuple) and hasattr(obj, "_asdict"):
        return _jsonable(obj._asdict())
    if isinstance(obj, (list, tuple, set, frozenset)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return _jsonable(obj.tolist())
    if isinstance(obj, np.generic):
        return _jsonable(obj.item())
    if isinstance(obj, enum.Enum):
        return _jsonable(obj.value)
    if isinstance(obj, (datetime.date, datetime.time)):
        return obj.isoformat()
    if isinstance(obj, bytes):
        return obj.decode("utf-8", errors="replace")
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if obj is None or isinstance(obj, (str, bool, int)):
        return obj
    return str(obj)


def _nd2_stem(recording):
    return os.path.splitext(recording.display_name)[0]


def _nd2_frame_table(recording):
    """The per-frame table as plain rows (one dict per frame, keys repaired)."""
    return _jsonable(list(recording.metadata.get("frame_metadata") or []))


def _nd2_file_record(recording):
    """File-level metadata: what the run used, then every part read from the file."""
    meta = recording.metadata
    file_meta = meta.get("file") or {}
    return {"file_name": recording.display_name,
            "channel": meta.get("channel"),
            "significant_bits": meta.get("significant_bits"),
            "pixel_size_um_used": recording.pixel_size_um,
            "fps_used": recording.fps,
            **(file_meta if isinstance(file_meta, dict) else {"file": file_meta})}


EXCEL_CELL_LIMIT = 32767                    # characters Excel allows in one cell
_ILLEGAL_EXCEL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _flatten(obj, prefix=""):
    """Yield (key path, value) pairs for every leaf of nested dicts/lists;
    path parts are joined with ' / ' and list items are numbered from 0."""
    if isinstance(obj, (dict, list)) and obj:
        items = obj.items() if isinstance(obj, dict) else enumerate(obj)
        for k, v in items:
            yield from _flatten(v, f"{prefix} / {k}" if prefix else str(k))
    else:
        yield prefix, ({} if obj == {} else [] if obj == [] else obj)


def _excel_value(value):
    """A value Excel can hold in one cell: numbers/bools/None as they are,
    everything else as text, truncated with a note past the cell limit."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = _ILLEGAL_EXCEL_CHARS.sub("", text)
    if text.startswith("="):                 # keep metadata text from becoming a formula
        text = "'" + text
    if len(text) > EXCEL_CELL_LIMIT:
        note = f" ... [truncated: {len(text)} characters in full; see the JSON file]"
        text = text[:EXCEL_CELL_LIMIT - len(note)] + note
    return text


def metadata_sheets(recording):
    """Extra workbook sheets for an ND2 recording: `Metadata` (Key -> Value, the
    file-level metadata flattened) and `Frame_Metadata` (the per-frame table).
    Empty for every other recording, so their workbooks are unchanged."""
    if recording.source_type != SOURCE_ND2_FILE:
        return []
    pairs = list(_flatten(_jsonable(_nd2_file_record(recording))))
    rows = _nd2_frame_table(recording)
    frame_table = {}
    for row in rows:                         # columns in first-seen order
        for k in row:
            frame_table.setdefault(k, None)
    frame_table = {_excel_value(k): [_excel_value(r.get(k)) for r in rows] for k in frame_table}
    return [("Metadata", {"Key": [_excel_value(k) for k, _ in pairs],
                          "Value": [_excel_value(v) for _, v in pairs]}),
            ("Frame_Metadata", frame_table)]


def _dig(obj, *path):
    """obj[path[0]][path[1]]..., or None when any step is missing."""
    for step in path:
        try:
            obj = obj[step]
        except (KeyError, IndexError, TypeError):
            return None
    return obj


def _text_field(text, label):
    """The value after 'label:' on a line of an ND2 text block, or None."""
    match = re.search(rf"^\s*{re.escape(label)}:[ \t]*(\S[^\r\n]*)", text or "", re.MULTILINE)
    return match.group(1).strip() if match else None


def nd2_summary(recording):
    """The terminal summary of an ND2 recording as (label, text) pairs; an item
    the file does not hold reads 'unknown'."""
    meta = recording.metadata
    file_meta = _jsonable(meta.get("file") or {})
    file_meta = file_meta if isinstance(file_meta, dict) else {}
    text_info = file_meta.get("text_info") if isinstance(file_meta.get("text_info"), dict) else {}
    description = text_info.get("description") if isinstance(text_info.get("description"), str) else ""
    microscope = _dig(file_meta, "channels", 0, "microscope") or {}

    sizes = file_meta.get("sizes")
    dims = f"{recording.n_frames} frames of {recording.shape[1]} x {recording.shape[0]} px"
    if isinstance(sizes, dict) and sizes:
        dims += " (" + ", ".join(f"{k}={v}" for k, v in sizes.items()) + ")"

    bits = meta.get("significant_bits")
    in_memory = _dig(file_meta, "attributes", "bitsPerComponentInMemory")
    bit_depth = f"{bits}-bit" if bits else None
    if bit_depth and in_memory and in_memory != bits:
        bit_depth += f" (stored in {in_memory}-bit)"

    capturing = text_info.get("capturing")
    camera = _text_field(description, "Camera Name") or (
        capturing.strip().splitlines()[0].strip() if isinstance(capturing, str) and capturing.strip() else None)

    na = _dig(microscope, "objectiveNumericalAperture") or _text_field(description, "Numerical Aperture")
    objective = _dig(microscope, "objectiveName") or text_info.get("optics")
    na_text = f"{na:g}" if isinstance(na, (int, float)) else na
    if na_text and objective:
        na_text += f" ({objective})"

    items = [("Dimensions", dims),
             ("Channel", meta.get("channel")),
             ("Pixel size", f"{recording.pixel_size_um:.4f} um/px"),
             ("Frame rate", f"{recording.fps:.2f} fps"),
             ("Bit depth", bit_depth),
             ("Camera", camera),
             ("Objective NA", na_text),
             ("Capture date", text_info.get("date"))]
    return [(label, str(value) if value not in (None, "") else "unknown") for label, value in items]


def _print_console(text):
    """Print text, replacing characters the console cannot show (such as the
    'λ' in 'Plan Apo λ 10x' on a Windows cp1252 console) instead of failing."""
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    print(text.encode(encoding, errors="replace").decode(encoding))


def print_nd2_summary(recording):
    """Print the ND2 metadata summary (nothing for other recordings)."""
    if recording.source_type != SOURCE_ND2_FILE:
        return
    lines = ["ND2 metadata summary:"]
    lines += [f"  {label + ':':<13} {value}" for label, value in nd2_summary(recording)]
    _print_console("\n".join(lines))


def write_nd2_metadata(recording, out_dir):
    """Write `<file stem>_nd2_metadata.json` (UTF-8: all file-level metadata and
    the per-frame table) and `<file stem>_nd2_frame_metadata.csv` (one row per
    frame) to out_dir. Does nothing for recordings that are not ND2 files.

    Returns the paths written."""
    if recording.source_type != SOURCE_ND2_FILE:
        return []
    data = {**_nd2_file_record(recording),
            "frame_metadata": list(recording.metadata.get("frame_metadata") or [])}
    json_path = os.path.join(out_dir, f"{_nd2_stem(recording)}_nd2_metadata.json")
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(_jsonable(data), fh, ensure_ascii=False, indent=1)
    print(f"ND2 metadata saved to: {json_path}")

    # utf-8-sig: still UTF-8, but the BOM makes Excel show µ correctly.
    csv_path = os.path.join(out_dir, f"{_nd2_stem(recording)}_nd2_frame_metadata.csv")
    pd.DataFrame(_nd2_frame_table(recording)).to_csv(csv_path, index=False, encoding="utf-8-sig")
    print(f"ND2 per-frame metadata saved to: {csv_path}")
    return [json_path, csv_path]


# ==========================================================================
# SHARED ANALYSIS HELPERS
# ==========================================================================
def setup_analysis(title):
    """Run the common setup for every analysis: recording -> axis -> output.

    Returns (recording, axis_orientation, out_dir, frame0). The caller must
    close the recording; it is closed here if a later setup step fails."""
    if ask_input_type() == "file":
        path = pick_file(f"Select the RECORDING file for the {title} analysis",
                         RECORDING_FILE_EXTENSIONS)
    else:
        path = pick_folder(f"Select the IMAGE folder for the {title} analysis")
    recording = open_recording(path)
    with recording._closed_on_error():
        print(f"Recording: {recording.display_name} ({recording.source_type}), "
              f"{recording.n_frames} frames, {recording.fps:g} fps, "
              f"{recording.pixel_size_um:g} um/px.")
        print_nd2_summary(recording)
        axis_orientation = ask_axis_orientation()
        out_dir = get_output_dir(recording)
        frame0 = recording.frame(0)
    return recording, axis_orientation, out_dir, frame0


def _run_analysis(title, analyse):
    """Set up a run, save an ND2 file's metadata, call
    analyse(recording, axis_orientation, out_dir, frame0), and close the
    recording when it ends, even on error."""
    recording, axis_orientation, out_dir, frame0 = setup_analysis(title)
    with recording:
        try:
            write_nd2_metadata(recording, out_dir)
        except OSError as exc:               # a side output must not stop the analysis
            print(f"WARNING: could not save the ND2 metadata files: {exc}")
        analyse(recording, axis_orientation, out_dir, frame0)


def compute_baseline_geometry(frame0):
    """Otsu-threshold frame 0 and return (pts, centroid, axis_vec, norm_vec) via PCA."""
    _, thresh = cv2.threshold(frame0, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    coords = np.column_stack(np.where(thresh > 0))
    if len(coords) == 0:
        raise ValueError("CRITICAL ERROR: Frame 0 is completely black.")
    pts = coords[:, ::-1].astype(np.float64)          # swap (row, col) -> (x, y)
    mean, eigenvectors = cv2.PCACompute(pts, mean=None)
    centroid = np.array([mean[0, 0], mean[0, 1]])
    return pts, centroid, eigenvectors[0], eigenvectors[1]


def orient_normal(norm_vec, axis_orientation):
    """Fix the sign of the PCA short axis (PCA returns it with an arbitrary sign),
    so positive radial displacement points to the same side as a positive angle:
    to the RIGHT for a vertical reference axis, UP for a horizontal one."""
    v = np.asarray(norm_vec, dtype=np.float64)
    if axis_orientation == "vertical":
        primary, fallback = v[0], -v[1]       # right, then up
    else:
        primary, fallback = -v[1], v[0]       # up (image y grows downward), then right
    key = primary if abs(primary) > 1e-9 else fallback
    return -v if key < 0 else v


def farneback(prev, curr):
    """Dense Farneback optical flow with the shared parameter set."""
    return cv2.calcOpticalFlowFarneback(prev, curr, None, **_FARNEBACK)


def signed_angle_deg(px, py, rest_x, rest_y, axis_orientation, disp, length_um):
    """Bending angle (deg), signed by which side of the bundle rest axis the point sits on."""
    if axis_orientation == "vertical":
        sign = 1.0 if px >= rest_x else -1.0
    else:  # horizontal (image-Y grows downward, so above rest = positive)
        sign = 1.0 if py <= rest_y else -1.0
    return sign * np.degrees(np.arctan(2 * abs(disp) / length_um))


def save_csv(out_dir, name, data_dict):
    csv_path = os.path.join(out_dir, name)
    pd.DataFrame(data_dict).to_csv(csv_path, index=False)
    print(f"Data saved to: {csv_path}")


def save_excel(out_dir, name, sheets):
    """Write an Excel workbook: one sheet per (sheet_name, data_dict) pair."""
    xlsx_path = os.path.join(out_dir, name)
    try:
        with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
            for sheet_name, data in sheets:
                pd.DataFrame(data).to_excel(writer, sheet_name=sheet_name[:31], index=False)
    except ImportError:
        print("Excel export skipped: install openpyxl with  pip install openpyxl")
        return
    print(f"Excel saved to: {xlsx_path}")


def save_fig(fig, out_dir, name):
    png_path = os.path.join(out_dir, name)
    fig.savefig(png_path, dpi=150, bbox_inches="tight")
    print(f"Plot saved to: {png_path}")
    plt.show()


# ==========================================================================
# ANALYSIS 1 : SPATIOTEMPORAL CALCIUM WAVE  (kymograph + kinematics)
# ==========================================================================
def run_wave_analysis():
    print("\n=== ANALYSIS: Spatiotemporal Calcium Wave (kymograph) ===")
    _run_analysis("WAVE", _wave_analysis)


def _wave_analysis(recording, axis_orientation, out_dir, frame0):
    fps, um_per_px = recording.fps, recording.pixel_size_um

    # ---- Baseline & spatial map ----
    pts, centroid, axis_vec, norm_vec = compute_baseline_geometry(frame0)
    norm_vec = orient_normal(norm_vec, axis_orientation)

    bottom_point = pts[np.argmax(pts[:, 1])]
    # PCA returns the long axis with an arbitrary sign. Point it away from the
    # bottom pole so distances measured from that pole come out positive.
    if np.dot(bottom_point - centroid, axis_vec) > 0:
        axis_vec = -axis_vec
    bottom_proj = np.dot(bottom_point - centroid, axis_vec)

    dist_from_bottom = np.dot(pts - centroid, axis_vec) - bottom_proj
    bundle_length_pixels = np.max(dist_from_bottom)
    bundle_length_um = bundle_length_pixels * um_per_px
    zone_bins = np.linspace(0, bundle_length_pixels + 1e-5, NUM_ZONES + 1)

    print(f"Baseline Length: {bundle_length_um:.2f} um")
    print(f"Spatial Map: {NUM_ZONES} longitudinal zones from the bottom pole.")
    if abs(axis_vec[1]) < abs(axis_vec[0]):
        print("WARNING: the bundle runs more horizontally than vertically. Zone 1 starts at the "
              "bundle's LOWEST pixel, which is not a pole for a horizontal bundle. Rotate the "
              "images so the MN end is at the bottom.")

    # ---- Dual analysis loop ----
    time_data, linear_disp_data, angular_disp_data = [], [], []
    zone_intensity_data = [[] for _ in range(NUM_ZONES)]

    prev_frame = frame0
    midpoint_y, midpoint_x = int(centroid[1]), int(centroid[0])
    rest_x, rest_y = float(centroid[0]), float(centroid[1])
    tracked_x, tracked_y = float(midpoint_x), float(midpoint_y)

    print("Analyzing kinematics + spatiotemporal wave (this can take several minutes)...")
    for i in range(1, recording.n_frames):
        curr_frame = recording.frame(i)
        flow = farneback(prev_frame, curr_frame)

        flow_vector = flow[midpoint_y, midpoint_x]
        perp_disp_um = np.dot(flow_vector, norm_vec) * um_per_px
        current_linear_disp = (linear_disp_data[-1] + perp_disp_um) if linear_disp_data else perp_disp_um

        tracked_x += flow_vector[0]
        tracked_y += flow_vector[1]
        theta_deg = signed_angle_deg(tracked_x, tracked_y, rest_x, rest_y,
                                     axis_orientation, current_linear_disp, bundle_length_um)

        _, curr_thresh = cv2.threshold(curr_frame, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        curr_y, curr_x = np.nonzero(curr_thresh)

        if len(curr_x) > 0:
            curr_pts = np.column_stack((curr_x, curr_y))
            curr_dist = np.dot(curr_pts - centroid, axis_vec) - bottom_proj
            pixel_zones = np.clip(np.digitize(curr_dist, zone_bins) - 1, 0, NUM_ZONES - 1)
            curr_intensities = curr_frame[curr_y, curr_x]
            for z in range(NUM_ZONES):
                mask = (pixel_zones == z)
                zone_intensity_data[z].append(np.mean(curr_intensities[mask]) if np.any(mask) else 0)
        else:
            for z in range(NUM_ZONES):
                zone_intensity_data[z].append(0)

        time_data.append(i / fps)
        linear_disp_data.append(current_linear_disp)
        angular_disp_data.append(theta_deg)
        prev_frame = curr_frame

    # ---- Smoothing & export ----
    SMOOTHING_WINDOW = int(round(3.0 * fps))  # 3.0 s trailing rolling average (45 frames at 15 fps)
    smoothed_zones = [
        pd.Series(zone_intensity_data[z]).rolling(window=SMOOTHING_WINDOW, min_periods=1).mean().tolist()
        for z in range(NUM_ZONES)
    ]

    data_dict = {
        "Time (s)": time_data,
        "Radial_Displacement_um": linear_disp_data,
        "Angular_Bending_deg": angular_disp_data,
    }
    for z in range(NUM_ZONES):
        data_dict[f"Zone_{z+1}_Smoothed"] = smoothed_zones[z]
    save_csv(out_dir, "Glutamate_Wave_Master_Output.csv", data_dict)

    # ---- 4-panel figure ----
    fig = plt.figure(figsize=(14, 18))
    gs = fig.add_gridspec(4, 1, height_ratios=[1, 1, 1, 1.2])
    colors = cm.plasma(np.linspace(0, 0.9, NUM_ZONES))
    labels = [f"Zone {z + 1}" for z in range(NUM_ZONES)]
    labels[0] += " (MN Pole)"
    labels[-1] += " (Top Pole)"
    mid_zone = NUM_ZONES // 2
    zones_to_plot = sorted({0, mid_zone, NUM_ZONES - 1})   # both poles + midpoint

    ax1 = fig.add_subplot(gs[0])
    ax1.set_ylabel("Radial Disp. (um)", color="tab:blue")
    ax1.plot(time_data, linear_disp_data, color="tab:blue", linewidth=2)
    ax1.tick_params(axis="y", labelcolor="tab:blue")
    ax1b = ax1.twinx()
    ax1b.set_ylabel("Angle (Deg)", color="tab:red")
    ax1b.plot(time_data, angular_disp_data, color="tab:red", linewidth=2, linestyle="--")
    ax1b.axhline(0, color="gray", linewidth=1, alpha=0.7)
    ax1b.tick_params(axis="y", labelcolor="tab:red")
    ax1.set_title("A. Structural Kinematics (Asymmetric Bending)")
    ax1.grid(True, linestyle=":", alpha=0.6)

    ax2 = fig.add_subplot(gs[1], sharex=ax1)
    for z in zones_to_plot:
        ax2.plot(time_data, smoothed_zones[z], color=colors[z], linewidth=3, label=labels[z])
    ax2.set_ylabel("Smoothed GCaMP Intensity")
    ax2.set_title("B. Calcium Wave: Extreme Poles and Midpoint")
    ax2.legend(loc="lower right")
    ax2.grid(True, linestyle=":", alpha=0.6)

    ax3 = fig.add_subplot(gs[2], sharex=ax1)
    y_offset_step = 25
    for idx, z in enumerate(zones_to_plot):
        offset_data = np.array(smoothed_zones[z]) + (idx * y_offset_step)
        ax3.plot(time_data, offset_data, color=colors[z], linewidth=3)
        ax3.text(time_data[-1] + 2, offset_data[-1], f"Zone {z+1}",
                 color=colors[z], va="center", fontweight="bold")
    ax3.set_ylabel("Fluorescence (Stacked)")
    ax3.set_title("C. Calcium Wave: Stacked Waterfall (Temporal Delay Isolation)")
    ax3.grid(True, linestyle=":", alpha=0.6)

    ax4 = fig.add_subplot(gs[3], sharex=ax1)
    heatmap_data = np.array(smoothed_zones)
    cax = ax4.imshow(heatmap_data, aspect="auto", cmap="viridis",
                     extent=[time_data[0], time_data[-1], NUM_ZONES, 0],
                     interpolation="bilinear")
    ax4.set_xlabel("Time (s)")
    ax4.set_ylabel("Spatial Zone")
    ax4.set_yticks(np.arange(0.5, NUM_ZONES, 1))
    tick_labels = []
    for z in range(NUM_ZONES):
        text = labels[z] + (" (Midpoint)" if z == mid_zone and z not in (0, NUM_ZONES - 1) else "")
        # zones shown in panels B and C are bold
        tick_labels.append(r"$\bf{" + text.replace(" ", r"\ ") + "}$" if z in zones_to_plot else text)
    ax4.set_yticklabels(tick_labels)
    ax4.set_title("D. Action Potential Kymograph (Continuous Spatial Heatmap)")
    fig.colorbar(cax, ax=ax4, orientation="horizontal", pad=0.2, label="Smoothed GCaMP Intensity")
    fig.tight_layout()

    save_excel(out_dir, "Glutamate_Wave_Master_Output.xlsx", [
        ("All_Data", data_dict),
        ("A_Kinematics", {"Time (s)": time_data,
                          "Radial_Displacement_um": linear_disp_data,
                          "Angular_Bending_deg": angular_disp_data}),
        ("B_Zones_" + "_".join(str(z + 1) for z in zones_to_plot), {"Time (s)": time_data,
                           **{labels[z]: smoothed_zones[z] for z in zones_to_plot}}),
        ("C_Waterfall", {"Time (s)": time_data,
                         **{f"{labels[z]} (+{idx * y_offset_step} offset)":
                            list(np.array(smoothed_zones[z]) + idx * y_offset_step)
                            for idx, z in enumerate(zones_to_plot)}}),
        ("D_Kymograph", {"Time (s)": time_data,
                         **{f"Zone_{z+1}_Smoothed": smoothed_zones[z] for z in range(NUM_ZONES)}}),
    ] + metadata_sheets(recording))
    save_fig(fig, out_dir, "Glutamate_Wave_4panel.png")


# ==========================================================================
# ANALYSIS 2 : MULTI-NODE GLOBAL CONSTRICTION & STRAIN  (ACh)
# ==========================================================================
def run_constriction_analysis():
    print("\n=== ANALYSIS: Global Constriction & Axial Strain (ACh) ===")
    _run_analysis("CONSTRICTION", _constriction_analysis)


def _constriction_analysis(recording, axis_orientation, out_dir, frame0):
    fps, um_per_px = recording.fps, recording.pixel_size_um

    pts, centroid, axis_vec, norm_vec = compute_baseline_geometry(frame0)

    proj_norm = np.dot(pts - centroid, norm_vec)
    p_top = pts[np.argmax(proj_norm)].copy()
    p_bot = pts[np.argmin(proj_norm)].copy()
    proj_axis = np.dot(pts - centroid, axis_vec)
    p_right = pts[np.argmax(proj_axis)].copy()
    p_left = pts[np.argmin(proj_axis)].copy()
    p_mid = centroid.copy()

    baseline_thickness_um = np.linalg.norm(p_top - p_bot) * um_per_px
    baseline_length_um = np.linalg.norm(p_right - p_left) * um_per_px
    print(f"Baseline Thickness: {baseline_thickness_um:.2f} um")
    print(f"Baseline Length: {baseline_length_um:.2f} um")

    time_data, constriction_data, strain_data, angular_disp_data = [], [], [], []
    prev_frame = frame0
    rest_x, rest_y = float(centroid[0]), float(centroid[1])

    def get_flow(flow_img, p):
        x = int(np.clip(p[0], 0, flow_img.shape[1] - 1))
        y = int(np.clip(p[1], 0, flow_img.shape[0] - 1))
        return flow_img[y, x]

    print("Analyzing global constriction kinematics (this can take several minutes)...")
    for i in range(1, recording.n_frames):
        curr_frame = recording.frame(i)
        flow = farneback(prev_frame, curr_frame)
        p_top += get_flow(flow, p_top)
        p_bot += get_flow(flow, p_bot)
        p_right += get_flow(flow, p_right)
        p_left += get_flow(flow, p_left)
        p_mid += get_flow(flow, p_mid)

        current_thickness = np.linalg.norm(p_top - p_bot) * um_per_px
        constriction_um = baseline_thickness_um - current_thickness

        current_length = np.linalg.norm(p_right - p_left) * um_per_px
        strain_pct = ((baseline_length_um - current_length) / baseline_length_um) * 100

        perp_disp_um = np.dot((p_mid - centroid), norm_vec) * um_per_px
        theta_deg = signed_angle_deg(p_mid[0], p_mid[1], rest_x, rest_y,
                                     axis_orientation, perp_disp_um, baseline_length_um)

        time_data.append(i / fps)
        constriction_data.append(constriction_um)
        strain_data.append(strain_pct)
        angular_disp_data.append(theta_deg)
        prev_frame = curr_frame

    save_csv(out_dir, "ACh_kinematics_output.csv", {
        "Time (s)": time_data,
        "Transverse_Constriction_um": constriction_data,
        "Axial_Strain_Pct": strain_data,
        "Angular_Bending_deg": angular_disp_data,
    })

    fig, (ax1, ax2, ax3) = plt.subplots(3, 1, figsize=(10, 10), sharex=True)
    ax1.plot(time_data, constriction_data, color="purple", linewidth=2)
    ax1.set_ylabel("Transverse Constriction (um)")
    ax1.set_title("ACh Response: Global Tissue Constriction & Strain Profile")
    ax1.grid(True, linestyle=":", alpha=0.6)
    ax2.plot(time_data, strain_data, color="green", linewidth=2)
    ax2.set_ylabel("Axial Strain (%)")
    ax2.grid(True, linestyle=":", alpha=0.6)
    ax3.plot(time_data, angular_disp_data, color="red", linewidth=2, linestyle="--")
    ax3.axhline(0, color="gray", linewidth=1, alpha=0.7)
    ax3.set_xlabel("Time (s)")
    ax3.set_ylabel("Angular Bending (Degrees)")
    ax3.set_ylim(-10, 10)
    ax3.grid(True, linestyle=":", alpha=0.6)
    fig.tight_layout()

    save_excel(out_dir, "ACh_kinematics_output.xlsx", [
        ("All_Data", {"Time (s)": time_data,
                      "Transverse_Constriction_um": constriction_data,
                      "Axial_Strain_Pct": strain_data,
                      "Angular_Bending_deg": angular_disp_data}),
        ("1_Constriction", {"Time (s)": time_data, "Transverse_Constriction_um": constriction_data}),
        ("2_Axial_Strain", {"Time (s)": time_data, "Axial_Strain_Pct": strain_data}),
        ("3_Angular_Bending", {"Time (s)": time_data, "Angular_Bending_deg": angular_disp_data}),
    ] + metadata_sheets(recording))
    save_fig(fig, out_dir, "ACh_constriction_3panel.png")


# ==========================================================================
# ANALYSIS 3 : SINGLE-MIDPOINT RADIAL / ANGULAR DISPLACEMENT  (Glutamate)
# ==========================================================================
def run_kinematics_analysis():
    print("\n=== ANALYSIS: Midpoint Radial/Angular Displacement (Glutamate) ===")
    _run_analysis("KINEMATICS", _kinematics_analysis)


def _kinematics_analysis(recording, axis_orientation, out_dir, frame0):
    fps, um_per_px = recording.fps, recording.pixel_size_um

    pts, centroid_f, axis_vec, norm_vec = compute_baseline_geometry(frame0)
    norm_vec = orient_normal(norm_vec, axis_orientation)
    centroid = (int(centroid_f[0]), int(centroid_f[1]))

    projections = np.dot(pts - centroid_f, axis_vec)
    bundle_length_pixels = np.max(projections) - np.min(projections)
    bundle_length_um = bundle_length_pixels * um_per_px
    print(f"Baseline Tissue Length Inferred: {bundle_length_um:.2f} um")

    time_data, linear_disp_data, angular_disp_data = [], [], []
    prev_frame = frame0
    midpoint_y, midpoint_x = centroid[1], centroid[0]
    rest_x, rest_y = float(centroid[0]), float(centroid[1])
    tracked_x, tracked_y = float(midpoint_x), float(midpoint_y)

    print("Analyzing kinematics frame by frame (this may take a few minutes)...")
    for i in range(1, recording.n_frames):
        curr_frame = recording.frame(i)
        flow = farneback(prev_frame, curr_frame)
        flow_vector = flow[midpoint_y, midpoint_x]
        perp_disp_um = np.dot(flow_vector, norm_vec) * um_per_px
        current_linear_disp = (linear_disp_data[-1] + perp_disp_um) if linear_disp_data else perp_disp_um

        tracked_x += flow_vector[0]
        tracked_y += flow_vector[1]
        theta_deg = signed_angle_deg(tracked_x, tracked_y, rest_x, rest_y,
                                     axis_orientation, current_linear_disp, bundle_length_um)

        time_data.append(i / fps)
        linear_disp_data.append(current_linear_disp)
        angular_disp_data.append(theta_deg)
        prev_frame = curr_frame

    save_csv(out_dir, "Glutamate_test_kinematics_output.csv", {
        "Time (s)": time_data,
        "Radial_Displacement_um": linear_disp_data,
        "Angular_Displacement_deg": angular_disp_data,
    })

    fig, ax1 = plt.subplots(figsize=(10, 6))
    ax1.set_xlabel("Time (s)")
    ax1.set_ylabel("Radial Midpoint Displacement (um)", color="tab:blue")
    ax1.plot(time_data, linear_disp_data, color="tab:blue", linewidth=2, label="Linear Displacement")
    ax1.tick_params(axis="y", labelcolor="tab:blue")
    ax1.grid(True, linestyle=":", alpha=0.6)
    ax2 = ax1.twinx()
    ax2.set_ylabel("Angular Displacement (Degrees)", color="tab:red")
    ax2.plot(time_data, angular_disp_data, color="tab:red", linewidth=2, linestyle="--", label="Angular Bending")
    ax2.axhline(0, color="gray", linewidth=1, alpha=0.7)
    ax2.tick_params(axis="y", labelcolor="tab:red")
    plt.title("Structural Kinematics: Glutamate Response Profile")
    fig.tight_layout()

    save_excel(out_dir, "Glutamate_test_kinematics_output.xlsx", [
        ("Kinematics", {"Time (s)": time_data,
                        "Radial_Displacement_um": linear_disp_data,
                        "Angular_Displacement_deg": angular_disp_data}),
    ] + metadata_sheets(recording))
    save_fig(fig, out_dir, "Glutamate_kinematics.png")


# ==========================================================================
# MAIN MENU
# ==========================================================================
def main():
    print("=" * 70)
    print(" MYOBUNDLE CALCIUM & KINEMATICS ANALYSIS")
    print("=" * 70)
    print("Choose an analysis:")
    print("  1) Spatiotemporal Calcium Wave + kymograph   (Glutamate)")
    print("  2) Global Constriction & Axial Strain        (ACh)")
    print("  3) Midpoint Radial/Angular Displacement      (Glutamate)")
    print("  q) Quit")

    actions = {
        "1": run_wave_analysis,
        "2": run_constriction_analysis,
        "3": run_kinematics_analysis,
    }
    choice = input("\nEnter 1, 2, 3, or q: ").strip().lower()
    if choice == "q":
        print("Goodbye.")
        sys.exit(0)
    action = actions.get(choice)
    if action:
        try:
            action()
        except Nd2NotInstalledError as exc:
            print(f"\n{exc}")
    else:
        print("Unrecognized choice. Please run again and enter 1, 2, 3, or q.")


if __name__ == "__main__":
    main()
