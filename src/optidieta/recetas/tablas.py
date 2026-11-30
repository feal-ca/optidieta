"""Tablas de apoyo revisables del recetario: grupos de equivalentes, temporada y medidas caseras."""

import tomllib
from collections.abc import Mapping
from pathlib import Path

import pandas as pd

from optidieta.alimentos import Alimento

# integral y refinado son el mismo alimento a efectos de sustituir uno por otro en una receta
_FAMILIA = {"cereal_integral": "cereal", "cereal_refinado": "cereal"}


def validar_equivalentes(eq: Mapping[str, frozenset[int]], alimentos: Mapping[int, Alimento]) -> list[str]:
    out: list[str] = []
    for grupo, ids in eq.items():
        faltan = sorted(i for i in ids if i not in alimentos)
        if faltan:
            out.append(f"{grupo}: ids que no están en alimentos.csv revisado: {faltan}")
        familias = {_FAMILIA.get(alimentos[i].grupo, alimentos[i].grupo) for i in ids if i in alimentos}
        if len(familias) > 1:
            out.append(f"{grupo}: mezcla grupos AESAN distintos {sorted(familias)}")
        if len(ids) < 2:
            out.append(f"{grupo}: necesita al menos dos alimentos")
    return out


def load_equivalentes(path: Path, alimentos: Mapping[int, Alimento]) -> dict[str, frozenset[int]]:
    with open(path, "rb") as f:
        raw = tomllib.load(f)["grupos"]
    eq = {str(k): frozenset(int(x) for x in v) for k, v in raw.items()}
    malos = validar_equivalentes(eq, alimentos)
    if malos:
        raise ValueError("equivalentes no válidos:\n  " + "\n  ".join(malos))
    return eq


def load_temporada(path: Path) -> dict[int, frozenset[int]]:
    """bedca_id → meses (1–12) de temporada. Lo que no está en la tabla se considera de todo el año."""
    with open(path, "rb") as f:
        raw = tomllib.load(f)["meses"]
    out = {int(k): frozenset(int(m) for m in v) for k, v in raw.items()}
    for k, v in out.items():
        if not v or not v <= set(range(1, 13)):
            raise ValueError(f"temporada de {k}: meses no válidos {sorted(v)}")
    return out


def load_medidas(path: Path) -> pd.DataFrame:
    m = pd.read_csv(path, sep=";", dtype={"alimento": str, "medida": str}, keep_default_na=False)
    m["gramos"] = m["gramos"].astype(float)
    return m[["alimento", "medida", "gramos"]]
