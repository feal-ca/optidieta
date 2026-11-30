"""Cómo se conserva cada producto y cuántos días aguanta desde la compra (config/conservacion.toml)."""

import tomllib
from pathlib import Path

from optidieta.sources.mercadona import MercaProduct
from optidieta.textutil import norm

TIPOS = ("fresco", "refrigerado", "congelado", "conserva", "seco")
POR_DEFECTO = ("refrigerado", 5)
SUBCAT_LECHE = 72


def load_conservacion(path: Path) -> dict[int, tuple[str, int]]:
    with open(path, "rb") as f:
        raw = tomllib.load(f)["subcategorias"]
    return {int(k): (str(v[0]), int(v[1])) for k, v in raw.items()}


def conservacion(p: MercaProduct, tabla: dict[int, tuple[str, int]]) -> tuple[str, int]:
    nombre = norm(p.nombre)
    if "descongelad" in nombre:  # se vende descongelado: aguanta como el fresco
        return ("fresco", 2)
    if "congelad" in nombre:
        return ("congelado", 90)
    if p.subcategoria_id == SUBCAT_LECHE and "fresc" in nombre:
        return ("refrigerado", 5)
    return tabla.get(p.subcategoria_id, POR_DEFECTO)
