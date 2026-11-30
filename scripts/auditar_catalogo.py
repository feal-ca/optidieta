"""Auditoría a mano del catálogo: muestra al azar con la foto de la etiqueta al lado de los valores.

Uso: uv run python scripts/auditar_catalogo.py --n 100 --seed 0   → data/auditoria/muestra.{csv,html}
     uv run python scripts/auditar_catalogo.py --resumen          → tasa de error del CSV ya rellenado
Rellena la columna `correcto` con sí/no (y `nota` si hace falta).
"""

import argparse
import html
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from optidieta.auditoria import muestra, puede_sobrescribir, resumen  # noqa: E402
from optidieta.catalog import load_catalog  # noqa: E402

DIR = ROOT / "data" / "auditoria"


def tarjeta(r: pd.Series) -> str:
    foto = ROOT / r["foto"]
    img = f'<img src="{foto.as_uri()}" loading="lazy">' if foto.exists() else "<p>(sin foto)</p>"
    filas = "".join(f"<tr><th>{html.escape(str(k))}</th><td>{html.escape(str(v))}</td></tr>"
                    for k, v in r.items() if k not in ("foto", "correcto", "nota"))
    return f'<div class="t">{img}<table>{filas}</table></div>'


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--resumen", action="store_true")
    ap.add_argument("--forzar", action="store_true", help="sobrescribe una muestra ya revisada")
    a = ap.parse_args()
    csv = DIR / "muestra.csv"
    if a.resumen:
        print(resumen(pd.read_csv(csv, sep=";", dtype=str, keep_default_na=False)))
        return
    if not a.forzar and not puede_sobrescribir(csv):
        sys.exit(f"{csv} ya tiene revisiones: usa --resumen, o --forzar para empezar otra muestra")
    DIR.mkdir(parents=True, exist_ok=True)
    m = muestra(load_catalog(ROOT / "data" / "catalog.parquet"), a.n, a.seed)
    m.to_csv(csv, sep=";", index=False)
    css = ("body{font-family:sans-serif}.t{display:flex;gap:1em;border-bottom:1px solid #ccc;padding:1em}"
           "img{max-width:600px}th{text-align:left;padding-right:1em}")
    page = f"<!doctype html><meta charset=utf-8><style>{css}</style>" + "".join(tarjeta(r) for _, r in m.iterrows())
    (DIR / "muestra.html").write_text(page, encoding="utf-8")
    print(f"{len(m)} productos → {csv} y {DIR / 'muestra.html'}")


if __name__ == "__main__":
    main()
