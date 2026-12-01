"""Microcountry world package.

Terrain generation lives in world.generator; persistence lives in
world.storage; the pygame viewer lives in world.viewer.
"""

from world.generator import (
    DEEP_WATER,
    FOREST,
    GRASS,
    ROCK,
    SAND,
    SHALLOW_WATER,
    SNOW,
    TILE_COLORS,
    TILE_NAMES,
    WATER_TILES,
    generate_world,
)

__all__ = [
    "DEEP_WATER",
    "SHALLOW_WATER",
    "SAND",
    "GRASS",
    "FOREST",
    "ROCK",
    "SNOW",
    "WATER_TILES",
    "TILE_NAMES",
    "TILE_COLORS",
    "generate_world",
]
