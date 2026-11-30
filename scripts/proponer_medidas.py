"""Propone data/medidas_caseras.csv desde la tabla de raciones estándar y medidas caseras de la UCM.

Descarga el PDF, lo pasa por `pdftotext -layout` y pide a `claude -p` (suscripción, Haiku) las filas
`alimento;medida;gramos` de cada trozo. El resultado se revisa a mano contra el PDF.
Fuente: Aparicio A, Perea JM. Tablas de peso de raciones estándar, de unidades de alimentos, y otras unidades
caseras. En: Nutriguía, 2ª ed. Panamericana, 2015. https://www.ucm.es/idinutricion/file/tablas-de-raciones-estandar_web
Uso: uv run python scripts/proponer_medidas.py
"""

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
URL = "https://www.ucm.es/idinutricion/file/tablas-de-raciones-estandar_web"
CACHE = ROOT / "data" / "raw" / "recetas" / "ucm"
SALIDA = ROOT / "data" / "medidas_caseras.csv"
LINEAS = 120

SCHEMA = {"type": "object", "properties": {"filas": {"type": "array", "items": {"type": "object", "properties": {
    "alimento": {"type": "string"}, "medida": {"type": "string"}, "gramos": {"type": "number"}},
    "required": ["alimento", "medida", "gramos"]}}}, "required": ["filas"]}
PROMPT = """Este es un trozo de una tabla (texto de un PDF a columnas) con cuatro columnas: Alimento, Ración (g),
Unidad (g) y Otras medidas caseras (g). Devuelve una fila por cada cifra de la tabla:
- alimento: el nombre tal cual (si la fila cubre varios, como "Garbanzo, lenteja, judía y soja", deja el nombre
  completo).
- medida: "ración", "unidad" u otra medida, con el texto entre paréntesis si lo hay. Ejemplos:
  "ración", "ración (ensalada)", "unidad (mediana)", "cs rasa", "cs colmada", "rebanada grande", "puñado".
  Una cifra de la columna Ración con paréntesis es "ración (texto)"; de la columna Unidad, "unidad (texto)";
  de la de otras medidas, solo el texto.
- gramos: la cifra (coma decimal → punto).
No inventes filas ni cifras. Ignora cabeceras, números de página y títulos de sección.

{texto}"""


def run_claude(prompt: str) -> dict:
    cmd = ["claude", "-p", prompt, "--model", "haiku", "--tools", "", "--output-format", "json",
           "--json-schema", json.dumps(SCHEMA), "--no-session-persistence", "--strict-mcp-config",
           "--disable-slash-commands", "--setting-sources", ""]
    r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300, check=False)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[:300])
    return json.loads(r.stdout)


def main() -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    pdf, txt = CACHE / "ucm.pdf", CACHE / "ucm.txt"
    if not pdf.exists():
        r = requests.get(URL, timeout=60)
        r.raise_for_status()
        pdf.write_bytes(r.content)
    if not txt.exists():
        subprocess.run(["pdftotext", "-layout", str(pdf), str(txt)], check=True)
    lineas = txt.read_text(encoding="utf-8").splitlines()
    inicio = next(i for i, linea in enumerate(lineas) if linea.startswith("01 Cereales"))
    lineas = lineas[inicio:]
    filas, coste = [], 0.0
    for n, k in enumerate(range(0, len(lineas), LINEAS)):
        cache = CACHE / f"trozo_{n:02d}.json"
        if cache.exists():
            res = json.loads(cache.read_text(encoding="utf-8"))
        else:
            res = run_claude(PROMPT.format(texto="\n".join(lineas[k:k + LINEAS])))
            cache.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
        coste += res.get("total_cost_usd") or 0
        filas += res["structured_output"]["filas"]
        print(f"trozo {n}: {len(res['structured_output']['filas'])} filas", file=sys.stderr)
    df = pd.DataFrame(filas).drop_duplicates()
    df["alimento"] = df["alimento"].str.replace(r"\s+", " ", regex=True).str.strip()
    df.to_csv(SALIDA, sep=";", index=False)
    print(f"{SALIDA}: {len(df)} filas · coste equivalente {coste:.2f} $")


if __name__ == "__main__":
    main()
