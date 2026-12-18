import cv2
import numpy as np


NUM_ANGLES = 360
R_MIN = 2
GAUSSIAN_SIGMA = 1.5
NORM_PERCENTILE = 98


def polar_strip(image, center, max_r, min_radius=R_MIN):
    if not 1 <= min_radius <= max_r - 2:
        raise ValueError("Leave one sample on each side of the boundary.")
    height, width = image.shape
    angles = np.linspace(0, 2 * np.pi, NUM_ANGLES, endpoint=False)
    radius = np.arange(max_r)[:, None]
    x = (center[0] + radius * np.cos(angles)).astype(np.float32)
    y = (center[1] + radius * np.sin(angles)).astype(np.float32)
    inside = (x >= 0) & (x <= width - 1) & (y >= 0) & (y <= height - 1)

    image = image.astype(np.float32)
    if GAUSSIAN_SIGMA > 0:
        image = cv2.GaussianBlur(image, (0, 0), GAUSSIAN_SIGMA)
    strip = cv2.remap(image, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    valid = np.zeros_like(inside)
    valid[1:-1] = inside[:-2] & inside[1:-1] & inside[2:]
    valid[:min_radius] = False
    return strip, angles, valid

def edge_cost(strip, valid, polarity):
    change = np.zeros_like(strip)
    change[1:-1] = strip[2:] - strip[:-2]
    if polarity == "bright_to_dark":
        strength = np.maximum(-change, 0)
    elif polarity == "dark_to_bright":
        strength = np.maximum(change, 0)
    else:
        strength = np.abs(change)

    if not valid.any():
        raise ValueError("Too little space around this seed. Click farther from the image edge.")
    scale = np.percentile(strength[valid], NORM_PERCENTILE)
    if scale == 0:
        scale = strength[valid].max()
    cost = 1 - np.clip(strength / max(scale, 1e-8), 0, 1)
    cost[~valid] = np.inf
    return cost

def dp_step(previous, edge, k, lam, parents=None):
    best = np.full_like(previous, np.inf)
    rows = np.arange(edge.size)
    for offset in range(-k, k + 1):
        target = rows[max(0, -offset):edge.size - max(0, offset)]
        source = target + offset
        penalty = lam * abs(offset)
        candidate = previous[..., source] + penalty
        if parents is not None:
            better = candidate < best[target]
            parents[target[better]] = source[better]
        best[..., target] = np.minimum(best[..., target], candidate)
    return best + edge

def closed_path(cost, k, lam):
    radius_count, angle_count = cost.shape
    starts = np.flatnonzero(np.isfinite(cost[:, 0]))
    if not starts.size or not np.all(np.isfinite(cost).any(axis=0)):
        raise ValueError("No valid closed contour at this seed.")
    k = min(k, radius_count - 1)

    # Each row represents a different starting radius.
    previous = np.full((starts.size, radius_count), np.inf)
    previous[np.arange(starts.size), starts] = cost[starts, 0]
    for angle in range(1, angle_count):
        previous = dp_step(previous, cost[:, angle], k, lam)

    # Pay for the last jump back to the first ray.
    jump = np.abs(np.arange(radius_count) - starts[:, None])
    previous += lam * jump
    previous[jump > k] = np.inf
    start_index, end = np.unravel_index(previous.argmin(), previous.shape)
    if not np.isfinite(previous[start_index, end]):
        raise ValueError("No valid closed contour at this seed.")

    # Only the winning start needs a full table and predecessor pointers.
    start = starts[start_index]
    previous = np.full(radius_count, np.inf)
    previous[start] = cost[start, 0]
    table = np.empty((angle_count, radius_count))
    table[0] = previous
    parents = np.zeros((angle_count, radius_count), dtype=int)
    for angle in range(1, angle_count):
        previous = dp_step(previous, cost[:, angle], k, lam, parents[angle])
        table[angle] = previous

    path = np.empty(angle_count, dtype=int)
    path[-1] = end
    for angle in range(angle_count - 1, 0, -1):
        path[angle - 1] = parents[angle, path[angle]]
    return path, table.T, parents.T

def contour_and_mask(path, angles, center, shape):
    x = center[0] + path * np.cos(angles)
    y = center[1] + path * np.sin(angles)
    contour = np.rint(np.column_stack((x, y))).astype(np.int32)
    mask = np.zeros(shape, dtype=np.uint8)
    cv2.fillPoly(mask, [contour], 1)
    return contour, mask


def segment(image, center, radius, polarity, k, lam, outer, min_radius=R_MIN):
    strip, angles, valid = polar_strip(image, center, radius, min_radius)
    cost = edge_cost(strip, valid, polarity)
    if not np.any(cost < 1):
        raise ValueError("No edges found. Try another seed or polarity.")
    path, table, parents = closed_path(cost, k, lam)
    contour, mask = contour_and_mask(path, angles, center, image.shape)
    wall = None
    if outer:
        gap = np.arange(radius)[:, None] - path
        band = valid & (gap >= 8) & (gap <= 35)
        if band.any(axis=0).all():
            wall_cost = edge_cost(strip, band, "bright_to_dark")
            if np.any(wall_cost < 1):
                wall_path, _, _ = closed_path(wall_cost, k, lam)
                wall, _ = contour_and_mask(wall_path, angles, center, image.shape)
    return dict(strip=strip, cost=cost, path=path, table=table, parents=parents,
                contour=contour, mask=mask, wall=wall, lam=lam)
