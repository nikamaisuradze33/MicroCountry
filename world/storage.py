"""Persistent world storage for Microcountry.

Only the world's seeds, size and metadata are stored. The tile grid itself
is regenerated deterministically from the saved seed, so the database stays
small and the world is always reproducible.

The seed passed to generate_world() is the reproducible seed; the generator
derives an internal terrain seed from it, which is stored for display.
"""

import json
import secrets
from datetime import datetime, timezone

import numpy as np

from database.database import connection, transaction
from simulation.clock import peek_simulation_date
from world.generator import TILE_NAMES, WATER_TILES, generate_world

DEFAULT_WIDTH = 512
DEFAULT_HEIGHT = 512


class WorldExistsError(RuntimeError):
    """Raised when generation is attempted with a world already saved."""


class WorldNotFoundError(RuntimeError):
    """Raised when the saved world is missing."""


def world_exists():
    with connection() as db:
        return db.execute("SELECT 1 FROM worlds WHERE id = 1").fetchone() is not None


def get_world():
    """Return the saved world's metadata (including a parsed summary), or None."""
    with connection() as db:
        row = db.execute("""
            SELECT id, seed, terrain_seed, width, height,
                   simulation_date, generated_at, data_json
            FROM worlds WHERE id = 1
        """).fetchone()

    if row is None:
        return None

    record = dict(row)
    record["summary"] = (
        json.loads(record["data_json"]) if record["data_json"] else {}
    )
    return record


def terrain_summary(tiles):
    total = int(tiles.size)
    counts = {
        name: int(np.count_nonzero(tiles == tile_id))
        for tile_id, name in enumerate(TILE_NAMES)
    }
    water = int(np.count_nonzero(np.isin(tiles, WATER_TILES)))

    return {
        "tile_counts": counts,
        "land_ratio": (total - water) / total if total else 0.0,
    }


def _validate_dimensions(width, height):
    if width <= 0 or height <= 0:
        raise ValueError("World dimensions must be positive")


def _validate_seed(seed):
    if seed is None:
        return None

    seed = int(seed)
    if seed < 0:
        raise ValueError("Seed must be a non-negative whole number")

    return seed


def build_world(seed=None, width=DEFAULT_WIDTH, height=DEFAULT_HEIGHT):
    """Generate terrain without touching the database.

    Returns (tiles, info, seed, summary). A missing seed is chosen here so
    every generated world can be reproduced from its stored seed.
    """
    _validate_dimensions(width, height)
    seed = _validate_seed(seed)

    if seed is None:
        seed = secrets.randbits(31)

    tiles, info = generate_world(width, height, seed=seed)

    return tiles, info, seed, terrain_summary(tiles)


def create_world(seed=None, width=DEFAULT_WIDTH, height=DEFAULT_HEIGHT):
    """Generate and persist the world. Refuses to overwrite an existing one."""
    _validate_dimensions(width, height)
    _validate_seed(seed)

    if world_exists():
        raise WorldExistsError(
            "A world already exists; refusing to overwrite it."
        )

    tiles, info, seed, summary = build_world(seed, width, height)
    simulation_date = peek_simulation_date()
    real_timestamp = datetime.now(timezone.utc).isoformat()
    data_json = json.dumps(
        {**summary, "terrain_seed": info["seed"]},
        ensure_ascii=False,
    )

    with transaction() as db:
        existing = db.execute(
            "SELECT 1 FROM worlds WHERE id = 1"
        ).fetchone()
        if existing is not None:
            raise WorldExistsError(
                "A world already exists; refusing to overwrite it."
            )

        db.execute("""
            INSERT INTO worlds (
                id, seed, terrain_seed, width, height,
                simulation_date, generated_at, data_json
            ) VALUES (1, ?, ?, ?, ?, ?, ?, ?)
        """, (
            seed,
            info["seed"],
            width,
            height,
            simulation_date.isoformat(),
            real_timestamp,
            data_json,
        ))

        db.execute("""
            INSERT INTO events (
                event_type, description, simulation_date,
                real_timestamp, data_json
            ) VALUES (?, ?, ?, ?, ?)
        """, (
            "world_generated",
            f"Generated {width}x{height} world",
            simulation_date.isoformat(),
            real_timestamp,
            json.dumps(
                {
                    "seed": seed,
                    "terrain_seed": info["seed"],
                    "width": width,
                    "height": height,
                },
                ensure_ascii=False,
            ),
        ))

    return get_world()


def load_world():
    """Rebuild the saved world's tiles. Returns (tiles, info, record)."""
    record = get_world()
    if record is None:
        raise WorldNotFoundError(
            "No world has been generated yet. Generate one first."
        )

    tiles, info = generate_world(
        record["width"],
        record["height"],
        seed=record["seed"],
    )

    return tiles, info, record


def ensure_world(seed=None, width=DEFAULT_WIDTH, height=DEFAULT_HEIGHT):
    """Generate the world only if none is saved."""
    if world_exists():
        return None
    return create_world(seed=seed, width=width, height=height)
