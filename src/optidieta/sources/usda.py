"""USDA FoodData Central SR Legacy (dominio público, CC0): nutrientes que BEDCA no trae para el catálogo."""

import io
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from optidieta.nutrients import NUTRIENTS, col

URL = "https://fdc.nal.usda.gov/fdc-datasets/FoodData_Central_sr_legacy_food_csv_2018-04.zip"
USDA_NUTRIENTS = [n for n in NUTRIENTS if n.usda_nbrs]


def csv_dir(cache_dir: Path) -> Path | None:
    """Carpeta con food.csv dentro de la caché, o None si no se ha descargado."""
    found = sorted(Path(cache_dir).glob("**/food.csv"))
    return found[0].parent if found else None


def fetch_sr_legacy(cache_dir: Path, session=None) -> Path:
    cache = Path(cache_dir)
    if (d := csv_dir(cache)) is not None:
        return d
    session = session or requests.Session()
    r = session.get(URL, timeout=300)
    r.raise_for_status()
    cache.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        z.extractall(cache / "sr")
    d = csv_dir(cache)
    if d is None:
        raise RuntimeError("el zip de SR Legacy no trae food.csv")
    return d


def load_values(csv_dir: Path) -> pd.DataFrame:
    """Índice fdc_id; columnas `descripcion` y `n_<clave>` por 100 g (NaN si USDA no da el valor)."""
    d = Path(csv_dir)
    food = pd.read_csv(d / "food.csv", usecols=["fdc_id", "description"])
    nut = pd.read_csv(d / "nutrient.csv", usecols=["id", "nutrient_nbr"])
    wanted = {int(x) for n in USDA_NUTRIENTS for x in n.usda_nbrs}
    nut = nut[pd.to_numeric(nut.nutrient_nbr, errors="coerce").isin(wanted)]
    nbr_by_id = dict(zip(nut.id.astype(int), nut.nutrient_nbr.astype(float).astype(int), strict=True))
    fn = pd.read_csv(d / "food_nutrient.csv", usecols=["fdc_id", "nutrient_id", "amount"])
    fn = fn[fn.nutrient_id.isin(nbr_by_id)]
    fn = fn.assign(nbr=fn.nutrient_id.map(nbr_by_id))
    wide = fn.pivot_table(index="fdc_id", columns="nbr", values="amount", aggfunc="first")
    out = food.set_index("fdc_id").rename(columns={"description": "descripcion"})
    for n in USDA_NUTRIENTS:
        v = pd.Series(np.nan, index=out.index)
        for nbr in reversed(n.usda_nbrs):  # el primero de la lista gana: se escribe el último
            if nbr in wide:
                s = wide[nbr].reindex(out.index)
                v = s.where(s.notna(), v)
        out[col(n.key)] = v
    return out
