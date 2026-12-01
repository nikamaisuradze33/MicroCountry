"""Configurable name datasets for citizen generation.

Each entry is (name, weight). Higher weights are more common. Replace or
extend these lists to change the population's naming patterns.
"""

MALE_FIRST_NAMES = (
    ("James", 3.0), ("John", 3.0), ("Robert", 2.5), ("Michael", 2.5),
    ("William", 2.2), ("David", 2.2), ("Richard", 1.8), ("Joseph", 1.8),
    ("Thomas", 1.6), ("Charles", 1.5), ("Daniel", 1.5), ("Matthew", 1.4),
    ("Anthony", 1.3), ("Mark", 1.3), ("Christopher", 1.2), ("Andrew", 1.2),
    ("Joshua", 1.1), ("Steven", 1.0), ("Kevin", 0.9), ("Brian", 0.9),
    ("George", 0.8), ("Edward", 0.8), ("Paul", 0.8), ("Peter", 0.7),
    ("Henry", 0.7), ("Jack", 0.7), ("Oliver", 0.6), ("Liam", 0.6),
    ("Noah", 0.6), ("Ethan", 0.5), ("Lucas", 0.5), ("Mason", 0.5),
    ("Logan", 0.4), ("Jacob", 0.5), ("Samuel", 0.5), ("Benjamin", 0.5),
    ("Alexander", 0.5), ("Patrick", 0.6), ("Sean", 0.5), ("Victor", 0.3),
)

FEMALE_FIRST_NAMES = (
    ("Mary", 3.0), ("Patricia", 2.5), ("Jennifer", 2.5), ("Linda", 2.2),
    ("Elizabeth", 2.2), ("Barbara", 2.0), ("Susan", 1.8), ("Jessica", 1.8),
    ("Sarah", 1.6), ("Karen", 1.5), ("Emily", 1.5), ("Emma", 1.4),
    ("Olivia", 1.3), ("Sophia", 1.2), ("Isabella", 1.1), ("Ava", 1.0),
    ("Mia", 0.9), ("Charlotte", 0.9), ("Amelia", 0.8), ("Anna", 0.9),
    ("Laura", 0.8), ("Julia", 0.7), ("Grace", 0.7), ("Hannah", 0.7),
    ("Rachel", 0.7), ("Rebecca", 0.6), ("Megan", 0.5), ("Alice", 0.6),
    ("Clara", 0.4), ("Ruth", 0.5), ("Helen", 0.6), ("Margaret", 0.7),
    ("Nancy", 0.6), ("Betty", 0.5), ("Sandra", 0.8), ("Ashley", 0.8),
    ("Victoria", 0.6), ("Zoe", 0.4), ("Nora", 0.4), ("Lily", 0.5),
)

LAST_NAMES = (
    ("Smith", 3.0), ("Johnson", 2.5), ("Williams", 2.2), ("Brown", 2.0),
    ("Jones", 2.0), ("Miller", 1.8), ("Davis", 1.7), ("Garcia", 1.6),
    ("Rodriguez", 1.5), ("Wilson", 1.5), ("Martinez", 1.4),
    ("Anderson", 1.3), ("Taylor", 1.3), ("Thomas", 1.2), ("Moore", 1.2),
    ("Jackson", 1.1), ("Martin", 1.1), ("Lee", 1.0), ("Perez", 1.0),
    ("Thompson", 1.0), ("White", 0.9), ("Harris", 0.9), ("Sanchez", 0.9),
    ("Clark", 0.8), ("Ramirez", 0.8), ("Lewis", 0.8), ("Robinson", 0.8),
    ("Walker", 0.7), ("Young", 0.7), ("Allen", 0.7), ("King", 0.7),
    ("Wright", 0.6), ("Scott", 0.6), ("Torres", 0.6), ("Nguyen", 0.6),
    ("Hill", 0.6), ("Flores", 0.5), ("Green", 0.5), ("Adams", 0.5),
    ("Nelson", 0.5), ("Baker", 0.5), ("Hall", 0.5), ("Rivera", 0.5),
    ("Campbell", 0.4), ("Mitchell", 0.4), ("Carter", 0.4),
    ("Roberts", 0.4), ("Gomez", 0.4), ("Phillips", 0.4), ("Evans", 0.4),
)


def random_first_name(rng, gender, datasets=None):
    if datasets is None:
        datasets = {"male": MALE_FIRST_NAMES, "female": FEMALE_FIRST_NAMES}

    entries = datasets[gender]
    names = [name for name, _ in entries]
    weights = [weight for _, weight in entries]
    return rng.choices(names, weights=weights, k=1)[0]


def random_last_name(rng, datasets=None):
    entries = LAST_NAMES if datasets is None else datasets
    names = [name for name, _ in entries]
    weights = [weight for _, weight in entries]
    return rng.choices(names, weights=weights, k=1)[0]
