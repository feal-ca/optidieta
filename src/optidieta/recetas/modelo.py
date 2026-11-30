"""Receta normalizada (gramos por ración de alimentos genéricos) y su validación automática."""

from collections.abc import Mapping
from dataclasses import dataclass

from optidieta.alimentos import Alimento

PAPELES = ("nucleo", "ajustable", "opcional", "sustituible")
FRANJAS = ("desayuno", "comida", "merienda", "cena")
GRASAS = ("aceite_oliva", "otra_grasa")
# energía por ración (kcal) y gramos por ración admitidos según el tipo de franja
KCAL_PRINCIPAL = (80.0, 1000.0)  # 80: un primer plato de ensalada, que en el menú va con un segundo
KCAL_LIGERA = (50.0, 600.0)
GRAMOS_PRINCIPAL = (100.0, 900.0)
MAX_MIN = 600
G_MENOR = 3.0  # un ingrediente que falta y pesa esto o menos por ración (vainilla, levadura) no bloquea la receta
TIPOS_PLATO = ("primero", "segundo", "unico", "guarnicion", "postre", "desayuno")
# energía (kcal) y gramos por ración admitidos según el tipo de plato; sin tipo, según la franja
KCAL_TIPO = {"primero": (80.0, 600.0), "segundo": (120.0, 800.0), "unico": (300.0, 1000.0),
             "guarnicion": (30.0, 400.0), "postre": (40.0, 400.0), "desayuno": (50.0, 600.0)}
GRAMOS_TIPO = {"primero": (100.0, 700.0), "segundo": (80.0, 600.0), "unico": (150.0, 900.0)}


@dataclass(frozen=True)
class Ingrediente:
    texto: str
    alimento_id: int
    g_racion: float
    papel: str
    g_min: float
    g_max: float
    grupo_equiv: str = ""
    g_estimado: bool = False
    falta: str = ""  # alimento genérico que no está en alimentos.csv (alimento_id = 0)


@dataclass(frozen=True)
class Receta:
    id: str
    nombre: str
    fuente: str
    url: str
    adaptada_de: str
    raciones: int
    raciones_estimadas: bool
    ingredientes: tuple[Ingrediente, ...]
    pasos: tuple[str, ...]
    activo_min: int
    total_min: int
    tiempo_estimado: bool
    nevera_dias: int
    congelable: bool
    franjas: frozenset[str]
    tipo_plato: str = ""  # uno de TIPOS_PLATO; vacío hasta clasificarla


def rango_por_defecto(papel: str, grupo: str, g: float) -> tuple[float, float]:
    """Rango de gramos por ración cuando el modelo no da otro. `grupo` es el grupo AESAN del alimento."""
    if papel in ("nucleo", "sustituible"):
        return (g * 0.9, g * 1.1)
    if papel == "ajustable":
        return (min(5, g), max(15, g)) if grupo in GRASAS else (g * 0.75, g * 1.25)
    if papel == "opcional":
        return (0, g)
    raise ValueError(f"papel desconocido: {papel}")


def omitible(i: Ingrediente) -> bool:
    return i.papel == "opcional" or i.g_racion <= G_MENOR


def es_principal(franjas: frozenset[str]) -> bool:
    return bool(franjas & {"comida", "cena"})


def problemas(r: Receta, alimentos: Mapping[int, Alimento], kcal_100g: Mapping[int, float],
              equivalentes: Mapping[str, frozenset[int]] | None = None) -> list[str]:
    """Lista vacía si la receta es válida. Con `equivalentes`, comprueba también los grupos de los sustituibles."""
    out: list[str] = []
    for f in sorted(r.franjas - set(FRANJAS)):
        out.append(f"franja no válida: {f}")
    if not r.franjas:
        out.append("sin franjas")
    if not 1 <= r.raciones <= 20:
        out.append(f"raciones fuera de rango: {r.raciones}")
    if not 0 < r.activo_min <= r.total_min <= MAX_MIN:
        out.append(f"tiempo no válido: activo {r.activo_min} min, total {r.total_min} min")
    if not r.ingredientes:
        out.append("sin ingredientes")
    kcal = gramos = 0.0
    for i in r.ingredientes:
        nombre = f"«{i.texto}»"
        if i.falta and not omitible(i):  # un opcional o un ingrediente menor que falta se omite al compilar
            out.append(f"{nombre}: falta el alimento «{i.falta}» en alimentos.csv")
        elif not i.falta and i.alimento_id not in alimentos:
            out.append(f"{nombre}: alimento {i.alimento_id} no existe en alimentos.csv revisado")
        if i.papel not in PAPELES:
            out.append(f"{nombre}: papel no válido {i.papel!r}")
        if not i.g_min <= i.g_racion <= i.g_max:
            out.append(f"{nombre}: {i.g_racion:g} g fuera de su rango [{i.g_min:g}, {i.g_max:g}]")
        if i.papel == "nucleo" and i.g_racion <= 0:
            out.append(f"{nombre}: ingrediente de núcleo con 0 g")
        if i.grupo_equiv and i.papel != "sustituible":
            out.append(f"{nombre}: grupo_equiv {i.grupo_equiv!r} en un ingrediente que no es sustituible")
        if i.papel == "sustituible" and equivalentes is not None:
            if i.grupo_equiv not in equivalentes:
                out.append(f"{nombre}: grupo de equivalentes {i.grupo_equiv!r} no existe")
            elif i.alimento_id not in equivalentes[i.grupo_equiv]:
                out.append(f"{nombre}: el alimento {i.alimento_id} no está en el grupo {i.grupo_equiv}")
        kcal += i.g_racion * kcal_100g.get(i.alimento_id, 0.0) / 100
        gramos += i.g_racion
    if r.tipo_plato and r.tipo_plato not in TIPOS_PLATO:
        out.append(f"tipo de plato no válido: {r.tipo_plato!r}")
    if r.ingredientes and r.franjas:
        if r.tipo_plato in KCAL_TIPO:
            lo, hi = KCAL_TIPO[r.tipo_plato]
            g_rango = GRAMOS_TIPO.get(r.tipo_plato)
        else:
            lo, hi = KCAL_PRINCIPAL if es_principal(r.franjas) else KCAL_LIGERA
            g_rango = GRAMOS_PRINCIPAL if es_principal(r.franjas) else None
        if not lo <= kcal <= hi:
            out.append(f"energía por ración {kcal:.0f} kcal fuera de [{lo:g}, {hi:g}]")
        if g_rango and not g_rango[0] <= gramos <= g_rango[1]:
            out.append(f"{gramos:.0f} gramos por ración fuera de [{g_rango[0]:g}, {g_rango[1]:g}]")
    return out
