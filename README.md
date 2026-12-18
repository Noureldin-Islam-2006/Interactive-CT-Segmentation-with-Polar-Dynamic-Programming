# Interactive CT Segmentation with Polar Dynamic Programming

Run these commands from the project folder with Python 3.11–3.13.

```sh
python -m pip install -r requirements.txt
python app.py
```

The viewer opens the right kidney example. Select another sample or open a grayscale PNG, JPEG, BMP or TIFF and click near the center of the target. The wheel zooms, right-drag pans, and **Fit image** restores the full slice. Brightness affects only the display.

## Small targets

Try **Small target / 101** at (413, 204). **Min radius** defaults to 2 px and can go down to 1 px. Click near the center. If a stronger nearby edge attracts the contour, reduce **Search radius** to 20 px for this example. A search of R samples allows radii up to R - 2 because each edge needs a sample on either side.

## Live demo

1. Select **DP table** underneath the scan and click **Replay**. The white frame starts on ray 359. The amber cell is its chosen predecessor, and teal marks the path recovered so far.
2. Pause with **Space**. Click a column to inspect that ray, or use **−1** and **+1** to move through the replay. The sidebar shows the predecessor cost, jump penalty and edge cost that add up to the current cost. The table shows a moving window of the winning start's accumulated costs.
3. Switch to **Edge cost** or **Polar intensity** while playing. The white dot on the scan follows the same boundary point. At ray 0 the contour closes, and the sidebar shows the closing jump and final cost.
4. On the kidney sample try λ = 0.1, 3.5 and 8.0 with K = 2. A large penalty can force a circle. **Export mask** saves the complete main mask as a PNG, including when playback is paused.

## Report examples

Set **Min radius** to 8 px after loading each sample to reproduce the original experiment.

| Slice | Target | Seed (x, y) | Mask area (px²) |
| --- | --- | --- | --- |
| 145 | Right kidney | (146, 149) | 3,788 |
| 040 | Aorta | (248, 165) | 429 |
| 101 | Aorta | (256, 137) | 346 |

These values use λ = 0.15, a jump limit of 2 pixels, and bright-to-dark edges. The optional outer wall searches for a second outward drop 8–35 pixels beyond the main contour. Backtracking follows the main contour only.

## Code

- `segmentation.py` samples the polar image, computes edge costs, solves for a closed path and creates the mask. It has no GUI dependencies.
- `viewer.py` draws the scan, polar views and DP table.
- `app.py` handles file selection, the background calculation, controls and playback.
- `style.qss` contains the Qt stylesheet.

The three sample PNGs are axial crops from [Mikael Häggström’s CC0 abdominal CT series](https://commons.wikimedia.org/wiki/Scrollable_computed_tomography_images_of_a_normal_abdomen_and_pelvis). The examples demonstrate the algorithm on one scan. Each ray can describe one boundary crossing, so a single filled contour can miss deep indentations or include neighboring tissue.
