"""Contrato de data/catalog.parquet: qué columnas tiene y de qué tipo. `optidieta build` lo comprueba al final."""

import pandas as pd

from optidieta.nutrients import NUTRIENTS, col, known_col, source_col

COLUMNS: dict[str, str] = {
    "id": "str", "tienda": "str", "nombre": "str", "categoria": "str", "subcategoria": "str", "url": "str",
    "precio_100g": "float", "precio_fecha": "str", "envase_g": "float", "envase_precio": "float",
    "envase_aprox": "bool", "vegetariano": "bool", "vegano": "bool", "alimento_id": "int", "bedca_nombre": "str",
    "grupo": "str", "contaminantes": "str", "conservacion": "str", "vida_util_dias": "int", "ingredientes": "str",
    "alergenos": "str", "trazas": "str", "alergenos_desconocidos": "bool", "sin_gluten": "bool",
    "sin_lactosa": "bool", "fuente_etiqueta": "str", "estimados": "str",
    **{c: t for n in NUTRIENTS for c, t in ((col(n.key), "float"), (known_col(n.key), "bool"),
                                            (source_col(n.key), "str"))},
}

_CHECK = {
    "str": lambda s: pd.api.types.is_string_dtype(s) or (pd.api.types.is_object_dtype(s)
    and s.map(lambda v: isinstance(v, str)).all()),
    "float": pd.api.types.is_float_dtype,
    "int": pd.api.types.is_integer_dtype,
    "bool": pd.api.types.is_bool_dtype,
}


def validate_catalog(df: pd.DataFrame) -> list[str]:
    """Problemas del catálogo respecto al contrato; lista vacía si lo cumple."""
    probs = []
    for c, t in COLUMNS.items():
        if c not in df:
            probs.append(f"falta la columna {c}")
        elif len(df) and not _CHECK[t](df[c]):
            probs.append(f"la columna {c} no es de tipo {t} ({df[c].dtype})")
    return probs
