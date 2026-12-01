"""optidieta fetch | propose | etiquetas | build | census | recetas"""

import argparse
import collections
import json
import os
from dataclasses import asdict
from pathlib import Path

import pandas as pd
import requests

from optidieta.alimentos import load_alimentos
from optidieta.catalog import build_catalog
from optidieta.catalog_schema import validate_catalog
from optidieta.conservacion import load_conservacion
from optidieta.mapping import merge, propose, read_mapping, write_mapping
from optidieta.sources import bedca, etiqueta, mercadona, off, usda

ROOT = Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    return Path(os.environ.get("OPTIDIETA_DATA", ROOT / "data"))


def paths() -> dict[str, Path]:
    d = data_dir()
    return {
        "data": d, "raw": d / "raw", "merca": d / "raw" / "mercadona", "bedca": d / "raw" / "bedca",
        "off": d / "raw" / "off", "etiquetas": d / "raw" / "etiquetas", "products": d / "raw" / "products.json",
        "bedca_frame": d / "raw" / "bedca.parquet", "usda": d / "raw" / "usda", "alimentos": d / "alimentos.csv",
        "mapping": d / "mapping.csv", "catalog": d / "catalog.parquet",
        "subcats": ROOT / "config" / "subcategorias.toml", "conservacion": ROOT / "config" / "conservacion.toml",
        "recetas_raw": d / "raw" / "recetas", "recetario": d / "recetario.parquet",
        "recetario_ing": d / "recetario_ingredientes.parquet", "revision_recetas": d / "revision_recetas",
        "medidas": d / "medidas_caseras.csv", "equivalentes": ROOT / "config" / "equivalentes.toml",
        "temporada": ROOT / "config" / "temporada.toml", "alias": ROOT / "config" / "alias_alimentos.toml",
    }


def load_products(p) -> list[mercadona.MercaProduct]:
    return [mercadona.MercaProduct(**d) for d in json.loads(p["products"].read_text(encoding="utf-8"))]


def _progress(label):
    n = [0]

    def f(*_):
        n[0] += 1
        if n[0] % 50 == 0:
            print(f"  {label}: {n[0]}", flush=True)
    return f


def cmd_fetch(args) -> None:
    p = paths()
    s = requests.Session()
    if args.solo_usda:
        print("USDA SR Legacy…", flush=True)
        print(f"  {usda.fetch_sr_legacy(p['usda'], session=s)}")
        return
    if args.refresh:
        mercadona.clear_listings(p["merca"])
    print("Mercadona…", flush=True)
    prods = mercadona.fetch_all(p["merca"], mercadona.load_included(p["subcats"]), session=s, delay=args.delay,
                                progress=_progress("productos"))
    p["products"].parent.mkdir(parents=True, exist_ok=True)
    p["products"].write_text(json.dumps([asdict(x) for x in prods], ensure_ascii=False), encoding="utf-8")
    print(f"  {len(prods)} productos")

    print("BEDCA…", flush=True)
    lst = bedca.fetch_food_list(p["bedca"], session=s)
    foods, tick = [], _progress("alimentos BEDCA")
    for fid, _ in lst:
        f = bedca.parse_food(bedca.fetch_food(fid, p["bedca"], session=s, delay=args.delay / 3))
        if f is not None:
            foods.append(f)
        tick()
    bedca.foods_frame(foods).to_parquet(p["bedca_frame"])
    print(f"  {len(foods)} alimentos")

    print("Open Food Facts…", flush=True)
    fetch_labels(prods, p["off"], s, args.delay * 1.5)
    if not args.sin_usda:
        print("USDA SR Legacy…", flush=True)
        usda.fetch_sr_legacy(p["usda"], session=s)
    print("Hecho.")


def fetch_labels(prods, off_dir, session, delay) -> int:
    """Descarga etiquetas; si OFF limita o falla, para y avisa (lo bajado queda en caché)."""
    tick, n = _progress("etiquetas"), 0
    for x in prods:
        try:
            off.fetch_label(x.ean, off_dir, session=session, delay=delay)
        except requests.RequestException as e:
            print(f"Open Food Facts no responde ({e}). Lo descargado queda en caché: "
                  "vuelve a ejecutar `optidieta fetch` más tarde para completar las etiquetas.")
            break
        n += 1
        tick()
    return n


def cmd_propose(args) -> None:
    p = paths()
    prods = load_products(p)
    proposed = propose(prods, pd.read_parquet(p["bedca_frame"]))
    out = merge(read_mapping(p["mapping"]), proposed)
    write_mapping(out, p["mapping"])
    print(f"{p['mapping']}: {len(out)} filas, {(out.revisado == 'sí').sum()} revisadas")


def labels_for(prods, off_dir: Path) -> dict[str, dict[str, float]]:
    out = {}
    for x in prods:
        f = off_dir / f"{x.ean}.json"
        if x.ean and f.exists():
            out[str(x.id)] = off.parse_label(json.loads(f.read_text(encoding="utf-8")))
    return out


def merca_labels_for(prods, dir_: Path) -> dict[str, dict[str, float]]:
    out = {}
    for x in prods:
        f = dir_ / f"{x.id}.json"
        if f.exists():
            out[str(x.id)] = etiqueta.parse_label(json.loads(f.read_text(encoding="utf-8")))
    return out


def cmd_etiquetas(args) -> None:
    """Lee con Claude (tu suscripción, vía `claude -p`) la foto de la etiqueta de los productos del catálogo."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    p = paths()
    m = read_mapping(p["mapping"])
    ok = (m.revisado == "sí") & (m.excluir != "sí")  # read_mapping ya normaliza "si" → "sí"
    ids = list(dict.fromkeys(m.loc[ok, "mercadona_id"].astype(str)))
    todo = [i for i in ids if not (p["etiquetas"] / f"{i}.json").exists()]
    if args.limit:
        todo = todo[:args.limit]
    print(f"{len(ids)} productos en el catálogo; leyendo {len(todo)} con {args.workers} en paralelo…", flush=True)

    def one(pid):  # sin Session compartida: requests no garantiza que sea segura entre hilos
        f = p["merca"] / f"product_{pid}.json"
        detail = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        return etiqueta.read_label(pid, detail, p["etiquetas"], model=args.model)

    hechos = fallos = sin_foto = 0
    coste = 0.0
    with ThreadPoolExecutor(args.workers) as ex:
        futs = {ex.submit(one, i): i for i in todo}
        for fut in as_completed(futs):
            try:
                d = fut.result()
            except Exception as e:  # un fallo no para el resto; se reintenta en la próxima ejecución
                fallos += 1
                print(f"  fallo en {futs[fut]}: {e}", flush=True)
                continue
            if d is None:
                sin_foto += 1
            else:
                hechos += 1
                coste += d.get("coste_usd") or 0
            if (hechos + fallos + sin_foto) % 25 == 0:
                print(f"  {hechos + fallos + sin_foto}/{len(todo)} (coste equivalente {coste:.2f} $)", flush=True)
    print(f"Leídas: {hechos} · sin foto trasera: {sin_foto} · fallos: {fallos} · coste equivalente: {coste:.2f} $")


def reparse_bedca(p) -> None:
    foods = [bedca.parse_food(f.read_text(encoding="utf-8")) for f in sorted(p["bedca"].glob("f_*.xml"))]
    bedca.foods_frame([f for f in foods if f is not None]).to_parquet(p["bedca_frame"])


def cmd_build(args) -> None:
    p = paths()
    reparse_bedca(p)
    prods = load_products(p)
    d = usda.csv_dir(p["usda"])
    fecha = p["merca"] / "fetched_at.txt"
    cat, rep = build_catalog(prods, pd.read_parquet(p["bedca_frame"]), read_mapping(p["mapping"]),
                             labels_for(prods, p["off"]), merca_labels_for(prods, p["etiquetas"]),
                             alimentos=load_alimentos(p["alimentos"]), usda=usda.load_values(d) if d else None,
                             conservacion_tabla=load_conservacion(p["conservacion"]),
                             un_ingrediente=mercadona.load_un_ingrediente(p["subcats"]),
                             precio_fecha=fecha.read_text(encoding="utf-8").strip() if fecha.exists() else "")
    probs = validate_catalog(cat)
    if probs:
        raise SystemExit("El catálogo no cumple el contrato:\n  " + "\n  ".join(probs))
    cat.to_parquet(p["catalog"])
    print(rep.texto())
    print(f"→ {p['catalog']}")


def cmd_census(args) -> None:
    p = paths()
    c: collections.Counter[str] = collections.Counter()
    for f in p["bedca"].glob("f_*.xml"):
        food = bedca.parse_food(f.read_text(encoding="utf-8"))
        if food is not None:
            c.update(food.sin_mapear)
    for name, n in c.most_common():
        print(f"{n:5d}  {name}")


def kcal_bedca(frame: pd.DataFrame) -> dict[int, float]:
    e = frame.set_index("bedca_id")["n_energia_kcal"].dropna()
    return {int(k): float(v) for k, v in e.items()}


def fuentes_recetas(p, session=None) -> list:
    from optidieta.recetas import fuentes
    raw = p["recetas_raw"]
    print("Canal Salut…", flush=True)
    rs = fuentes.fetch_canal_salut(raw / "canalsalut", session=session)
    print(f"  {len(rs)} recetas\nRecetarios PDF…", flush=True)
    rec = fuentes.fetch_recetarios(raw / "recetarios", session=session)
    print(f"  {len(rec)} recetas\nRecetasDeLaAbuela…", flush=True)
    ab = fuentes.load_abuela(fuentes.fetch_abuela(raw, session=session))
    print(f"  {len(ab)} recetas de España", flush=True)
    return rs + rec + ab


def cmd_recetas(args) -> None:
    """Recetario normalizado con Claude (suscripción, vía `claude -p`): fuentes, normalización, validación."""
    from optidieta.auditoria import puede_sobrescribir, resumen
    from optidieta.recetas import recetario as rc
    from optidieta.recetas.normalizar import cache_path, normalizar
    from optidieta.recetas.tablas import load_alias, load_equivalentes, load_medidas, load_temporada

    p = paths()
    rev_dir = p["revision_recetas"]
    if args.resumen:
        r = resumen(pd.read_csv(rev_dir / "muestra.csv", sep=";", dtype=str, keep_default_na=False))
        print(f"Revisadas {r['revisados']}, con error {r['errores']}: tasa de error {r['tasa_error']:.1%}")
        return
    alimentos = load_alimentos(p["alimentos"])
    s = requests.Session()
    brutas = fuentes_recetas(p, s)
    if args.muestra:
        rec, ing = pd.read_parquet(p["recetario"]), pd.read_parquet(p["recetario_ing"])
        csv_path = rev_dir / "muestra.csv"
        if not puede_sobrescribir(csv_path):
            raise SystemExit(f"{csv_path} ya tiene revisiones; muévelo antes de sacar otra muestra")
        csv, html = rc.muestra(rec, ing, {b.id: b for b in brutas}, args.muestra, args.seed, alimentos)
        rev_dir.mkdir(parents=True, exist_ok=True)
        csv.to_csv(csv_path, sep=";", index=False)
        (rev_dir / "muestra.html").write_text(html, encoding="utf-8")
        print(f"→ {csv_path} y muestra.html ({len(csv)} recetas)")
        return

    from optidieta.recetas.fuentes import preseleccionar
    eq = load_equivalentes(p["equivalentes"], alimentos)
    medidas = load_medidas(p["medidas"])
    alias = load_alias(p["alias"], alimentos)
    bedca_frame = pd.read_parquet(p["bedca_frame"])
    porcion = {int(k): float(v) for k, v in zip(bedca_frame.bedca_id, bedca_frame.porcion_comestible, strict=True)
               if pd.notna(v)}
    todo = preseleccionar(brutas, args.n)
    if args.limit:
        todo = todo[:args.limit]
    norm_dir = p["recetas_raw"] / "norm"
    nuevas = sum(not cache_path(norm_dir, b.id).exists() for b in todo)
    print(f"Normalizando {len(todo)} recetas ({nuevas} nuevas) con {args.workers} en paralelo…", flush=True)

    def one(b):
        return normalizar(b, alimentos, medidas, eq, norm_dir, model=args.model, alias=alias, porcion=porcion)

    try:
        recetas, no_receta, fallos = rc.normalizar_todas(todo, one, args.workers)
    except RuntimeError as e:
        raise SystemExit(str(e)) from e
    from dataclasses import replace

    from optidieta.recetas.clasificar import clasificar
    tipos = clasificar(recetas, {b.id: b.tipo_fuente for b in todo}, p["recetas_raw"] / "tipos", model=args.model)
    recetas = [replace(r, tipo_plato=tipos[r.id]) for r in recetas]
    coste = sum(json.loads(cache_path(norm_dir, b.id).read_text(encoding="utf-8")).get("coste_usd") or 0
                for b in todo if cache_path(norm_dir, b.id).exists())
    rec, ing, rev = rc.compilar(sorted(recetas, key=lambda r: r.id), alimentos,
                                kcal_bedca(bedca_frame),
                                load_temporada(p["temporada"], "amplia"), load_temporada(p["temporada"], "estricta"),
                                eq)
    rec.to_parquet(p["recetario"])
    ing.to_parquet(p["recetario_ing"])
    rev_dir.mkdir(parents=True, exist_ok=True)
    rev.to_csv(rev_dir / "cola.csv", sep=";", index=False)
    faltan = rc.alimentos_que_faltan(rev)
    faltan.to_csv(rev_dir / "faltan.csv", sep=";", index=False)
    cob = rc.cobertura(rec)
    print(cob.pivot_table(index=["dieta", "tipo"], columns="estacion", values="recetas").to_string())
    print(f"Celdas bajo el mínimo: {int((~cob.ok).sum())} de {len(cob)}")
    if len(rec):
        print("Por tipo de plato: " + ", ".join(f"{t or 'sin tipo'} {n}"
                                               for t, n in rec.tipo_plato.value_counts().items()))
    if len(faltan):
        print("Alimentos que faltan (recetas): " + ", ".join(f"{a} ({n})" for a, n in faltan.head(15).values))
    print(f"Válidas: {len(rec)} · en revisión: {len(rev)} · no son receta: {no_receta} · fallos: {fallos} · "
          f"coste equivalente: {coste:.2f} $")
    print(f"→ {p['recetario']}, {p['recetario_ing']}, {rev_dir}/cola.csv, {rev_dir}/faltan.csv")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="optidieta")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="descarga Mercadona, BEDCA y Open Food Facts (con caché)")
    f.add_argument("--refresh", action="store_true", help="vuelve a bajar listados y precios de Mercadona")
    f.add_argument("--delay", type=float, default=1.0)
    f.add_argument("--sin-usda", action="store_true", help="no descarga USDA SR Legacy")
    f.add_argument("--solo-usda", action="store_true", help="solo descarga USDA SR Legacy")
    f.set_defaults(fn=cmd_fetch)
    sub.add_parser("propose", help="propone emparejamientos en data/mapping.csv").set_defaults(fn=cmd_propose)
    e = sub.add_parser("etiquetas", help="lee con Claude (suscripción) la foto de la etiqueta de Mercadona")
    e.add_argument("--workers", type=int, default=4)
    e.add_argument("--limit", type=int, default=0, help="como mucho N productos (0 = todos)")
    e.add_argument("--model", default="haiku")
    e.set_defaults(fn=cmd_etiquetas)
    sub.add_parser("build", help="construye data/catalog.parquet").set_defaults(fn=cmd_build)
    sub.add_parser("census", help="componentes BEDCA sin mapear").set_defaults(fn=cmd_census)
    r = sub.add_parser("recetas", help="recetario normalizado con Claude (suscripción)")
    r.add_argument("--n", type=int, default=1500, help="recetas preseleccionadas (las de la ASPCAT van todas)")
    r.add_argument("--workers", type=int, default=4)
    r.add_argument("--limit", type=int, default=0, help="como mucho N recetas (0 = todas)")
    r.add_argument("--model", default="haiku")
    r.add_argument("--muestra", type=int, default=0, help="saca N recetas válidas al azar para revisar a mano")
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--resumen", action="store_true", help="tasa de error de la muestra revisada")
    r.set_defaults(fn=cmd_recetas)
    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
