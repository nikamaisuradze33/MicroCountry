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
population statistics, and world generation/viewing.

## Tests

```
python tests\test_citizens.py
python tests\test_world.py
```
