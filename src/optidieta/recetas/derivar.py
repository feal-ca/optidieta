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


# un ingrediente omitido (no está en el catálogo) no tiene alimento: se juzga por su nombre, a la baja
_NOMBRE_ANIMAL = re.compile(
    r"pollo|gallina|carne|ternera|vacuno|buey|cerdo|jamon|pernil|bacon|panceta|tocino|cansalada|lomo|chorizo|"
    r"morcilla|salchich|fuet|sobrasada|butifarra|pato|conejo|cordero|pavo|codorniz|higado|pescado|anchoa|atun|"
    r"bonito|salmon|bacalao|sardina|merluza|calamar|pulpo|sepia|mejillon|almeja|gamba|langostino|marisco|cangrejo|"
    r"surimi|fumet|worcestershire|salsa inglesa|gelatina|manteca(?! de cacao)|cochinilla|"
    r"caldo(?! (vegetal|de verdura))")
_LECHE_VEGETAL = r"(?! (de|vegetal de) (coco|soja|almendra|avena|arroz|avellana))"
_NOMBRE_LACTEO = re.compile(r"leche" + _LECHE_VEGETAL + r"|queso|nata\b|mantequilla|crema de leche|yogur|requeson|"
                            r"ghee|suero|chocolate (blanco|con leche)")
_NOMBRE_NO_VEGANO = re.compile(r"huevo|clara|yema|miel|mayonesa|alioli")
_NOMBRE_GLUTEN = re.compile(r"trigo|harina(?! de (maiz|arroz|garbanzo|almendra|avena sin gluten))|\bpan\b|"
                            r"pan rallado|cerveza|salsa de soja|semola|cuscus|cebada|centeno|espelta|galleta|"
                            r"bizcocho|\bmasa\b|picatoste|seitan|hojaldre")


def _cumple_omitido(nombre: str, dieta: str) -> bool:
    n = norm(nombre)
    if dieta == "vegetariana":
        return not _NOMBRE_ANIMAL.search(n)
    if dieta == "vegana":
        return not (_NOMBRE_ANIMAL.search(n) or _NOMBRE_NO_VEGANO.search(n) or _NOMBRE_LACTEO.search(n))
    if dieta == "sin_gluten":
        return not _NOMBRE_GLUTEN.search(n)
    if dieta == "sin_lactosa":
        return not _NOMBRE_LACTEO.search(n)
    raise ValueError(f"dieta desconocida: {dieta}")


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


def opcionales_a_quitar(r: Receta, alimentos: Mapping[int, Alimento]) -> dict[str, list[str]]:
    """Por cada dieta que cumple la receta, los opcionales que hay que quitar para cumplirla (texto del alimento)."""
    out: dict[str, list[str]] = {}
    for d in dietas(r, alimentos):
        quitar = []
        for i in r.ingredientes:
            if i.papel != "opcional":
                continue
            if i.falta:
                if not _cumple_omitido(i.falta, d):
                    quitar.append(i.falta)
            elif i.alimento_id in alimentos and not _cumple(alimentos[i.alimento_id], d):
                quitar.append(alimentos[i.alimento_id].bedca_nombre)
        if quitar:
            out[d] = quitar
    return out


def temporada(r: Receta, tabla: Mapping[int, frozenset[int]]) -> frozenset[int]:
    """Meses en que todos sus ingredientes no opcionales con temporada están en ella; todo el año si no tiene."""
    meses = TODO_EL_ANO
    for i in r.ingredientes:
        if i.papel != "opcional" and i.alimento_id in tabla:
            meses = meses & tabla[i.alimento_id]
    return meses
