# Changelog

## Unreleased

Recordings can now be read from ND2 files and video files, not only from frame folders. The analysis maths, figures and output columns are unchanged.

- **"Frame folder or single file?"** is asked at the start of each run. A single file opens a file dialog that lists ND2, AVI, MP4, MOV and TIFF files.
- **ND2 files** (Nikon NIS-Elements) are read directly, one frame at a time, with the new `nd2` package. The pixel size and frame rate come from the file; if either is missing, `PIXEL_TO_UM_RATIO` or `FPS` is used with a warning. Frames are scaled to 8-bit using the file's real bit depth (12-bit data is divided by 16, not 256). A file with several channels asks which one to analyse. A file with more than one stage position or Z plane stops with an error.
- **ND2 metadata is saved:** a summary in the terminal, `<file name>_nd2_metadata.json` with all file-level metadata and the per-frame table, `<file name>_nd2_frame_metadata.csv` with one row per frame (UTF-8 with a byte-order mark), and `Metadata` and `Frame_Metadata` sheets in each Excel workbook.
- **Video files** (AVI, MP4, MOV and multi-page TIFF) are read one frame at a time and converted to grayscale. You confirm the frame rate; the default is the file's own value, or `FPS` if the file stores none (TIFF). The pixel size is `PIXEL_TO_UM_RATIO`.
- **Frame folders load every image** (`.png .tif .tiff .jpg .jpeg .bmp`). The three built-in PRISM file-name patterns are removed. The script shows the frame count and the first and last names, and you can type a pattern to narrow the set (Enter keeps all). Results from a frame folder are unchanged.
- **Default output folder for a file** is `<file name>_results` next to the file. Frame folders still use `results` inside the folder.
- **`FPS` and `PIXEL_TO_UM_RATIO`** are now the values for frame folders and the defaults or fallbacks for files. The frame rate and pixel size in use are printed at the start of every run.
- **Requirements:** `nd2>=0.12` added (only needed for ND2 files; without it, picking an ND2 file prints the install command). The minimum OpenCV version is now 4.5.3. pytest is listed in the new `requirements-dev.txt`, and the repository has its first automated tests (`tests/`).

## 2.1.0 (2026-12-01)

First public release.

- **Frame order:** frames are now sorted by the numbers in their file names, so `frame_2` comes before `frame_10`. Before, names without zero-padding were read out of order without any warning.
- **Bundle length in Analysis 1:** PCA returns the long axis with an arbitrary direction. When it pointed toward the bottom pole, the bundle length came out as 0 µm and the zones and angles were invalid. The axis is now always pointed away from the bottom pole. Results from runs that were not affected are unchanged.
- **Sign of radial displacement (Analyses 1 and 3):** the sign used to depend on the arbitrary direction PCA gave the short axis. It now follows the chosen reference axis: positive is to the right (vertical axis) or up (horizontal axis), the same side as a positive angle. Earlier results may have this column mirror-flipped.
- **Warning in Analysis 1** when the bundle runs more horizontally than vertically.
- **`NUM_ZONES`** can now be changed from 5; the figure labels and sheet names follow it.
- **Smoothing window** follows `FPS` (3 s; unchanged at 15 fps).
- **Clearer errors** for unreadable frames, frames of a different size, and folders with fewer than two frames.
- **Output-folder dialog:** Cancel now goes straight to the `results` subfolder instead of asking in the terminal.
