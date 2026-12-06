# Spec: Read ND2 files and video files as recordings

**Status:** ready-for-agent
**Branch:** `feature/nd2-input` (do not merge to `main` until the maintainer says so)

## Problem Statement

The myobundle analysis only reads a recording stored as a frame folder: one image file per frame. The lab's microscope (Nikon A1plus, NIS-Elements) saves recordings as ND2 files, so each recording must first be exported to thousands of PNGs before it can be analysed. That export step:

- costs time and disk space (a 4,700-frame recording is about 2.4 GB as ND2 and must be duplicated as images);
- throws away the acquisition metadata (pixel size, frame timestamps, channel, objective, laser and detector settings), so the frame rate and pixel size have to be typed into constants by hand and can silently disagree with the real acquisition;
- loses contrast: the camera writes 12-bit data in 16-bit containers, and the current 16-bit handling divides by 256, which would leave ND2-derived frames with a maximum gray value of about 15.

Recordings that arrive as a single video file (AVI, MP4, MOV, multi-page TIFF) cannot be analysed at all without first splitting them into frames.

The frame-folder input is also tied to three hard-coded PRISM file-name patterns, so a folder with any other naming is not found until the user types a pattern.

## Solution

The analysis accepts a recording in any of three forms, chosen at the start of a run:

1. **Frame folder**: every readable image in the folder is loaded in natural number order, with an optional pattern to narrow the selection. There are no hard-coded file-name patterns.
2. **Video file**: frames are read from the file in order. The user confirms the frame rate, with the file's own value offered as the default.
3. **ND2 file**: frames are read from the file, and the pixel size and frame rate are taken from the file's metadata. Frames are scaled to 8-bit using the file's real bit depth. All the file's metadata is saved next to the results.

The three analyses (calcium wave, constriction, midpoint kinematics) work the same way whatever form the recording takes, and their measurements and maths are unchanged.

## User Stories

1. As a researcher, I want to pick an ND2 file directly, so that I do not have to export thousands of PNG frames before analysing a recording.
2. As a researcher, I want the script to ask whether my recording is a frame folder or a single file, so that the right picker opens.
3. As a researcher, I want the file picker to show ND2, AVI, MP4, MOV and TIFF files, so that I can find my recording quickly.
4. As a researcher, I want the pixel size of an ND2 recording to come from the file, so that distances in µm match the actual objective and scan settings.
5. As a researcher, I want the frame rate of an ND2 recording to come from the mean frame interval in the file, so that the time axis and the 3-s smoothing window match the acquisition.
6. As a researcher, I want to see the pixel size and frame rate the script used, so that I can check them against my acquisition notes.
7. As a researcher, I want the script to fall back to the configured constants, with a warning, when an ND2 file lacks pixel size or timing, so that the run still completes and I know which values were assumed.
8. As a researcher, I want 12-bit ND2 frames scaled by their real bit depth, so that thresholding and optical flow see the full contrast of the recording.
9. As a researcher, I want to choose the channel by name when an ND2 file has more than one channel, so that I analyse GCaMP and not RCaMP (or the reverse) on purpose.
10. As a researcher, I want a single-channel ND2 file used without a channel prompt, so that the common case needs no extra input.
11. As a researcher, I want a clear error when an ND2 file holds more than one stage position, so that I am not silently given results for the wrong field.
12. As a researcher, I want a clear error when an ND2 file holds a Z stack, so that a volume is never mistaken for a time series.
13. As a researcher, I want a short metadata summary in the terminal (dimensions, channel, pixel size, frame rate, bit depth, camera, objective NA, capture date), so that I can confirm I opened the right recording.
14. As a researcher, I want every piece of ND2 metadata saved to a JSON file, so that I can document the acquisition settings in my lab notebook or methods section.
15. As a researcher, I want the ND2 per-frame metadata (timestamp, laser power, detector voltage, stage position, focus status) saved as a CSV with one row per frame, so that I can plot frame timing or check for focus loss.
16. As a researcher, I want the real per-frame timestamps saved even though the results use an even time axis, so that I can check for dropped or slow frames.
17. As a researcher, I want a `Metadata` sheet and a `Frame_Metadata` sheet in the Excel workbook, so that the acquisition record travels with the results.
18. As a researcher, I want ND2 metadata text to keep its µ symbols readable, so that units such as µm are not garbled.
19. As a researcher, I want to analyse a video file, so that recordings shared as AVI or MP4 can be measured without splitting them into frames.
20. As a researcher, I want to confirm the frame rate of a video file, with the file's own value as the default, so that a playback rate stored in an exported video does not distort the time axis.
21. As a researcher, I want colour video frames converted to grayscale, so that video input behaves like image input.
22. As a researcher, I want a multi-page TIFF treated as a video file, so that stacks saved by ImageJ or Fiji can be analysed directly.
23. As a researcher, I want a frame folder with any file names to load every image in it, so that I do not have to match a PRISM naming scheme.
24. As a researcher, I want to type an optional pattern to narrow a frame folder (pressing Enter keeps all images), so that I can analyse a subset when a folder holds more than one series.
25. As a researcher, I want frame folders ordered by the numbers in their file names, so that `frame_2` comes before `frame_10`.
26. As a researcher, I want to see how many frames were found and the first and last frame names, so that I can catch a wrong folder or pattern before a long run.
27. As a researcher, I want a clear error when a recording has fewer than two frames, so that I am not given empty results.
28. As a researcher, I want a clear error when frames differ in size, so that a corrupted or mixed recording is caught early.
29. As a researcher, I want frames read one at a time, so that multi-gigabyte recordings do not exhaust my computer's memory.
30. As a researcher, I want results for a file input saved by default to a `<file name>_results` folder next to the file, so that two recordings in the same folder do not overwrite each other.
31. As a researcher, I want results for a frame folder still saved by default to a `results` subfolder, so that my existing workflow does not change.
32. As a researcher, I want the three analyses to give the same numbers for the same frames whichever form the recording takes, so that results from exported PNGs and from the original ND2 can be compared.
33. As a researcher, I want frame-folder input to keep its current 8-bit and 16-bit handling, so that results from older runs stay reproducible.
34. As a researcher, I want frame folders and video files to keep working even if the ND2 reader is not installed, so that a missing optional package does not block other work.
35. As a researcher, I want a clear message telling me to install the ND2 reader when I pick an ND2 file without it, so that I know how to fix the problem.
36. As a maintainer, I want the README, CHANGELOG and glossary to describe the three input forms and the ND2 metadata outputs, so that new lab members can use the feature without reading the code.

## Implementation Decisions

- **One new deep module: the recording loader.** A single entry point opens a recording from a path and returns a **Recording** object. The source type (frame folder, video file or ND2 file) is chosen from the path: a directory is a frame folder, an `.nd2` extension is an ND2 file, and other files are video files. The Recording exposes:
  - the number of frames;
  - frame *i* as a 2-D 8-bit grayscale array, read on demand (frames are never all held in memory);
  - the frame rate (frames per second) and the pixel size (µm per pixel) to use for the analysis;
  - the source type and a short display name;
  - metadata: for an ND2 file, a file-level dictionary and a per-frame table; for other types, whatever little is known (for example the reported video frame rate).
- **The analyses consume a Recording instead of file paths.** Each analysis currently loops over image paths and reads each with OpenCV. It will instead ask the Recording for frame *i*. The baseline geometry, optical flow, zones, nodes, bending angle and figure code are not changed. The frame-size check moves into the Recording.
- **Frame rate and pixel size become per-run values.** The `FPS` and `PIXEL_TO_UM_RATIO` constants remain as defaults and fallbacks. The analyses use the Recording's values, including the 3-s smoothing window in the wave analysis.
- **Time axis:** row *i* keeps time `i / FPS`, using the Recording's frame rate. Real ND2 timestamps are saved only in the metadata outputs.
- **ND2 reading** uses the `nd2` Python package (added to the requirements). It is imported lazily, so frame folders and video files work without it.
- **ND2 rules:**
  - Pixel size comes from the file's calibrated voxel size (X). The frame rate is 1000 / the mean frame interval in ms, taken from the time loop's period statistics or, failing that, from the per-frame timestamps. Either value falls back to its constant with a printed warning.
  - Bit-depth scaling: divide by 2^(significant bits − 8) and clip to 0–255. For the sample files this is 12-bit → divide by 16.
  - Channels: if there is more than one, list them by name and ask which to use. With one channel, no prompt.
  - More than one stage position, or more than one Z plane, stops the run with a clear error naming the dimension.
  - Garbled `µ` characters in metadata keys are repaired when the metadata is written.
- **Video rules:** frames are read in order through OpenCV and converted to grayscale. The user is asked to confirm the FPS, with the file's reported value as the default. Pixel size comes from the constant. Multi-page TIFFs are read as video files. Random access may be done by sequential reading, since the analyses read frames in order.
- **Frame folder rules:** every file with an image extension (`.png .tif .tiff .jpg .jpeg .bmp`) is listed and sorted by natural number order. The user sees the count and the first and last names and may type a pattern to narrow it (Enter keeps all). The three hard-coded PRISM patterns are removed. The current read behaviour (OpenCV grayscale read) is unchanged.
- **Interactive setup:** the shared setup step asks "frame folder or single file?", then opens the matching folder or file dialog (the file dialog is filtered to ND2, AVI, MP4, MOV, TIF and TIFF), with an equivalent terminal prompt when tkinter is unavailable. It then asks for the reference axis and the output folder as now.
- **Default output folder:** `<file stem>_results/` next to the file for file inputs, and `results/` inside a frame folder.
- **ND2 metadata outputs** go to the output folder:
  - `<file stem>_nd2_metadata.json`: all file-level metadata (attributes, experiment loops, channels, voxel size, text info, full metadata tree) plus the per-frame table, written as UTF-8;
  - `<file stem>_nd2_frame_metadata.csv`: the per-frame table, one row per frame;
  - in each analysis's Excel workbook, a `Metadata` sheet (key → value summary) and a `Frame_Metadata` sheet (the per-frame table);
  - a terminal summary: dimensions, channel, pixel size, frame rate, bit depth, camera, objective NA and capture date.
- **Facts confirmed on the two sample ND2 files** (single channel `Al488`, T only, 512×512, 12-bit in 16-bit, 2.486 µm/px, mean interval 66.66 ms → 15.00 fps, intervals 65.7–95.9 ms, about 4,400–4,700 frames, per-frame events table present). These match the current constants, which makes a useful cross-check.

## Testing Decisions

- **Good tests check external behaviour only:** what a Recording reports and returns for a given input. They do not check how it reads files internally.
- **One test seam: the recording loader.** All automated tests open a recording through the single entry point and check the Recording it returns. No other seams are added. The analyses are not unit-tested.
- **Test framework:** `pytest`, listed in a separate development requirements file so that users do not need it.
- **Frame-folder tests** (synthetic images written into a temporary folder): natural ordering (`frame_2` before `frame_10`); all image extensions found with no pattern; pattern narrowing; fewer than two frames → error; mixed frame sizes → error; 16-bit image handling unchanged.
- **Video tests** (a small synthetic AVI written with OpenCV, and a synthetic multi-page TIFF): frame count; frames are 2-D 8-bit; colour converted to grayscale; reported FPS available for the prompt default.
- **ND2 tests** run against the two real sample files and are skipped automatically when the files are not present. The folder is set by an environment variable, with no default (the tests are skipped when it is unset). They check: frame count (4684 and 4419); frame shape 512×512 and 8-bit; scaling uses 12 significant bits (a raw value of 4095 becomes 255); pixel size ≈ 2.486 µm; frame rate ≈ 15.00 fps; channel name `Al488`; the metadata dictionary and per-frame table are present with one row per frame; the metadata writers produce the JSON and CSV files with readable `µ`.
- **ND2 error rules** (several positions, Z > 1, several channels) are tested with a small stand-in object at the ND2 reading boundary, since real files with these shapes are not available.
- **End-to-end:** one manual run of each analysis (1, 2 and 3) on a real ND2 file, checking that the outputs, metadata files and figures are produced. One run on a frame folder confirms that existing behaviour is unchanged.
- **Prior art:** none. The repository has no tests yet.

## Out of Scope

- Changing any analysis maths, measurements, figures or output column names.
- Using real per-frame timestamps as the time axis (they are saved, not used).
- Batch-processing several positions, channels or files in one run.
- Z stacks and multi-position ND2 analysis beyond a clear error.
- Other microscope formats (CZI, LIF, OME-TIFF metadata parsing).
- ΔF/F₀, photobleaching correction or any other new analysis.
- Pixel-size calibration for video files (it always comes from the constant).
- Merging to `main` or pushing the branch.

## Further Notes

- The `nd2` package is maintained by Talley Lambert. Version 0.12.1 was used to inspect the sample files.
- Analysis 2 on about 4,700 frames is expected to take several minutes. The end-to-end check should allow for this.
- The sample frames reach 4095 (saturation) in frame 0. That is an acquisition matter, not something this feature changes, but it may be worth noting in the results.
