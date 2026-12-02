# MicroCountry

A persistent country simulation in Python, backed by a single SQLite
database (`saves/microcountry.db`).

## Requirements

- Python 3.10+
- `numpy` — procedural world generation
- `pygame-ce` — interactive world viewer (imported as `pygame`)

## Setup

```
python -m pip install -r requirements.txt
```

## Run

```
python main.py
```

Menu options cover the simulation clock, citizen population generation,
population statistics, world generation/viewing, and full civilization
regeneration.

The simulation clock advances **two average simulated months per real day**
(about 60.87 simulated days, or roughly five simulated years per real month).
This is configured in `simulation/clock.py`.

Regeneration replaces the world, all citizens and all parties atomically.
The simulation clock and event history are preserved, and citizen IDs are
never reused.

Citizen ages and life stages are derived from each citizen's permanent
`birth_date` and the simulation clock, so they update automatically without
being written back to the database.

## Reproduction and mortality

The population is dynamic. Once per completed simulated month the engine
processes:

- **Mortality** — an age-dependent annual probability. Deaths set
  `is_alive = 0` and record `death_date`; deceased citizens are kept as
  historical records.
- **Reproduction** — one living fertile male and one living fertile female
  are required. Adults (18–39) have normal fertility and middle-aged
  citizens (40–59) have reduced fertility; teens, seniors and the elderly
  are not fertile.

Newborns are stored permanently with parent references (`mother_id`,
`father_id`) and a row in the `births` table. Population capacity defaults to
2,000 living citizens; births stop at capacity and deaths free space.
Probabilities and capacity live in `simulation/config.py`.

The persisted `engine_state` checkpoint prevents a simulated month from
being processed twice, so closing and reopening the program never duplicates
births or deaths. The existing simulation clock remains the only time source.

## Tests

```
python tests\test_citizens.py
python tests\test_world.py
python tests\test_regeneration.py
python tests\test_aging.py
python tests\test_lifecycle.py
```
