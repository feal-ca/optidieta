"""Preferencias del usuario (vetos, precios, objetivos editados) guardadas en un JSON local."""

import json
from dataclasses import dataclass, field, replace
from pathlib import Path

from optidieta.fsutil import write_atomic
from optidieta.optimizer import OBJECTIVES, Objective
from optidieta.targets import DIETS, Constraint, Diet, Profile

# Rangos de los widgets de la app: un valor guardado fuera de ellos haría fallar a Streamlit al crearlos
EDAD = (18, 99)
PESO_KG = (30.0, 200.0)
MAX_G = (100.0, 1500.0)
MARGEN = (0.0, 0.3)
MAX_FOODS = (0, 30)  # 0 = sin límite


def _clamp(v: float, bounds: tuple[float, float]) -> float:
    return min(max(v, bounds[0]), bounds[1])


@dataclass
class UserState:
    profile: Profile
    diet: Diet = "omnivora"
    excluded: set[str] = field(default_factory=set)
    price_overrides: dict[str, float] = field(default_factory=dict)
    constraint_edits: dict[str, dict] = field(default_factory=dict)
    max_g: float = 500.0
    margen: float = 0.0
    objective: Objective = "precio"
    max_foods: int = 0

    @staticmethod
    def default() -> "UserState":
        return UserState(Profile("h", 30, 70.0))


def load_state(path: Path) -> UserState:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        pr = d["profile"]
        return UserState(
            profile=Profile(pr["sexo"] if pr["sexo"] in ("h", "m") else "h", int(_clamp(int(pr["edad"]), EDAD)),
                            _clamp(float(pr["peso_kg"]), PESO_KG)),
            diet=d["diet"] if d.get("diet") in DIETS else "omnivora",
            excluded=set(map(str, d.get("excluded", []))),
            price_overrides={str(k): float(v) for k, v in d.get("price_overrides", {}).items()},
            constraint_edits=dict(d.get("constraint_edits", {})),
            max_g=_clamp(float(d.get("max_g", 500.0)), MAX_G),
            margen=_clamp(float(d.get("margen", 0.0)), MARGEN),
            objective=d["objective"] if d.get("objective") in OBJECTIVES else "precio",
            max_foods=int(_clamp(int(d.get("max_foods", 0)), MAX_FOODS)),
        )
    except (OSError, ValueError, KeyError, TypeError):
        return UserState.default()


def save_state(s: UserState, path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    d = {
        "profile": {"sexo": s.profile.sexo, "edad": s.profile.edad, "peso_kg": s.profile.peso_kg},
        "diet": s.diet, "excluded": sorted(s.excluded), "price_overrides": s.price_overrides,
        "constraint_edits": s.constraint_edits, "max_g": s.max_g, "margen": s.margen,
        "objective": s.objective, "max_foods": s.max_foods,
    }
    write_atomic(path, json.dumps(d, ensure_ascii=False, indent=1))


def apply_edits(base: list[Constraint], edits: dict[str, dict]) -> list[Constraint]:
    out = []
    for c in base:
        e = edits.get(c.key) or {}
        out.append(replace(c, **{k: v for k, v in e.items() if k in ("min", "max", "active")}))
    return out
