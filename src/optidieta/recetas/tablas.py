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


NIVELES_TEMPORADA = ("amplia", "estricta")


def load_temporada(path: Path, nivel: str = "estricta") -> dict[int, frozenset[int]]:
    """bedca_id → meses (1–12) de temporada en el nivel pedido. Lo que no está en la tabla es de todo el año.

    `amplia`: el producto se comercializa ese mes (nivel mayor o menor del calendario del MAPA).
    `estricta`: solo los meses de mayor nivel de comercialización (pico de producción nacional).
    """
    if nivel not in NIVELES_TEMPORADA:
        raise ValueError(f"nivel de temporada desconocido: {nivel!r} (válidos: {NIVELES_TEMPORADA})")
    with open(path, "rb") as f:
        raw = tomllib.load(f)["meses"]
    out: dict[int, frozenset[int]] = {}
    for k, v in raw.items():
        amplia, estricta = frozenset(int(m) for m in v["amplia"]), frozenset(int(m) for m in v["estricta"])
        if not amplia or not estricta or not amplia <= set(range(1, 13)) or not estricta <= amplia:
            raise ValueError(f"temporada de {k}: meses no válidos (amplia {sorted(amplia)}, "
                             f"estricta {sorted(estricta)})")
        out[int(k)] = amplia if nivel == "amplia" else estricta
    return out


def load_medidas(path: Path) -> pd.DataFrame:
    m = pd.read_csv(path, sep=";", dtype={"alimento": str, "medida": str}, keep_default_na=False)
    m["gramos"] = m["gramos"].astype(float)
    return m[["alimento", "medida", "gramos"]]


def load_alias(path: Path, alimentos: Mapping[int, Alimento]) -> dict[int, str]:
    """bedca_id → nombre con el que el modelo ve el alimento en las recetas.

    Para cuando el alimento BEDCA cubre productos en otro estado (la espinaca fresca usa el dato de la congelada,
    el limón entero el del zumo) y su nombre haría que el modelo lo descartara.
    """
    with open(path, "rb") as f:
        raw = tomllib.load(f)["nombres"]
    out = {int(k): str(v) for k, v in raw.items()}
    faltan = sorted(k for k in out if k not in alimentos)
    if faltan:
        raise ValueError(f"alias de alimentos que no están en alimentos.csv revisado: {faltan}")
    return out
