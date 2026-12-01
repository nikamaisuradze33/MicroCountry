"""Full civilization regeneration for Microcountry.

Replaces the world, every citizen and every party in a single transaction.
The simulation clock and the append-only event history are preserved, and
citizen IDs are never reused (AUTOINCREMENT continues).
"""

import json
from datetime import datetime, timezone

from database.database import transaction
from simulation.citizens import (
    CITIZEN_INSERT_SQL,
    POPULATION_SIZE,
    build_population,
)
from simulation.clock import peek_simulation_date
from world.storage import (
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    build_world,
)


def regenerate_civilization(
    world_seed=None,
    population_seed=None,
    count=POPULATION_SIZE,
    width=DEFAULT_WIDTH,
    height=DEFAULT_HEIGHT,
):
    """Generate a fresh world and population and replace the current ones.

    Returns {"world": {...}, "population": {...}}. Raises ValueError for
    invalid sizes or seeds; nothing is deleted until generation succeeds.
    """
    simulation_date = peek_simulation_date()

    rows, population_seed = build_population(
        seed=population_seed,
        count=count,
        simulation_date=simulation_date,
    )
    _tiles, info, world_seed, summary = build_world(
        seed=world_seed,
        width=width,
        height=height,
    )

    real_timestamp = datetime.now(timezone.utc).isoformat()
    world_data = json.dumps(
        {**summary, "terrain_seed": info["seed"]},
        ensure_ascii=False,
    )
    event_data = json.dumps(
        {
            "world_seed": world_seed,
            "terrain_seed": info["seed"],
            "population_seed": population_seed,
            "count": count,
            "width": width,
            "height": height,
        },
        ensure_ascii=False,
    )

    with transaction() as db:
        db.execute("DELETE FROM citizens")
        db.execute("DELETE FROM parties")
        db.execute("DELETE FROM worlds")

        db.execute("""
            INSERT INTO worlds (
                id, seed, terrain_seed, width, height,
                simulation_date, generated_at, data_json
            ) VALUES (1, ?, ?, ?, ?, ?, ?, ?)
        """, (
            world_seed,
            info["seed"],
            width,
            height,
            simulation_date.isoformat(),
            real_timestamp,
            world_data,
        ))

        db.executemany(CITIZEN_INSERT_SQL, rows)

        db.execute("""
            INSERT INTO events (
                event_type, description, simulation_date,
                real_timestamp, data_json
            ) VALUES (?, ?, ?, ?, ?)
        """, (
            "civilization_regenerated",
            f"Regenerated world and {count} citizens",
            simulation_date.isoformat(),
            real_timestamp,
            event_data,
        ))

    return {
        "world": {
            "seed": world_seed,
            "terrain_seed": info["seed"],
            "width": width,
            "height": height,
            "summary": summary,
        },
        "population": {"count": count, "seed": population_seed},
    }
