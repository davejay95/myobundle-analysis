# Changelog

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
