"""Recetario compilado (recetas válidas + sus ingredientes), cola de revisión, cobertura y muestra de revisión."""

import dataclasses
import html as _html
import json
from collections.abc import Mapping

import pandas as pd

from optidieta.alimentos import Alimento
from optidieta.recetas.derivar import dietas, opcionales_a_quitar, temporada
from optidieta.recetas.fuentes import RecetaBruta
from optidieta.recetas.modelo import Receta, es_principal, problemas
from optidieta.textutil import norm

ESTACIONES = {"invierno": {12, 1, 2}, "primavera": {3, 4, 5}, "verano": {6, 7, 8}, "otono": {9, 10, 11}}
DIETAS_COBERTURA = ("omnivora", "vegetariana", "vegana", "sin_gluten", "sin_lactosa")
DIETAS_ESTRICTAS = ("vegetariana", "vegana", "sin_gluten")  # sin lactosa es adaptable (spec)
MINIMOS = {"comida_cena": 40, "desayuno_merienda": 10}
COLS_ING = ["receta_id", "orden", "texto", "alimento_id", "g_racion", "g_min", "g_max", "papel", "grupo_equiv",
            "g_estimado"]


def compilar(recetas: list[Receta], alimentos: Mapping[int, Alimento], kcal_100g: Mapping[int, float],
             temporada_amplia: Mapping[int, frozenset[int]], temporada_estricta: Mapping[int, frozenset[int]],
             equivalentes: Mapping[str, frozenset[int]] | None = None,
             ) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """(recetas, ingredientes, revisión). Una receta con algún problema va solo a revisión."""
    filas, ings, rev = [], [], []
    problemas_de = {r.id: problemas(r, alimentos, kcal_100g, equivalentes) for r in recetas}
    duplicada_de = _duplicadas([r for r in recetas if not problemas_de[r.id]])
    for r in recetas:
        ps = problemas_de[r.id] or ([f"duplicada de {duplicada_de[r.id]}"] if r.id in duplicada_de else [])
        # si la receta es válida, lo que falta son opcionales o ingredientes menores: se omiten de la tabla de
        # ingredientes, pero las dietas y la temporada se calculan con la receta completa
        omitidos = [i.falta for i in r.ingredientes if i.falta]
        completa = r
        r = dataclasses.replace(r, ingredientes=tuple(i for i in r.ingredientes if not i.falta)) if not ps else r
        if ps:
            rev.append({"receta_id": r.id, "nombre": r.nombre, "url": r.url, "problemas": "; ".join(ps),
                        "faltan": ", ".join(i.falta for i in r.ingredientes if i.falta)})
            continue
        filas.append({
            "id": r.id, "nombre": r.nombre, "fuente": r.fuente, "url": r.url, "adaptada_de": r.adaptada_de,
            "raciones": r.raciones, "raciones_estimadas": r.raciones_estimadas, "activo_min": r.activo_min,
            "total_min": r.total_min, "tiempo_estimado": r.tiempo_estimado, "nevera_dias": r.nevera_dias,
            "congelable": r.congelable, "tipo_plato": r.tipo_plato,
            "franjas": sorted(r.franjas), "dietas": sorted(dietas(completa, alimentos)),
            # con ingredientes omitidos (no están en el catálogo) solo se ha juzgado su nombre: el modelo semanal
            # no las usa para restricciones estrictas (celíacos, alergias, vegana)
            "dietas_sin_comprobar": sorted(dietas(completa, alimentos)) if omitidos else [],
            "quitar_para": json.dumps(opcionales_a_quitar(completa, alimentos), ensure_ascii=False),
            "proteina_vegetal": any(i.papel in ("nucleo", "sustituible") and i.alimento_id in alimentos
                                    and alimentos[i.alimento_id].grupo in ("legumbre", "fruto_seco")
                                    for i in r.ingredientes),
            "meses_amplia": sorted(temporada(completa, temporada_amplia)),
            "meses_estricta": sorted(temporada(completa, temporada_estricta)),
            "kcal_racion": round(sum(i.g_racion * kcal_100g.get(i.alimento_id, 0.0) / 100 for i in r.ingredientes),
                                 1),
            "g_racion": round(sum(i.g_racion for i in r.ingredientes), 1), "omitidos": ", ".join(omitidos)})
        for k, i in enumerate(r.ingredientes):
            ings.append({"receta_id": r.id, "orden": k, "texto": i.texto, "alimento_id": i.alimento_id,
                         "g_racion": i.g_racion, "g_min": i.g_min, "g_max": i.g_max, "papel": i.papel,
                         "grupo_equiv": i.grupo_equiv, "g_estimado": i.g_estimado})
    return (pd.DataFrame(filas), pd.DataFrame(ings, columns=COLS_ING),
            pd.DataFrame(rev, columns=["receta_id", "nombre", "url", "problemas", "faltan"]))


_PRIORIDAD_FUENTE = {"canalsalut": 0, "abuela": 2}  # recetarios de la ASPCAT ("receptari:…"): 1


def _nucleo(r: Receta) -> set[int]:
    return {i.alimento_id for i in r.ingredientes if i.papel in ("nucleo", "sustituible") and not i.falta}


def _duplicadas(recetas: list[Receta]) -> dict[str, str]:
    """id → id de la receta que se queda. Misma receta: nombre en castellano casi igual y núcleo casi igual.

    Gana Canal Salut, luego los recetarios de la ASPCAT, luego RecetasDeLaAbuela; dentro de cada una, el id menor.
    La preselección ya quita duplicados por nombre, pero allí los nombres están en el idioma de la fuente."""
    from rapidfuzz import fuzz

    orden = sorted(recetas, key=lambda r: (_PRIORIDAD_FUENTE.get(r.fuente, 1), r.id))
    quedan: list[tuple[Receta, str, set[int]]] = []
    out: dict[str, str] = {}
    for r in orden:
        nombre, nucleo = norm(r.nombre), _nucleo(r)
        for q, q_nombre, q_nucleo in quedan:
            union = nucleo | q_nucleo
            if fuzz.token_sort_ratio(nombre, q_nombre) >= 85 and union and len(nucleo & q_nucleo) / len(union) >= 0.8:
                out[r.id] = q.id
                break
        else:
            quedan.append((r, nombre, nucleo))
    return out


def alimentos_que_faltan(revision: pd.DataFrame) -> pd.DataFrame:
    """Alimentos que no están en alimentos.csv, con cuántas recetas de la cola los piden (de más a menos)."""
    cuenta: dict[str, set[str]] = {}
    for rid, faltan in zip(revision["receta_id"], revision["faltan"], strict=True):
        for f in (x.strip() for x in str(faltan).split(",")):
            if f:
                cuenta.setdefault(norm(f), set()).add(rid)
    out = pd.DataFrame([{"alimento": k, "recetas": len(v)} for k, v in cuenta.items()], columns=["alimento", "recetas"])
    return out.sort_values(["recetas", "alimento"], ascending=[False, True]).reset_index(drop=True)


def _tipo_cobertura(tipo_plato: str, franjas: frozenset[str]) -> str:
    """Celda de cobertura de una receta. Una comida o cena se cierra con un plato único o un segundo (el primero,
    la guarnición y el postre la acompañan); un desayuno, con una receta de desayuno. Sin tipo, por la franja."""
    if tipo_plato in ("unico", "segundo"):
        return "comida_cena"
    if tipo_plato == "desayuno":
        return "desayuno_merienda"
    if tipo_plato:
        return ""
    return "comida_cena" if es_principal(franjas) else "desayuno_merienda"


def cobertura(recetas: pd.DataFrame) -> pd.DataFrame:
    """Recetas válidas por dieta × estación (temporada estricta) × tipo, con `ok` según los mínimos de la spec.

    En las dietas estrictas solo cuentan las recetas con la dieta comprobada (sin ingredientes omitidos). Por tipo de
    plato, en comida y cena cuentan los únicos y los segundos, y en desayuno y merienda los de desayuno."""
    filas = []
    for dieta in DIETAS_COBERTURA:
        for est, meses in ESTACIONES.items():
            for tipo, minimo in MINIMOS.items():
                n = 0
                for r in recetas.itertuples():
                    celda = _tipo_cobertura(r.tipo_plato, frozenset(r.franjas))
                    # comida vegana: dos primeros valen si uno lleva proteína (legumbre, tofu, frutos secos) (spec)
                    if dieta == "vegana" and r.tipo_plato == "primero" and r.proteina_vegetal:
                        celda = "comida_cena"
                    if celda != tipo:
                        continue
                    if dieta != "omnivora" and dieta not in set(r.dietas):
                        continue
                    if dieta in DIETAS_ESTRICTAS and dieta in set(r.dietas_sin_comprobar):
                        continue
                    if meses & set(r.meses_estricta):
                        n += 1
                filas.append({"dieta": dieta, "estacion": est, "tipo": tipo, "recetas": n, "minimo": minimo,
                              "ok": n >= minimo})
    return pd.DataFrame(filas)


def muestra(recetas: pd.DataFrame, ingredientes: pd.DataFrame, originales: Mapping[str, RecetaBruta], n: int,
            seed: int, alimentos: Mapping[int, Alimento] | None = None) -> tuple[pd.DataFrame, str]:
    """N recetas válidas al azar: CSV para anotar (`correcto`, `nota`) y HTML con original y normalizada."""
    m = recetas.sample(n=min(n, len(recetas)), random_state=seed)
    csv = pd.DataFrame({"id": m["id"], "nombre": m["nombre"], "url": m["url"], "correcto": "", "nota": ""})
    secciones = []
    for r in m.itertuples():
        o = originales.get(r.id)
        izq = ("<p><em>original no disponible</em></p>" if o is None else
               f"<h3>{_e(o.nombre)}</h3><p>{o.raciones or '¿?'} raciones · {o.duracion_min or '¿?'} min</p>"
               + _lista("ul", o.ingredientes) + _lista("ol", o.pasos))
        filas_ing = []
        for i in ingredientes[ingredientes.receta_id == r.id].sort_values("orden").itertuples():
            nombre = alimentos[i.alimento_id].bedca_nombre if alimentos and i.alimento_id in alimentos else ""
            filas_ing.append(f"<tr><td>{_e(i.texto)}</td><td>{i.alimento_id} {_e(nombre)}</td>"
                             f"<td>{round(i.g_racion, 1):g}{' ≈' if i.g_estimado else ''}</td>"
                             f"<td>{round(i.g_min, 1):g}–{round(i.g_max, 1):g}</td>"
                             f"<td>{i.papel} {_e(i.grupo_equiv)}</td></tr>")
        der = (f"<h3>{_e(r.nombre)}</h3><p>{r.raciones} raciones{' (estimadas)' if r.raciones_estimadas else ''} · "
               f"{r.activo_min}/{r.total_min} min{' (estimado)' if r.tiempo_estimado else ''} · nevera "
               f"{r.nevera_dias} d · {'congelable' if r.congelable else 'no congelable'} · "
               f"{', '.join(r.franjas)} · {', '.join(r.dietas) or 'omnívora'} · {r.kcal_racion:g} kcal/ración</p>"
               "<table><tr><th>ingrediente</th><th>alimento</th><th>g/ración</th><th>rango</th><th>papel</th></tr>"
               + "".join(filas_ing) + "</table>")
        secciones.append(f'<section><h2><a href="{_e(r.url)}">{_e(r.id)}</a></h2>'
                         f'<div class="par"><div>{izq}</div><div>{der}</div></div></section>')
    html = ("<!doctype html><meta charset='utf-8'><title>Muestra del recetario</title><style>"
            "body{font-family:system-ui;margin:16px;max-width:1300px}.par{display:grid;"
            "grid-template-columns:1fr 1fr;gap:24px}table{border-collapse:collapse;font-size:14px}"
            "td,th{border-bottom:1px solid #ddd;padding:2px 6px;text-align:left}section{border-top:2px solid #333;"
            "margin-top:24px}</style><h1>Muestra del recetario</h1><p>≈ = gramos estimados por el modelo. "
            "Anota <code>correcto</code> (sí/no) y <code>nota</code> en muestra.csv.</p>" + "".join(secciones))
    return csv.reset_index(drop=True), html


def _e(s) -> str:
    return _html.escape(str(s))


def _lista(tag: str, items) -> str:
    return f"<{tag}>" + "".join(f"<li>{_e(x)}</li>" for x in items) + f"</{tag}>"


def normalizar_todas(todo: list, fn, workers: int, max_fallos_seguidos: int = 20) -> tuple[list[Receta], int, int]:
    """Aplica `fn` (normalizar una receta) en paralelo. Un fallo suelto no para el resto (se reintenta en la próxima
    ejecución gracias a la caché); muchos seguidos suelen ser el límite de uso de `claude -p` y paran el proceso."""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    recetas: list[Receta] = []
    no_receta = fallos = seguidos = 0
    with ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(fn, b): b for b in todo}
        for k, fut in enumerate(as_completed(futs), 1):
            try:
                r = fut.result()
            except Exception as e:
                fallos += 1
                seguidos += 1
                print(f"  fallo en {getattr(futs[fut], 'id', futs[fut])}: {e}", flush=True)
                if seguidos >= max_fallos_seguidos:
                    for f in futs:
                        f.cancel()
                    raise RuntimeError(f"{seguidos} fallos seguidos (¿límite de uso de claude?): paro; lo hecho "
                                       "queda en caché") from e
                continue
            seguidos = 0
            if r is None:
                no_receta += 1
            else:
                recetas.append(r)
            if k % 25 == 0:
                print(f"  {k}/{len(todo)}", flush=True)
    return recetas, no_receta, fallos
