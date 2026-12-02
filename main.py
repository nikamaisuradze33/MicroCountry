from simulation.clock import initialize_clock
from simulation.engine import initialize_engine, tick
from simulation.citizens import (
    PopulationExistsError,
    generate_population,
    population_count,
)
from simulation.demographics import print_report

MENU = """
1. View simulation date
2. Generate initial population
3. View population statistics
4. Generate world
5. View world
6. Regenerate world and civilization
7. Exit
"""


def confirm(prompt):
    return input(prompt).strip().lower() in ("yes", "y")


def generate_world_option():
    try:
        from world.storage import (
            WorldExistsError,
            create_world,
            get_world,
            world_exists,
        )
    except ImportError as error:
        print(f"World generation is unavailable: {error}")
        print("Install numpy to enable it.")
        return

    if world_exists():
        record = get_world()
        if record is not None:
            print(
                f"A world already exists (seed {record['seed']}, "
                f"{record['width']}x{record['height']}). No action taken."
            )
        else:
            print("A world record was found, but it could not be read.")
        return

    print("This will generate and save the world for this simulation.")
    if not confirm("Type 'yes' to confirm: "):
        print("Generation cancelled.")
        return

    seed_text = input(
        "Random seed (leave blank for a random seed): "
    ).strip()
    seed = None
    if seed_text:
        try:
            seed = int(seed_text)
        except ValueError:
            print("Seed must be a whole number. Generation cancelled.")
            return

    try:
        record = create_world(seed=seed)
    except (ValueError, WorldExistsError) as error:
        print(error)
        return

    if record is None:
        print("The world was generated, but its saved record could not be read.")
        return

    summary = record["summary"]
    print(
        f"Generated {record['width']}x{record['height']} world "
        f"(seed {record['seed']}, terrain seed {record['terrain_seed']})."
    )
    print(f"Land coverage: {summary.get('land_ratio', 0.0):.1%}")


def view_world_option():
    try:
        from world.storage import (
            WorldNotFoundError,
            get_world,
            load_world,
            world_exists,
        )
    except ImportError as error:
        print(f"World data is unavailable: {error}")
        print("Install numpy to enable it.")
        return

    if not world_exists():
        print("No world has been generated yet. Choose option 4 first.")
        return

    record = get_world()
    if record is None:
        print("The saved world record could not be read.")
        return

    summary = record.get("summary", {})
    print(
        f"World: {record['width']}x{record['height']}  |  "
        f"seed {record['seed']}  |  terrain seed {record['terrain_seed']}"
    )
    print(f"Land coverage: {summary.get('land_ratio', 0.0):.1%}")

    try:
        from world.viewer import show_world
    except ImportError as error:
        print(f"World viewer unavailable: {error}")
        print("Install pygame to view the world.")
        return

    try:
        tiles, info, _ = load_world()
        show_world(tiles, info)
    except WorldNotFoundError as error:
        print(error)
    except Exception as error:
        print(f"Could not open the world viewer: {error}")


def regenerate_option():
    try:
        from simulation.regeneration import regenerate_civilization
        from world.storage import get_world
    except ImportError as error:
        print(f"Regeneration is unavailable: {error}")
        print("Install numpy to enable it.")
        return

    citizens = population_count()
    world = get_world()

    print("This will permanently replace:")
    if world:
        print(
            f"  - the world (seed {world['seed']}, "
            f"{world['width']}x{world['height']})"
        )
    else:
        print("  - the world")
    if citizens:
        print(f"  - all {citizens:,} citizens and all political parties")
    else:
        print("  - all citizens and political parties")
    print("The simulation clock and event history are preserved.")
    print("Citizen IDs continue from the existing sequence and are never reused.")
    print()

    def read_seed(label):
        text = input(f"{label} (leave blank for random): ").strip()
        if not text:
            return None, True
        try:
            return int(text), True
        except ValueError:
            print(f"{label} must be a whole number.")
            return None, False

    world_seed, ok = read_seed("World seed")
    if not ok:
        print("Regeneration cancelled.")
        return

    population_seed, ok = read_seed("Population seed")
    if not ok:
        print("Regeneration cancelled.")
        return

    if input("Type REGENERATE to confirm: ").strip() != "REGENERATE":
        print("Regeneration cancelled.")
        return

    try:
        result = regenerate_civilization(
            world_seed=world_seed,
            population_seed=population_seed,
        )
    except Exception as error:
        print(f"Regeneration failed: {error}")
        return

    world_result = result["world"]
    population_result = result["population"]
    print(
        f"Regenerated {world_result['width']}x{world_result['height']} world "
        f"(seed {world_result['seed']}, "
        f"terrain seed {world_result['terrain_seed']}) and "
        f"{population_result['count']:,} citizens "
        f"(seed {population_result['seed']})."
    )
    print(
        f"Land coverage: "
        f"{world_result['summary'].get('land_ratio', 0.0):.1%}"
    )


def main():
    initialize_clock()
    initialize_engine()

    print("================================")
    print("       MICROCOUNTRY v0.1")
    print("================================")

    while True:
        print(MENU)
        choice = input("Choose an option: ").strip()

        if choice == "1":
            simulation_date = tick()
            print(
                "Simulation date:",
                simulation_date.strftime("%d %B %Y %H:%M:%S"),
            )
            print()

        elif choice == "2":
            existing = population_count()
            if existing:
                print(
                    f"A population of {existing:,} citizens already exists. "
                    "No action taken."
                )
                print()
                continue

            print(
                "This will create 1,000 permanent citizens in "
                "saves/microcountry.db."
            )
            if not confirm("Type 'yes' to confirm: "):
                print("Generation cancelled.")
                print()
                continue

            seed_text = input(
                "Random seed (leave blank for a random seed): "
            ).strip()
            seed = None
            if seed_text:
                try:
                    seed = int(seed_text)
                except ValueError:
                    print("Seed must be a whole number. Generation cancelled.")
                    print()
                    continue

            try:
                result = generate_population(seed=seed)
            except PopulationExistsError as error:
                print(error)
            else:
                print(
                    f"Generated {result['count']:,} citizens "
                    f"(seed {result['seed']})."
                )
            print()

        elif choice == "3":
            print_report()
            print()

        elif choice == "4":
            generate_world_option()
            print()

        elif choice == "5":
            view_world_option()
            print()

        elif choice == "6":
            regenerate_option()
            print()

        elif choice == "7":
            print("Goodbye.")
            break

        else:
            print("Invalid option. Choose 1-7.")
            print()


if __name__ == "__main__":
    main()
