"""Procedural terrain generation for Microcountry.

The algorithm here is unchanged from the original world module; it is kept
separate from package exports so the generator has no side effects.
"""

import numpy as np

# Tile IDs
DEEP_WATER = 0
SHALLOW_WATER = 1
SAND = 2
GRASS = 3
FOREST = 4
ROCK = 5
SNOW = 6

WATER_TILES = np.array([DEEP_WATER, SHALLOW_WATER], dtype=np.int16)

TILE_NAMES = (
    "Deep water",
    "Shallow water",
    "Sand",
    "Grass",
    "Forest",
    "Rock",
    "Snow",
)

TILE_COLORS = np.array([
    [20, 55, 120],
    [45, 110, 170],
    [210, 195, 130],
    [90, 150, 75],
    [45, 105, 55],
    [125, 125, 120],
    [235, 240, 245],
], dtype=np.uint8)


def generate_world(width, height, seed=None):
    """Generate a reproducible tile grid and terrain information."""
    rng = np.random.default_rng(seed)
    actual_seed = int(rng.integers(0, 2**32))
    rng = np.random.default_rng(actual_seed)

    y, x = np.mgrid[0:height, 0:width]

    elevation = np.zeros((height, width), dtype=np.float32)
    for scale, weight in ((64, 0.20), (32, 0.28), (16, 0.32), (8, 0.20)):
        sample_w = max(2, width // scale)
        sample_h = max(2, height // scale)
        coarse = rng.random((sample_h, sample_w), dtype=np.float32)
        small = np.indices((height, width), dtype=np.float32)
        sy = small[0] * (sample_h - 1) / max(1, height - 1)
        sx = small[1] * (sample_w - 1) / max(1, width - 1)
        y0 = np.floor(sy).astype(np.int32)
        x0 = np.floor(sx).astype(np.int32)
        y1 = np.minimum(y0 + 1, sample_h - 1)
        x1 = np.minimum(x0 + 1, sample_w - 1)
        fy = sy - y0
        fx = sx - x0
        top = coarse[y0, x0] * (1 - fx) + coarse[y0, x1] * fx
        bottom = coarse[y1, x0] * (1 - fx) + coarse[y1, x1] * fx
        elevation += (top * (1 - fy) + bottom * fy) * weight

    moisture = rng.random((height, width), dtype=np.float32)

    cx = width / 2
    cy = height / 2
    distance = np.sqrt(((x - cx) / cx) ** 2 + ((y - cy) / cy) ** 2)
    elevation -= np.maximum(distance - 0.45, 0) * 0.35

    tiles = np.full((height, width), GRASS, dtype=np.int16)
    tiles[elevation < 0.30] = DEEP_WATER
    tiles[(elevation >= 0.30) & (elevation < 0.38)] = SHALLOW_WATER
    tiles[(elevation >= 0.38) & (elevation < 0.43)] = SAND
    tiles[(elevation >= 0.43) & (elevation < 0.72) & (moisture > 0.55)] = FOREST
    tiles[elevation >= 0.72] = ROCK
    tiles[elevation >= 0.82] = SNOW

    return tiles, {
        "seed": actual_seed,
        "elevation": elevation,
        "moisture": moisture,
    }
