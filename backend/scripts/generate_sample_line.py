"""Build the sample line (app/data/line_a.json) from the polo shirt bulletin.

The bulletin is real published data. The workers are SYNTHETIC: their names,
skills and efficiencies are made up with a fixed random seed, so running this
script always produces the same file.

Run from the backend folder:
    .venv\\Scripts\\python -m scripts.generate_sample_line
"""

from __future__ import annotations

import random

from app.data_loader import DATA_DIR, load_style
from app.domain import Line, LinePlan, MachineType, Operation, Role, Style, Worker
from app.line_math import evaluate_plan, validate_plan

SEED = 7

# Common Bangladeshi first names. Most garment workers are women, so most names are.
NAMES = [
    "Rahima", "Shirin", "Nasima", "Rokeya", "Shahana", "Taslima", "Moushumi", "Rina",
    "Jesmin", "Parvin", "Salma", "Nazma", "Fatema", "Ayesha", "Sumaiya", "Lipi",
    "Shapla", "Rupa", "Mitu", "Morjina", "Kulsum", "Sabina", "Asma", "Rehana",
    "Laila", "Shilpi", "Monira", "Popy", "Rumana", "Khadija", "Shathi",
    "Karim", "Jamal", "Rafiq", "Sohel", "Babul", "Alamgir", "Habib", "Mizan",
    "Rasel", "Shakil", "Sumon", "Jewel",
]

HELPER_MACHINES = {MachineType.MNL, MachineType.IRON}
SPECIALIST_MACHINES = {MachineType.BH, MachineType.BA}
CROSS_TRAIN_MACHINES = [MachineType.SNL, MachineType.OL, MachineType.FL]
SPARE_MACHINES = {MachineType.SNL: 1}


def clip(x: float, low: float, high: float) -> float:
    return max(low, min(high, x))


def make_skills(rng: random.Random, home: Operation, style: Style) -> tuple[Role, dict[int, float]]:
    """Invent a believable skill set for a worker whose usual job is `home`."""
    is_helper = home.machine in HELPER_MACHINES
    role = Role.HELPER if is_helper else Role.OPERATOR

    # Base efficiency: how fast this person is in general. Operators of special
    # machines (button hole, button attach) are usually experienced specialists.
    if is_helper:
        base = clip(rng.gauss(0.80, 0.08), 0.55, 0.98)
    elif home.machine in SPECIALIST_MACHINES:
        base = clip(rng.gauss(0.88, 0.04), 0.80, 0.97)
    else:
        base = clip(rng.gauss(0.72, 0.10), 0.45, 0.95)

    # Some operators can also run a second machine type, more slowly.
    second_machine = None
    if not is_helper and rng.random() < 0.30:
        second_machine = rng.choice([m for m in CROSS_TRAIN_MACHINES if m != home.machine])

    # Some helpers are learning simple lockstitch jobs.
    trainee = is_helper and rng.random() < 0.35

    skills = {home.id: round(clip(base + 0.05, 0.30, 1.05), 2)}  # fastest on their usual job
    for op in style.operations:
        if op.id == home.id:
            continue
        r = rng.random()
        if op.machine == home.machine and r < 0.6:
            eff = base * rng.uniform(0.75, 0.95)
        elif op.machine == second_machine and r < 0.4:
            eff = base * rng.uniform(0.60, 0.80)
        elif op.machine == MachineType.MNL and is_helper and r < 0.8:
            eff = base * rng.uniform(0.80, 1.00)
        elif op.machine == MachineType.MNL and r < 0.3:
            eff = rng.uniform(0.60, 0.85)
        elif op.machine == MachineType.IRON and is_helper and r < 0.3:
            eff = base * rng.uniform(0.70, 0.90)
        elif trainee and op.machine == MachineType.SNL and op.smv <= 0.30 and r < 0.5:
            eff = rng.uniform(0.45, 0.60)
        else:
            continue
        skills[op.id] = round(clip(eff, 0.30, 1.05), 2)

    return role, dict(sorted(skills.items()))


def add_backups(rng: random.Random, workers: list[Worker], style: Style, minimum: int = 2) -> None:
    """Make sure every operation has at least `minimum` trained workers.

    Real factories keep multi-skilled backup operators ("floaters") for exactly
    this reason: if the only person who can run the button-hole machine is
    absent, the whole line stops.
    """
    for op in style.operations:
        trained = [w for w in workers if op.id in w.skills]
        candidates = [w for w in workers if op.id not in w.skills and w.role == Role.OPERATOR]
        while len(trained) < minimum and candidates:
            backup = candidates.pop(rng.randrange(len(candidates)))
            backup.skills[op.id] = round(rng.uniform(0.50, 0.65), 2)
            backup.skills = dict(sorted(backup.skills.items()))
            trained.append(backup)


def build_line(style: Style) -> Line:
    rng = random.Random(SEED)

    # Seat workers exactly as the published bulletin does: one row per worker.
    homes = [op for op in style.operations for _ in range(op.source_workers)]
    if len(homes) != len(NAMES):
        raise ValueError(f"Bulletin needs {len(homes)} workers but there are {len(NAMES)} names")
    names = NAMES[:]
    rng.shuffle(names)

    workers: list[Worker] = []
    allocations: dict[str, dict[int, float]] = {}
    machines: dict[MachineType, int] = {}

    for i, home in enumerate(homes, start=1):
        worker_id = f"W{i:02d}"
        role, skills = make_skills(rng, home, style)
        workers.append(Worker(id=worker_id, name=names[i - 1], role=role, skills=skills))
        allocations[worker_id] = {home.id: 1.0}
        if home.machine != MachineType.MNL:
            machines[home.machine] = machines.get(home.machine, 0) + 1

    add_backups(rng, workers, style)

    for machine, extra in SPARE_MACHINES.items():
        machines[machine] = machines.get(machine, 0) + extra

    return Line(
        id="line-a",
        name="Line A (sample data)",
        style_id=style.id,
        machines=machines,
        workers=workers,
        standard_plan=LinePlan(allocations=allocations),
    )


def main() -> None:
    style = load_style()
    line = build_line(style)

    problems = validate_plan(style, line, line.standard_plan)
    if problems:
        raise SystemExit("Generated plan is invalid:\n" + "\n".join(problems))

    path = DATA_DIR / "line_a.json"
    path.write_text(line.model_dump_json(indent=2) + "\n", encoding="utf-8")

    metrics = evaluate_plan(style, line, line.standard_plan)
    bottleneck = style.operation(metrics.bottleneck_operation_id)
    print(f"Wrote {path}")
    print(f"Workers: {len(line.workers)}  Machines: { {m.value: n for m, n in line.machines.items()} }")
    print(f"Standard plan output: {metrics.output_per_hour:.1f} pieces/hour")
    print(f"Bottleneck: #{bottleneck.id} {bottleneck.name}")
    print(f"Line efficiency: {metrics.line_efficiency:.1%}")


if __name__ == "__main__":
    main()
