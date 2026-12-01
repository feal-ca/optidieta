"""Normaliza una receta en bruto con `claude -p` (suscripción, Haiku) y un esquema JSON.

Sale en castellano, con gramos por ración de alimentos genéricos de data/alimentos.csv, el papel de cada
ingrediente, tiempos, conservación y franjas. Lo fijo (lista de alimentos, medidas caseras, grupos de
equivalentes y reglas) va en el prompt de sistema; la receta, en el prompt. Caché por receta.
"""

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path

import pandas as pd

from optidieta.alimentos import Alimento
from optidieta.fsutil import write_atomic
from optidieta.recetas.fuentes import RecetaBruta, claude_texto_cmd, run_claude
from optidieta.recetas.modelo import FRANJAS, PAPELES, Ingrediente, Receta, rango_por_defecto


def schema(alimentos: Mapping[int, Alimento], equivalentes: Mapping[str, frozenset[int]]) -> dict:
    ingrediente = {"type": "object", "properties": {
        "texto": {"type": "string", "description": "el ingrediente como lo escribe la receta, en castellano"},
        "alimento_id": {"type": ["integer", "null"], "enum": [*sorted(alimentos), None],
                        "description": "id del alimento genérico de la lista; null si ninguno es razonable"},
        "falta": {"type": "string", "description": "si alimento_id es null: nombre genérico del alimento que "
                                                   "falta (p. ej. 'chorizo'); si no, ''"},
        "g_racion": {"type": "number", "description": "gramos comestibles por ración, en crudo"},
        "papel": {"type": "string", "enum": list(PAPELES)},
        "grupo_equiv": {"type": "string", "enum": [*sorted(equivalentes), ""]},
        "g_min": {"type": ["number", "null"]}, "g_max": {"type": ["number", "null"]},
        "g_estimado": {"type": "boolean", "description": "true si la cantidad no la da la receta"}},
        "required": ["texto", "alimento_id", "falta", "g_racion", "papel", "grupo_equiv", "g_min", "g_max",
                     "g_estimado"]}
    return {"type": "object", "properties": {
        "es_receta": {"type": "boolean"},
        "nombre": {"type": "string"},
        "raciones": {"type": "integer"},
        "raciones_estimadas": {"type": "boolean"},
        "ingredientes": {"type": "array", "items": ingrediente},
        "pasos": {"type": "array", "items": {"type": "string"}},
        "activo_min": {"type": "integer"}, "total_min": {"type": "integer"},
        "tiempo_estimado": {"type": "boolean"},
        "nevera_dias": {"type": "integer"}, "congelable": {"type": "boolean"},
        "franjas": {"type": "array", "items": {"type": "string", "enum": list(FRANJAS)}}},
        "required": ["es_receta", "nombre", "raciones", "raciones_estimadas", "ingredientes", "pasos", "activo_min",
                     "total_min", "tiempo_estimado", "nevera_dias", "congelable", "franjas"]}


REGLAS = """Normalizas recetas para un planificador de menús semanales. Devuelve el JSON del esquema.

- es_receta=false si el texto no es una receta que se cocine o monte en casa (una salsa sola, una bebida
  alcohólica, un índice, una receta sin ingredientes). Entonces no hace falta nada más.
- Todo en castellano: nombre, texto de cada ingrediente y pasos (traduce del catalán si hace falta).
- raciones: las de la receta; si no lo dice, estímalas y pon raciones_estimadas=true. Si con las raciones que
  dice la receta las cantidades por persona son desmesuradas para un adulto (más de unos 120 g de pasta, arroz o
  legumbre en crudo, más de 250 g de carne o pescado, más de 60 g de queso curado, más de 30 g de aceite), las
  raciones de la fuente están mal: usa las que salen de cantidades normales y pon raciones_estimadas=true.
- Cada ingrediente comestible, con alimento_id de la LISTA DE ALIMENTOS. Elige el alimento en el mismo estado
  que pide la receta (seco/en conserva/congelado/fresco, crudo). Si ninguno es razonable (chorizo, jamón, nata,
  tofu, vino…), alimento_id=null y en falta el nombre genérico del alimento. No lo sustituyas por otro parecido.
  Una variedad del mismo alimento sí es el mismo: vinagre de Jerez o de Módena → vinagre de vino o balsámico,
  aceite de oliva virgen → aceite de oliva virgen extra, tomate de pera o cherry → tomate, cebolla morada o
  cebolleta → cebolla. Cambiar de estado (fresco ↔ congelado ↔ conserva ↔ seco) no es una variedad.
  El agua no es un ingrediente.
- g_racion: gramos por ración = cantidad total / raciones, en crudo y en porción comestible:
  sin piel, cáscara, concha, hueso ni espinas. Las MEDIDAS CASERAS (unidades, cucharadas, puñados…) están en
  peso bruto: multiplica por la porción comestible que indica la LISTA DE ALIMENTOS ([comestible 0.60] = el 60 %
  se come). Si la receta ya da el peso limpio ("200 g de pechuga sin hueso", "pulpa de melón"), no lo
  multipliques. Si la receta no da la cantidad, estímala y pon g_estimado=true.
- papel: nucleo (define el plato, cantidad fija), ajustable (puede variar: aceite, verduras de acompañamiento),
  opcional (se puede quitar: sal, pimienta, especias, hierbas, guarnición, lo que diga "opcional" o "al gusto"),
  sustituible (el alimento pertenece a un GRUPO DE EQUIVALENTES y la receta admite cualquiera: "pescado blanco",
  "merluza o bacalao"; pon su grupo en grupo_equiv; en los demás papeles, grupo_equiv=""). Nunca un núcleo
  con 0 g: lo que va "al gusto" es opcional o ajustable con una cantidad pequeña (sal 1 g, aceite 5-10 g).
- g_min y g_max: solo si la receta da un rango ("40-50 g"); si no, null.
- activo_min (tiempo de trabajo) y total_min (incluye cocción y reposo): si la receta no los da, estímalos y pon
  tiempo_estimado=true.
- nevera_dias: días que aguanta en la nevera una vez hecha (ensalada aliñada 1, guiso 3-4); congelable si se
  puede congelar hecha.
- franjas: en qué comidas encaja (desayuno, comida, merienda, cena); una ensalada o un guiso, comida y cena;
  una tostada o un yogur con fruta, desayuno y merienda."""


PORCION_DUDOSA = 0.2  # BEDCA trae porciones absurdas (ajo 0,01, cebolla 0,009): por debajo de esto no se anotan


def _porcion(bid: int, porcion: Mapping[int, float]) -> str:
    p = porcion.get(bid)
    return f" [comestible {p:.2f}]" if p is not None and PORCION_DUDOSA <= p < 0.95 else ""


def sistema(alimentos: Mapping[int, Alimento], medidas: pd.DataFrame,
            equivalentes: Mapping[str, frozenset[int]], alias: Mapping[int, str] | None = None,
            porcion: Mapping[int, float] | None = None) -> str:
    alias, porcion = alias or {}, porcion or {}
    lista = "\n".join(f"{a.bedca_id}: {alias.get(a.bedca_id, a.bedca_nombre)} ({a.grupo})"
                      f"{_porcion(a.bedca_id, porcion)}"
                      for a in sorted(alimentos.values(), key=lambda a: a.bedca_nombre))
    med = "\n".join(f"{r.alimento} | {r.medida} | {r.gramos:g}" for r in medidas.itertuples())
    eq = "\n".join(f"{g}: {', '.join(str(i) for i in sorted(ids))}" for g, ids in sorted(equivalentes.items()))
    return (f"{REGLAS}\n\nLISTA DE ALIMENTOS (id: nombre (grupo))\n{lista}\n\n"
            f"MEDIDAS CASERAS (alimento | medida | gramos)\n{med}\n\nGRUPOS DE EQUIVALENTES (grupo: ids)\n{eq}")


def prompt(b: RecetaBruta) -> str:
    partes = [f"Receta: {b.nombre}",
              f"Para {b.raciones} raciones." if b.raciones else "La fuente no dice las raciones.",
              f"Duración según la fuente: {b.duracion_min} min." if b.duracion_min else "",
              f"La fuente la clasifica como: {b.franja_fuente}." if b.franja_fuente else "",
              "Ingredientes:", *(f"- {i}" for i in b.ingredientes),
              "Elaboración:", *(f"{k}. {p}" for k, p in enumerate(b.pasos, 1))]
    return "\n".join(p for p in partes if p)


def _receta(b: RecetaBruta, d: dict, alimentos: Mapping[int, Alimento]) -> Receta:
    ings = []
    for x in d["ingredientes"]:
        aid = x.get("alimento_id")
        falta = "" if aid is not None else (x.get("falta") or x["texto"])
        aid = int(aid) if aid is not None else 0
        g = float(x["g_racion"])
        grupo = alimentos[aid].grupo if aid in alimentos else "otro"
        lo, hi = rango_por_defecto(x["papel"], grupo, g) if x["papel"] in PAPELES else (g, g)
        if x.get("g_min") is not None and x.get("g_max") is not None:
            lo, hi = float(x["g_min"]), float(x["g_max"])
        # el modelo a veces pone grupo en un ingrediente que no marca como sustituible: el papel manda
        grupo_equiv = (x.get("grupo_equiv") or "") if x["papel"] == "sustituible" else ""
        ings.append(Ingrediente(x["texto"], aid, g, x["papel"], lo, hi, grupo_equiv,
                                bool(x.get("g_estimado")), falta))
    return Receta(id=b.id, nombre=d["nombre"], fuente=b.fuente, url=b.url, adaptada_de=b.adaptada_de,
                  raciones=int(d["raciones"]), raciones_estimadas=bool(d["raciones_estimadas"]),
                  ingredientes=tuple(ings), pasos=tuple(d["pasos"]), activo_min=int(d["activo_min"]),
                  total_min=int(d["total_min"]), tiempo_estimado=bool(d["tiempo_estimado"]),
                  nevera_dias=int(d["nevera_dias"]), congelable=bool(d["congelable"]),
                  franjas=frozenset(d["franjas"]))


def cache_path(cache_dir: Path, rid: str) -> Path:
    return Path(cache_dir) / f"{rid.replace(':', '_').replace('/', '_')}.json"


def normalizar(b: RecetaBruta, alimentos: Mapping[int, Alimento], medidas: pd.DataFrame,
               equivalentes: Mapping[str, frozenset[int]], cache_dir: Path, run=run_claude,
               model: str = "haiku", alias: Mapping[int, str] | None = None,
               porcion: Mapping[int, float] | None = None) -> Receta | None:
    """Receta normalizada, o None si el modelo dice que no es una receta cocinable.

    La caché guarda un hash del prompt de sistema: si cambian las reglas, los alimentos, los alias o las medidas,
    la receta se vuelve a normalizar."""
    f = cache_path(cache_dir, b.id)
    sis = sistema(alimentos, medidas, equivalentes, alias, porcion)
    h = hashlib.sha1(sis.encode()).hexdigest()[:12]
    d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    if d is None or d.get("sistema") != h:
        res = run(claude_texto_cmd(prompt(b), schema(alimentos, equivalentes), model, system=sis))
        if res.get("is_error") or "structured_output" not in res:
            raise RuntimeError(f"respuesta sin datos para {b.id}: {str(res.get('result'))[:200]}")
        d = {"id": b.id, "modelo": model, "sistema": h, "coste_usd": res.get("total_cost_usd"),
             **res["structured_output"]}
        f.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(f, json.dumps(d, ensure_ascii=False))
    if not d.get("es_receta"):
        return None
    return _receta(b, d, alimentos)
