# Myobundle calcium and kinematics analysis

`myobundle_analysis.py` measures calcium-wave propagation and mechanical deformation (bending, transverse constriction, axial strain) of engineered skeletal-muscle bundles (myobundles) from fluorescence time-lapse image sequences.

It was developed for the PRISM (Proprioceptive Integrated Smart Myobots) triculture platform in the Cullen Laboratory, Department of Neurosurgery, University of Pennsylvania. In PRISM, GCaMP-expressing C2C12 myobundles are innervated by motor neurons (MN). The script works on any image sequence that shows one elongated tissue brighter than its background.

## Analyses

Run the script and pick one analysis from the menu:

| Menu | Analysis | Typical stimulus | Measures | Default file pattern |
|---|---|---|---|---|
| 1 | Spatiotemporal calcium wave | Glutamate | Calcium intensity in longitudinal zones (kymograph), midpoint radial displacement, bending angle | `C2C12-GCAMP+MN-Chronos+DRG-RCAMP_DIV18_10x_glut_*.png` |
| 2 | Global constriction and axial strain | Acetylcholine (ACh) | Change in thickness, change in length, bending angle | `C2C12-GCAMP+MN-Chronos+DRG-RCAMP_DIV18_10x_ach_*.png` |
| 3 | Midpoint kinematics | Glutamate | Midpoint radial displacement, bending angle | `Tracking*.png` |

If no files in the folder match the default pattern, the script lists what it found and asks for a pattern (for example `*.png`).

## Installation

Requires Python 3.9 or newer.

```bash
pip install -r requirements.txt
```

The folder and option dialogs use tkinter. It ships with the python.org installers for Windows and macOS. On Linux, install it with `sudo apt install python3-tk`; on macOS with Homebrew Python, use `brew install python-tk`. Without tkinter, the script asks for the image folder in the terminal and writes results to a `results` subfolder.

Tested with Python 3.13, OpenCV 5.0, NumPy 2.5, pandas 3.0, Matplotlib 3.11 and openpyxl 3.1.

## Quick start

```bash
python myobundle_analysis.py
```

1. Enter `1`, `2` or `3` at the menu.
2. Select the folder that contains the image frames.
3. Choose the reference axis for 0° (see [Sign conventions](#sign-conventions)).
4. Select an output folder, or press Cancel to use a `results` subfolder inside the image folder.

The script prints progress, saves a CSV file, an Excel workbook and a PNG figure, and then opens the figure. Close the figure window to end the run.

## Input data

- **One frame per file, one folder per recording.** Any format OpenCV reads (PNG, TIFF, JPEG, BMP).
- **Frame order** comes from the numbers in the file names (`frame_2` before `frame_10`), so zero-padding is not required.
- **Frame 0 is the reference (rest) state.** All geometry is measured on the first frame.
- **All frames must be the same size.** The script stops with an error if one is not.
- **Grayscale is assumed.** Colour images are converted to grayscale. 16-bit images are reduced to 8-bit (divided by 256) when read.
- **One bundle per field, brighter than the background.** The bundle is found with an Otsu threshold.
- **Analysis 1 only:** the bundle should run roughly vertically, with the MN end at the bottom of the image. Zone 1 starts at the lowest pixel of the bundle. The script prints a warning if the bundle runs more horizontally than vertically. Rotate the images first if needed.

## Settings

Edit these at the top of `myobundle_analysis.py` if your acquisition differs:

| Setting | Default | Meaning |
|---|---|---|
| `FPS` | `15.0` | Frame rate (frames per second); sets the time axis and the 3-s smoothing window |
| `PIXEL_TO_UM_RATIO` | `2.49` | Pixel size in µm per pixel |
| `NUM_ZONES` | `5` | Number of longitudinal zones in Analysis 1 |
| `_FARNEBACK` | see script | Parameters for OpenCV Farnebäck optical flow, shared by all analyses |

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
4. **Time.** Row *i* has time *i* / `FPS` for frames *i* = 1 … *N* − 1. Frame 0 is the reference, so it has no row.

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

Files are written to the output folder you chose. File names are fixed, so a second run into the same folder overwrites the first. Use one output folder per recording; the default `results` subfolder already does this.

| Analysis | Files | Columns |
|---|---|---|
| 1 | `Glutamate_Wave_Master_Output.csv`, `.xlsx`; `Glutamate_Wave_4panel.png` | `Time (s)`, `Radial_Displacement_um`, `Angular_Bending_deg`, `Zone_1_Smoothed` … `Zone_N_Smoothed` |
| 2 | `ACh_kinematics_output.csv`, `.xlsx`; `ACh_constriction_3panel.png` | `Time (s)`, `Transverse_Constriction_um`, `Axial_Strain_Pct`, `Angular_Bending_deg` |
| 3 | `Glutamate_test_kinematics_output.csv`, `.xlsx`; `Glutamate_kinematics.png` | `Time (s)`, `Radial_Displacement_um`, `Angular_Displacement_deg` |

The Excel workbooks hold the same data, plus one sheet per figure panel with exactly the values plotted (Analysis 1: `All_Data`, `A_Kinematics`, `B_Zones_1_3_5`, `C_Waterfall`, `D_Kymograph`; Analysis 2: `All_Data`, `1_Constriction`, `2_Axial_Strain`, `3_Angular_Bending`; Analysis 3: `Kinematics`).

## Limitations and checks

- **Displacements accumulate frame-to-frame flow.** Small errors add up over a recording (drift), and fast or large movements can be underestimated. In tests on synthetic textured bundles moved by a known amount, the radial displacement followed the true motion closely in shape (r > 0.99) but peaked at about 75–80% of the true amplitude. Check a few frames against a manual measurement.
- **Analyses 1 and 3 read the flow at a fixed pixel** (the frame-0 centroid). Once the bundle has moved more than a few pixels, that pixel no longer sits on the same piece of tissue. Analysis 2 moves its nodes with the tissue.
- **Analysis 2 thickness and end nodes are single pixels on the bundle edge.** Optical flow is weak where the background has no texture, so these nodes can slip off the edge and drift. In a synthetic test where the bundle swayed without changing thickness, the constriction trace drifted by tens of µm. Validate on your own recordings, for example by overlaying the tracked nodes on the frames or comparing with the bundle width measured from thresholded frames.
- **Calcium values are raw gray values,** not ΔF/F₀, and are not corrected for photobleaching. Each frame is thresholded separately, so changes in brightness also change which pixels are counted.
- **Zone positions are fixed from frame 0.** If the bundle slides along its length, pixels move between zones.

## Repository contents

| File | Purpose |
|---|---|
| `myobundle_analysis.py` | The analysis script |
| `requirements.txt` | Python packages |
| `CHANGELOG.md` | Changes between versions |
| `CITATION.cff` | Citation metadata (GitHub shows a "Cite this repository" button) |
| `LICENSE` | MIT License |

## Citation

If you use this code, please cite it using the metadata in [`CITATION.cff`](CITATION.cff).

## License

MIT License. See [`LICENSE`](LICENSE).
