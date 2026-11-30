"""Dietas y meses de temporada de una receta, derivados de sus ingredientes (no del modelo de lenguaje)."""

import dataclasses
from collections.abc import Mapping

from optidieta.alimentos import Alimento
from optidieta.recetas.modelo import Receta

DIETAS = ("vegetariana", "vegana", "sin_gluten", "sin_lactosa")
TODO_EL_ANO = frozenset(range(1, 13))
_ANIMAL = {"carne_blanca", "carne_roja", "carne_procesada", "pescado", "marisco"}
# cubito de caldo: el genérico no dice de qué es y en las recetas suele ser de pollo o carne
_NO_VEGETARIANO_IDS = {1868}
_NO_VEGANO_IDS = {2643}  # miel


def _cumple(a: Alimento, dieta: str) -> bool:
    if dieta == "sin_gluten":
        return "gluten" not in a.alergenos
    if dieta == "sin_lactosa":
        return "leche" not in a.alergenos
    vegetariano = a.grupo not in _ANIMAL and a.bedca_id not in _NO_VEGETARIANO_IDS
    if dieta == "vegetariana":
        return vegetariano
    if dieta == "vegana":
        return vegetariano and a.grupo != "huevo" and not ({"leche", "huevo"} & a.alergenos) \
            and a.bedca_id not in _NO_VEGANO_IDS
    raise ValueError(f"dieta desconocida: {dieta}")


def dietas(r: Receta, alimentos: Mapping[int, Alimento]) -> frozenset[str]:
    """Dietas que cumple la receta. Un ingrediente opcional no la impide: `quitar_para` lo quita.

    `sin_gluten` y `sin_lactosa` miran el alimento genérico; el producto concreto lo resuelve el modelo semanal.
    Con un ingrediente sin alimento no se puede afirmar ninguna dieta.
    """
    if any(i.falta or i.alimento_id not in alimentos for i in r.ingredientes):
        return frozenset()
    fijos = [alimentos[i.alimento_id] for i in r.ingredientes if i.papel != "opcional"]
    return frozenset(d for d in DIETAS if all(_cumple(a, d) for a in fijos))


def quitar_para(r: Receta, dieta: str, alimentos: Mapping[int, Alimento]) -> Receta:
    """La receta sin los opcionales que no cumplen la dieta."""
    def queda(i) -> bool:
        return i.papel != "opcional" or (i.alimento_id in alimentos and _cumple(alimentos[i.alimento_id], dieta))
    quedan = tuple(i for i in r.ingredientes if queda(i))
    return dataclasses.replace(r, ingredientes=quedan)


def temporada(r: Receta, tabla: Mapping[int, frozenset[int]]) -> frozenset[int]:
    """Meses en que todos sus ingredientes no opcionales con temporada están en ella; todo el año si no tiene."""
    meses = TODO_EL_ANO
    for i in r.ingredientes:
        if i.papel != "opcional" and i.alimento_id in tabla:
            meses = meses & tabla[i.alimento_id]
    return meses
