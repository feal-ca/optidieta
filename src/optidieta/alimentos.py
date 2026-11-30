"""Alimentos genéricos (BEDCA): grupo de alimentos AESAN, alérgenos propios, contaminantes y equivalente USDA.

Se leen de data/alimentos.csv, que propone scripts/proponer_alimentos.py y se revisa a mano.
"""

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from optidieta.allergens import ALERGENOS
from optidieta.textutil import norm

GRUPOS: tuple[str, ...] = (
    "verdura", "fruta", "cereal_integral", "cereal_refinado", "tuberculo", "legumbre", "fruto_seco", "lacteo",
    "huevo", "pescado", "marisco", "carne_blanca", "carne_roja", "carne_procesada", "aceite_oliva", "otra_grasa",
    "dulce", "condimento", "otro",
)
CONTAMINANTES: tuple[str, ...] = ("arsenico_arroz", "mercurio")
COLUMNAS = ["bedca_id", "bedca_nombre", "grupo", "alergenos", "contaminantes", "usda_fdc_id", "usda_desc", "revisado"]
SIN_GRUPO = "sin_grupo"


@dataclass(frozen=True)
class Alimento:
    bedca_id: int
    bedca_nombre: str
    grupo: str
    alergenos: frozenset[str]
    contaminantes: frozenset[str]
    usda_fdc_id: int | None


def _lista(v) -> frozenset[str]:
    s = "" if v is None or pd.isna(v) else str(v)
    return frozenset(x.strip() for x in s.split(",") if x.strip())


def load_alimentos(path: Path) -> dict[int, Alimento]:
    df = pd.read_csv(path, sep=";", dtype=str, keep_default_na=False)
    out: dict[int, Alimento] = {}
    for _, r in df.iterrows():
        if r["revisado"].strip().lower() not in ("sí", "si"):
            continue
        bid = int(r["bedca_id"])
        a = Alimento(bid, r["bedca_nombre"], r["grupo"].strip(), _lista(r["alergenos"]), _lista(r["contaminantes"]),
                     int(r["usda_fdc_id"]) if r["usda_fdc_id"].strip() else None)
        malos = ([a.grupo] if a.grupo not in GRUPOS else []) + sorted(a.alergenos - set(ALERGENOS)) \
            + sorted(a.contaminantes - set(CONTAMINANTES))
        if malos:
            raise ValueError(f"alimento {bid}: valores no válidos {malos}")
        out[bid] = a
    return out


def grupo_producto(alimento: Alimento | None, nombre_producto: str) -> str:
    if alimento is None:
        return SIN_GRUPO
    if alimento.grupo == "cereal_refinado" and "integral" in norm(nombre_producto):
        return "cereal_integral"
    return alimento.grupo
