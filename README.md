# Myobundle calcium and kinematics analysis

`myobundle_analysis.py` measures calcium-wave propagation and mechanical deformation (bending, transverse constriction, axial strain) of engineered skeletal-muscle bundles (myobundles) from fluorescence time-lapse recordings. A recording can be a folder of image frames, a video file or a Nikon ND2 file.

It was developed for the PRISM (Proprioceptive Integrated Smart Myobots) triculture platform in the Das Laboratory, Department of Neurosurgery, University of Pennsylvania. In PRISM, GCaMP-expressing C2C12 myobundles are innervated by motor neurons (MN). The script works on any recording that shows one elongated tissue brighter than its background.

## Analyses

Run the script and pick one analysis from the menu:

| Menu | Analysis | Typical stimulus | Measures |
|---|---|---|---|
| 1 | Spatiotemporal calcium wave | Glutamate | Calcium intensity in longitudinal zones (kymograph), midpoint radial displacement, bending angle |
| 2 | Global constriction and axial strain | Acetylcholine (ACh) | Change in thickness, change in length, bending angle |
| 3 | Midpoint kinematics | Glutamate | Midpoint radial displacement, bending angle |

Every analysis accepts all three input forms (see [Input data](#input-data)).

## Installation

Requires Python 3.9 or newer.

```bash
pip install -r requirements.txt
```

This installs OpenCV (4.5.3 or newer), NumPy, pandas, Matplotlib, openpyxl and `nd2`. The `nd2` package reads Nikon ND2 files. It is only needed for ND2 input: frame folders and video files work without it, and picking an ND2 file without it prints the install command (`pip install nd2`).

The folder, file and option dialogs use tkinter. It ships with the python.org installers for Windows and macOS. On Linux, install it with `sudo apt install python3-tk`; on macOS with Homebrew Python, use `brew install python-tk`. Without tkinter, the script asks every question in the terminal (including the folder or file path) and writes results to the default output folder.

Tested with Python 3.14, OpenCV 5.1, NumPy 2.5, pandas 3.1, Matplotlib 3.11, openpyxl 3.1 and nd2 0.12.

### Running the tests

The tests use pytest, which is listed with the other development tools in `requirements-dev.txt`:

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

The frame-folder and video tests make their own small files. The ND2 tests read the two sample ND2 files from the folder named by the `MYOBUNDLE_ND2_DIR` environment variable, and are skipped when the files are not there:

```bash
MYOBUNDLE_ND2_DIR="/path/to/nd2 samples" python -m pytest -q        # macOS, Linux, Git Bash
```

```powershell
$env:MYOBUNDLE_ND2_DIR = "C:\path\to\nd2 samples"; python -m pytest -q
```

## Quick start

```bash
python myobundle_analysis.py
```

1. Enter `1`, `2` or `3` at the menu.
2. Say whether the recording is a frame folder (`1`, the default) or a single file (`2`: ND2, AVI, MP4, MOV or multi-page TIFF).
3. Select the folder or the file. The file dialog lists `.nd2 .avi .mp4 .mov .tif .tiff` files.
4. Answer the question for that input form, if any:
   - frame folder: the script shows how many frames it found and the first and last names. Type a pattern to narrow them, or press Enter to keep all;
   - video file: confirm the frame rate. The file's own value is the default;
   - ND2 file with more than one channel: choose the channel by name or number.
5. Choose the reference axis for 0° (see [Sign conventions](#sign-conventions)).
6. Select an output folder, or press Cancel to use the default output folder (see [Outputs](#outputs)).

The script prints progress, saves a CSV file, an Excel workbook and a PNG figure, and then opens the figure. Close the figure window to end the run.

## Input data

A recording can be given in three forms:

| Input form | What to select | Frame rate | Pixel size |
|---|---|---|---|
| Frame folder | A folder with one image file per frame | `FPS` | `PIXEL_TO_UM_RATIO` |
| Video file | An AVI, MP4, MOV or multi-page TIFF file | Confirmed by you (the file's value is the default) | `PIXEL_TO_UM_RATIO` |
| ND2 file | A Nikon NIS-Elements `.nd2` file | From the file | From the file |

### Frame folder

- **Every image in the folder is loaded:** all `.png .tif .tiff .jpg .jpeg .bmp` files, in any letter case. No file-name pattern is needed.
- **Optional pattern.** After the count and the first and last names are shown, you can type a pattern such as `*_ach_*.png` to keep only matching files (the match ignores case). Press Enter to keep all frames. Use this when a folder holds more than one series.
- **Frame order** comes from the numbers in the file names (`frame_2` before `frame_10`), so zero-padding is not required.
- **Bit depth.** 16-bit images are reduced to 8-bit by dividing by 256, as in earlier versions, so results stay reproducible.

### Video file

- **Formats:** AVI, MP4 and MOV files that OpenCV can open, and multi-page TIFF files (one frame per page, as saved by ImageJ or Fiji). The file is read one frame at a time and is never loaded whole.
- **Frame rate.** The script asks you to confirm the frame rate. The default is the rate stored in the file, or `FPS` if the file stores none (TIFF). Check it: an exported video often stores a playback rate, not the acquisition rate.
- **Pixel size** is always `PIXEL_TO_UM_RATIO`. Video files carry no calibration the script can use.
- **Bit depth.** Colour frames are converted to grayscale. 16-bit TIFF pages are divided by 256, as in a frame folder.

### ND2 file

- **Calibration from the file.** The pixel size is the file's calibrated X pixel size. The frame rate is 1000 / the mean frame interval in ms, from the time loop's period statistics or, failing that, from the per-frame timestamps. If either is missing, the script uses `PIXEL_TO_UM_RATIO` or `FPS` and prints a warning naming the value used. The values used are always printed.
- **Bit-depth scaling.** Raw values are divided by 2^(significant bits − 8) and clipped to 0–255. 12-bit data, as written by the Nikon A1plus, is divided by 16, so the full contrast of the recording is kept.
- **Channels.** A file with one channel is used as it is. A file with more than one channel lists the channel names and asks which one to analyse.
- **One position, one Z plane.** Only time may vary. A file with more than one stage position or more than one Z plane stops with an error naming the dimension. Split the file in NIS-Elements first.
- **Metadata summary.** The script prints the dimensions, channel, pixel size, frame rate, bit depth, camera, objective NA and capture date, so you can check that you opened the right recording. All of the file's metadata is saved with the results (see [Outputs](#outputs)).
- **Memory.** Frames are read one at a time. The `nd2` package maps the file into memory, so the operating system may report a large working set (about 1.4 GB for a 2.4 GB file). These are pages of the file, not frames held by the script.

### All input forms

- **Frame 0 is the reference (rest) state.** All geometry is measured on the first frame.
- **At least two frames, all the same size.** The script stops with an error otherwise.
- **Grayscale is assumed.** Every frame is converted to 8-bit grayscale before analysis.
- **One bundle per field, brighter than the background.** The bundle is found with an Otsu threshold.
- **Analysis 1 only:** the bundle should run roughly vertically, with the MN end at the bottom of the image. Zone 1 starts at the lowest pixel of the bundle. The script prints a warning if the bundle runs more horizontally than vertically. Rotate the recording first if needed.

## Settings

Edit these at the top of `myobundle_analysis.py` if your acquisition differs:

| Setting | Default | Meaning |
|---|---|---|
| `FPS` | `15.0` | Frame rate (frames per second) for frame folders; the default offered for a video file that stores none; the fallback for an ND2 file without timing |
| `PIXEL_TO_UM_RATIO` | `2.49` | Pixel size in µm per pixel for frame folders and video files; the fallback for an ND2 file without calibration |
| `NUM_ZONES` | `5` | Number of longitudinal zones in Analysis 1 |
| `_FARNEBACK` | see script | Parameters for OpenCV Farnebäck optical flow, shared by all analyses |

The frame rate in use sets the time axis and the 3-s smoothing window. The pixel size in use converts all distances to µm. Both are printed at the start of every run.

## Sign conventions

After you choose an analysis, the script asks which reference axis defines 0°. The axis passes through the bundle's resting centroid (frame 0), not the image centre.

| Choice | Axis runs | Positive angle and displacement |
|---|---|---|
| `h` (horizontal) | left–right | midpoint above its rest position |
| `v` (vertical) | top–bottom | midpoint to the right of its rest position |

Choose the axis that is parallel to the bundle at rest: `v` for a vertical bundle, `h` for a horizontal one.

## Method

### Common steps

1. **Baseline geometry (frame 0).** Otsu thresholding separates the bundle from the background. Principal component analysis (PCA) of the foreground pixel coordinates gives the centroid, the long axis (first component) and the short axis (second component).
2. **Motion.** Dense optical flow (OpenCV Farnebäck) is computed between each pair of consecutive frames.
3. **Bending angle.** For a perpendicular midpoint displacement *d* and a bundle length *L*:

   θ = ± arctan(2|*d*| / *L*), in degrees.

   This is the angle between the rest axis and a straight line from a bundle end to the displaced midpoint. The sign comes from which side of the reference axis the tracked midpoint is on.
4. **Time.** Row *i* has time *i* / frame rate for frames *i* = 1 … *N* − 1, using the frame rate in use for the recording (see [Input data](#input-data)). Frame 0 is the reference, so it has no row.

### Analysis 1: spatiotemporal calcium wave

- **Kinematics.** Each frame, the optical flow at the frame-0 centroid pixel is projected onto the short axis, converted to µm and added to a running total, giving the radial displacement *d*. *L* is the distance along the long axis from the bottom pole to the far end of the bundle.
- **Zones.** The bundle is divided into `NUM_ZONES` equal-length zones along the frame-0 long axis, starting at the bottom pole (Zone 1, MN pole). In every frame, foreground pixels are found with that frame's own Otsu threshold and assigned to zones by their position along the frame-0 axis. Pixels beyond either end go into the end zones. Each zone's value is the mean gray value of its pixels, or 0 if it has none.
- **Smoothing.** Zone traces are smoothed with a trailing 3-s moving average (45 frames at 15 fps). This delays smoothed peaks by about 1.5 s relative to the raw signal. Delays between zones are not affected, because every zone is smoothed the same way.
- **Figure.** (A) radial displacement and bending angle; (B) smoothed traces of Zone 1, the middle zone and the last zone; (C) the same three traces stacked 25 gray levels apart; (D) kymograph of all zones.

### Analysis 2: global constriction and axial strain

- **Nodes.** Five points are placed on the frame-0 bundle: the two foreground pixels farthest out on either side of the long axis (thickness nodes), the two farthest along the long axis (end nodes), and the centroid. In each frame, every node moves by the optical flow at its current position.
- **Transverse constriction** (µm) = baseline thickness − current thickness, where thickness is the distance between the thickness nodes. Positive values mean the bundle got thinner.
- **Axial strain** (%) = (*L*₀ − *L*) / *L*₀ × 100, where *L* is the distance between the end nodes. Positive values mean the bundle got shorter.
- **Bending angle** uses the centroid node's displacement perpendicular to the long axis, with *L* = *L*₀.
- The angle panel of the figure is fixed at ±10°. Values outside that range are cut off in the plot, but not in the CSV or Excel files.

### Analysis 3: midpoint kinematics

Same midpoint measurement as Analysis 1, without the calcium zones. *L* is the full extent of the bundle along its long axis.

## Outputs

Files are written to the output folder you chose. If you press Cancel, the default output folder is used:

| Input form | Default output folder |
|---|---|
| Frame folder | `results` inside the frame folder |
| Video file or ND2 file | `<file name>_results` next to the file (for example `recording_003_results` for `recording_003.nd2`) |

File names are fixed, so a second run into the same folder overwrites the first. Use one output folder per recording; the default output folders already do this.

| Analysis | Files | Columns |
|---|---|---|
| 1 | `Glutamate_Wave_Master_Output.csv`, `.xlsx`; `Glutamate_Wave_4panel.png` | `Time (s)`, `Radial_Displacement_um`, `Angular_Bending_deg`, `Zone_1_Smoothed` … `Zone_N_Smoothed` |
| 2 | `ACh_kinematics_output.csv`, `.xlsx`; `ACh_constriction_3panel.png` | `Time (s)`, `Transverse_Constriction_um`, `Axial_Strain_Pct`, `Angular_Bending_deg` |
| 3 | `Glutamate_test_kinematics_output.csv`, `.xlsx`; `Glutamate_kinematics.png` | `Time (s)`, `Radial_Displacement_um`, `Angular_Displacement_deg` |

The Excel workbooks hold the same data, plus one sheet per figure panel with exactly the values plotted (Analysis 1: `All_Data`, `A_Kinematics`, `B_Zones_1_3_5`, `C_Waterfall`, `D_Kymograph`; Analysis 2: `All_Data`, `1_Constriction`, `2_Axial_Strain`, `3_Angular_Bending`; Analysis 3: `Kinematics`).

### ND2 metadata

When the recording is an ND2 file, every analysis also saves the file's acquisition metadata. Frame folders and video files produce none of these files or sheets.

| Output | Contents |
|---|---|
| `<file name>_nd2_metadata.json` | All file-level metadata (attributes, experiment loops, channels, voxel size, text info, the full metadata tree), the channel, bit depth, pixel size and frame rate used for the run, and the per-frame table. UTF-8. |
| `<file name>_nd2_frame_metadata.csv` | The per-frame table, one row per frame: timestamp, and the laser power, detector voltage, stage X/Y/Z and focus status columns found in the file. UTF-8 with a byte-order mark, so that Excel shows `µ` correctly; other readers may need `encoding="utf-8-sig"`. |
| `Metadata` sheet in each Excel workbook | The file-level metadata as Key → Value rows. Nested keys are joined with ` / `. Values longer than an Excel cell allows are cut, with a note pointing to the JSON file. |
| `Frame_Metadata` sheet in each Excel workbook | The per-frame table. |

The two sheets come after the analysis's own sheets. The terminal summary described in [ND2 file](#nd2-file) is printed at the start of the run. A garbled `µ` in a metadata key is repaired when the files are written.

## Limitations and checks

- **Displacements accumulate frame-to-frame flow.** Small errors add up over a recording (drift), and fast or large movements can be underestimated. In tests on synthetic textured bundles moved by a known amount, the radial displacement followed the true motion closely in shape (r > 0.99) but peaked at about 75–80% of the true amplitude. Check a few frames against a manual measurement.
- **Analyses 1 and 3 read the flow at a fixed pixel** (the frame-0 centroid). Once the bundle has moved more than a few pixels, that pixel no longer sits on the same piece of tissue. Analysis 2 moves its nodes with the tissue.
- **Analysis 2 thickness and end nodes are single pixels on the bundle edge.** Optical flow is weak where the background has no texture, so these nodes can slip off the edge and drift. In a synthetic test where the bundle swayed without changing thickness, the constriction trace drifted by tens of µm. Validate on your own recordings, for example by overlaying the tracked nodes on the frames or comparing with the bundle width measured from thresholded frames.
- **Calcium values are raw gray values,** not ΔF/F₀, and are not corrected for photobleaching. Each frame is thresholded separately, so changes in brightness also change which pixels are counted.
- **Zone positions are fixed from frame 0.** If the bundle slides along its length, pixels move between zones.
- **The time axis assumes an even frame interval.** For an ND2 file, the frame rate is the mean of the real intervals, which can vary (65.7–95.9 ms in the sample files, mean 66.66 ms). Row *i* is placed at *i* / frame rate, not at the real timestamp of frame *i*. The real timestamps are saved in the ND2 metadata files; check them for dropped or slow frames.
- **ND2 frames are scaled, not windowed.** Raw values are divided by 2^(bits − 8), so pixels at the top of the detector range become 255. Saturated pixels in the recording stay saturated.

## Repository contents

| File or folder | Purpose |
|---|---|
| `myobundle_analysis.py` | The analysis script |
| `requirements.txt` | Python packages needed to run the script |
| `requirements-dev.txt` | Extra packages for development (pytest) |
| `tests/` | Automated tests (pytest) for reading frame folders, video files and ND2 files |
| `GLOSSARY.md` | Terms used in this project (recording, frame folder, video file, ND2 file, frame 0) |
| `CHANGELOG.md` | Changes between versions |
| `CITATION.cff` | Citation metadata (GitHub shows a "Cite this repository" button) |
| `LICENSE` | MIT License |
| `docs/agents/` | Notes for AI coding agents: where the glossary and issue tracker are, and the triage labels |
| `.scratch/` | Feature specs and tickets (local Markdown issue tracker) |

## Citation

If you use this code, please cite it using the metadata in [`CITATION.cff`](CITATION.cff).

## License

MIT License. See [`LICENSE`](LICENSE).
