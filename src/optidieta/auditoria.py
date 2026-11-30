"""Muestra al azar del catálogo para revisar a mano contra la foto de la etiqueta, y su tasa de error."""

from pathlib import Path

import pandas as pd

from optidieta.nutrients import col

FOTOS = Path("data/raw/etiquetas")
VALORES = ["energia_kcal", "proteina_g", "grasa_g", "hidratos_g"]


def muestra(cat: pd.DataFrame, n: int, seed: int) -> pd.DataFrame:
    m = cat.sample(n=min(n, len(cat)), random_state=seed)
    out = pd.DataFrame({"id": m["id"], "nombre": m["nombre"],
                        "foto": [str(FOTOS / f"{i}.jpg") for i in m["id"]],
                        "fuente_etiqueta": m["fuente_etiqueta"]})
    for k in VALORES:
        out[k] = m[col(k)].round(1)
    out["sal_g"] = (m[col("sodio_mg")] * 2.5 / 1000).round(2)
    for c in ("envase_g", "envase_precio", "grupo", "alergenos"):
        out[c] = m[c]
    out["correcto"] = ""
    out["nota"] = ""
    return out.reset_index(drop=True)


def resumen(revisada: pd.DataFrame) -> dict[str, float]:
    c = revisada["correcto"].fillna("").astype(str).str.strip().str.lower()
    hechos = c.isin(["sí", "si", "no"])
    errores = int((c == "no").sum())
    n = int(hechos.sum())
    return {"revisados": n, "errores": errores, "tasa_error": errores / n if n else 0.0}


def puede_sobrescribir(csv: Path) -> bool:
    """False si la muestra ya tiene revisiones hechas a mano (no se deben perder)."""
    if not csv.exists():
        return True
    rev = pd.read_csv(csv, sep=";", dtype=str, keep_default_na=False)
    return "correcto" not in rev or not rev["correcto"].str.strip().any()
