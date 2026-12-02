"""Configurable parameters for Microcountry's citizen lifecycle systems."""

# Hard population limit. Births stop at this number; deaths free space.
# Counting is always done on living citizens, so historical records may
# exceed the limit without blocking future births.
POPULATION_CAPACITY = 2000

# Annual probability that an eligible citizen gives birth, by life stage.
# Only "adult" and "middle_aged" are fertile; middle age is much rarer.
FERTILITY_ANNUAL = {
    "adult": 0.18,
    "middle_aged": 0.02,
}

# Minimum simulated days between two births by the same mother.
BIRTH_SPACING_DAYS = 300

# Annual mortality probability by minimum age. Rates must not decrease.
MORTALITY_ANNUAL = (
    (0, 0.0008),
    (13, 0.0012),
    (18, 0.0015),
    (40, 0.005),
    (60, 0.02),
    (75, 0.07),
    (85, 0.18),
)

# Window used for displayed birth/death rates, in simulated days.
RATE_WINDOW_DAYS = 365
