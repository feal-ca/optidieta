"""Dietas y meses de temporada de una receta, derivados de sus ingredientes (no del modelo de lenguaje)."""

import dataclasses
import re
from collections.abc import Mapping

from optidieta.alimentos import Alimento
from optidieta.recetas.modelo import Receta, omitible
from optidieta.textutil import norm

DIETAS = ("vegetariana", "vegana", "sin_gluten", "sin_lactosa")
TODO_EL_ANO = frozenset(range(1, 13))
_ANIMAL = {"carne_blanca", "carne_roja", "carne_procesada", "pescado", "marisco"}
# cubito de caldo: el genérico no dice de qué es y en las recetas suele ser de pollo o carne
_NO_VEGETARIANO_IDS = {1868}
_NO_VEGANO_IDS = {2643}  # miel


# un ingrediente omitido (falta en el catálogo y pesa poco) no tiene alimento: se juzga por su nombre, a la baja
_NOMBRE_ANIMAL = re.compile(r"pollo|gallina|carne|ternera|cerdo|jamon|bacon|pescado|anchoa|marisco|gamba|"
                            r"gelatina|manteca|tocino|chorizo|atun|bonito|caldo(?! (vegetal|de verdura))")
_NOMBRE_NO_VEGANO = re.compile(r"huevo|leche|queso|nata|mantequilla|yogur|miel|suero")


def _cumple_omitido(nombre: str, dieta: str) -> bool:
    n = norm(nombre)
    if dieta == "vegetariana":
        return not _NOMBRE_ANIMAL.search(n)
    if dieta == "vegana":
        return not _NOMBRE_ANIMAL.search(n) and not _NOMBRE_NO_VEGANO.search(n)
    return True  # sin_gluten y sin_lactosa: los resuelve el producto concreto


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
    if any(not i.falta and i.alimento_id not in alimentos for i in r.ingredientes):
        return frozenset()
    if any(i.falta and not omitible(i) for i in r.ingredientes):
        return frozenset()
    fijos = [alimentos[i.alimento_id] for i in r.ingredientes if i.papel != "opcional" and not i.falta]
    omitidos = [i.falta for i in r.ingredientes if i.falta and i.papel != "opcional"]
    return frozenset(d for d in DIETAS
                     if all(_cumple(a, d) for a in fijos) and all(_cumple_omitido(o, d) for o in omitidos))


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
