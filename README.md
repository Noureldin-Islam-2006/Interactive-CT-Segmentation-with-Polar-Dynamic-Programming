<h1 align="center">Polar CT</h1>

<p align="center">
  <strong>Interactive CT segmentation with polar dynamic programming</strong><br>
  Click inside a structure, watch the algorithm trace its boundary, and export a filled mask.
</p>

![The right kidney contour grows as the solver backtracks from 359° to 0° across the polar image.](docs/backtracking.gif)

The **pink dot** is your click. The **white dot** shows the same boundary point in two views. On the left, it moves around the kidney. On the right, it follows the edge of the tissue in a strip made by unrolling 360 rays around your click.

## Run the app

From the project folder with **Python 3.11–3.13**, run

```sh
python -m pip install -r requirements.txt
python app.py
```

The PySide6 app opens with **Right kidney / 145** already segmented. Choose **DP table** below the scan and press **Replay**. Pause with <kbd>Space</kbd>, then use **−1** or **+1** to follow a single decision.

![PySide6 desktop app paused at ray 179 with the CT scan, predecessor costs and segmentation controls visible.](docs/desktop.png)

The white frame marks the current cell. The amber cell is the predecessor the solver chose. The sidebar shows how the numbers add up.

**Current cost = predecessor cost + jump penalty + edge cost**

Strong edges cost less. A jump in radius costs **λ × the number of pixels moved**. The solver checks every allowed starting radius and includes the cost of closing the contour. Replay follows the winning path backward.

## What happens when you increase λ?

![The same kidney at three smoothness weights. The area falls from 3,795 to 3,360 to 2,933 square pixels.](docs/smoothness.png)

At **0.1**, the outline follows the elongated kidney. At **3.5**, it cuts across the ends. At **8.0**, every ray has the same 30 px radius. The result is a circle that misses part of the kidney.

To try it, load **Right kidney / 145**, set **Min radius** to **8 px** and **Max jump K** to **2**, then change **Smoothness λ**.

<details>
<summary><strong>Try a small target or your own scan</strong></summary>

- Load **Small target / 101**. The closest part of this boundary is only 6 px from the seed. Keep the default **Min radius** of 2 px. If a nearby edge pulls the contour away, try a **Search radius** of 20 px.
- Open a grayscale PNG, JPEG, BMP or TIFF and click near the center of the target. Scroll to zoom, right-drag to pan, and use **Fit image** to reset the view. Brightness only changes the display.
- Choose **Bright to dark** for a bright structure against darker tissue. Reverse it for a dark structure, or try **Either direction**.
- **Export mask** saves the complete main mask as a PNG, even when replay is paused. The optional outer wall looks for a second edge 8–35 px farther out.

</details>

<details>
<summary><strong>Reproduce the report results</strong></summary>

After loading each sample, set the minimum radius to **8 px**. Use a search radius of 139 px, bright-to-dark edges, λ = 0.15 and K = 2.

| Slice | Target | Seed (x, y) | Mask area (px²) |
| --- | --- | --- | ---: |
| 145 | Right kidney | (146, 149) | 3,788 |
| 040 | Aorta | (248, 165) | 429 |
| 101 | Aorta | (256, 137) | 346 |

</details>

<details>
<summary><strong>Explore the code</strong></summary>

- [segmentation.py](segmentation.py) implements polar sampling, edge costs, closed-path search, backtracking and mask creation independently of Qt.
- [viewer.py](viewer.py) draws the scan, polar strip and DP table.
- [app.py](app.py) handles files, controls, background computation and playback.
- [style.qss](style.qss) styles the desktop interface.

</details>

---

**Scope** · This teaching demo uses three [CC0 CT slices by Mikael Häggström](https://commons.wikimedia.org/wiki/Scrollable_computed_tomography_images_of_a_normal_abdomen_and_pelvis) from one scan. Each ray can cross the outline only once, so deep indentations and nearby tissue can mislead the solver. The masks have no clinical validation.
