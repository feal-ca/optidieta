"""Empareja cada alimento de data/alimentos.csv sin `usda_fdc_id` con un alimento de USDA SR Legacy.

`claude -p` (suscripción) traduce el nombre BEDCA a una descripción al estilo SR Legacy; rapidfuzz busca la más
parecida entre las de USDA. Caché por alimento en data/raw/usda/emparejar/. Revisar a mano las de puntuación baja:
el script las lista. Uso: uv run python scripts/emparejar_usda.py [--model haiku]
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
from rapidfuzz import fuzz, process

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from optidieta.cli import paths  # noqa: E402
from optidieta.fsutil import write_atomic  # noqa: E402
from optidieta.sources.usda import csv_dir, load_values  # noqa: E402

UMBRAL = 80
SCHEMA = {"type": "object", "properties": {"consultas": {"type": "array", "items": {
    "type": "object", "properties": {"bedca_id": {"type": "integer"}, "consulta": {"type": "string"}},
    "required": ["bedca_id", "consulta"]}}}, "required": ["consultas"]}
PROMPT = ("Para cada alimento español de la lista (id: nombre de la base BEDCA), escribe la descripción en inglés "
          "que tendría el mismo alimento, en el mismo estado (crudo, cocido, en conserva, congelado), en USDA SR "
          "Legacy, con su estilo de nombres: por ejemplo 'Lentils, mature seeds, raw', 'Fish, hake, raw', "
          "'Cheese, gouda', 'Milk, reduced fat, fluid, 2% milkfat'. Lista:\n{lista}")
SYSTEM = "Conoces la base USDA FoodData Central SR Legacy y sus descripciones de alimentos."


def consultas(filas: list[tuple[int, str]], cache: Path, model: str) -> dict[int, str]:
    cache.mkdir(parents=True, exist_ok=True)
    out = {bid: json.loads((cache / f"{bid}.json").read_text())["consulta"]
           for bid, _ in filas if (cache / f"{bid}.json").exists()}
    faltan = [(b, n) for b, n in filas if b not in out]
    if not faltan:
        return out
    lista = "\n".join(f"{b}: {n}" for b, n in faltan)
    cmd = ["claude", "-p", PROMPT.format(lista=lista), "--model", model, "--output-format", "json",
           "--json-schema", json.dumps(SCHEMA), "--no-session-persistence", "--strict-mcp-config",
           "--disable-slash-commands", "--setting-sources", "", "--system-prompt", SYSTEM]
    r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=600, check=False)
    if r.returncode != 0:
        raise RuntimeError(f"claude salió con {r.returncode}: {r.stderr.strip()[:300]}")
    res = json.loads(r.stdout)
    for c in res["structured_output"]["consultas"]:
        write_atomic(cache / f"{c['bedca_id']}.json", json.dumps(c, ensure_ascii=False))
        out[int(c["bedca_id"])] = c["consulta"]
    return out


def main(model: str) -> None:
    p = paths()
    d = csv_dir(p["usda"])
    if d is None:
        sys.exit("falta USDA: uv run optidieta fetch --solo-usda")
    usda = load_values(d)
    descs = usda["descripcion"].to_dict()
    al = pd.read_csv(p["alimentos"], sep=";", dtype=str, keep_default_na=False)
    pend = [(int(r.bedca_id), r.bedca_nombre) for r in al.itertuples() if not r.usda_fdc_id.strip()]
    q = consultas(pend, p["usda"] / "emparejar", model)
    bajas = []
    for i, r in al.iterrows():
        bid = int(r.bedca_id)
        if bid not in q:
            continue
        desc, score, fdc = process.extractOne(q[bid], descs, scorer=fuzz.token_set_ratio)
        al.at[i, "usda_fdc_id"] = str(fdc)
        al.at[i, "usda_desc"] = desc
        if score < UMBRAL:
            bajas.append(f"{bid} {r.bedca_nombre} → {q[bid]!r} → {desc} ({score:.0f})")
    al.to_csv(p["alimentos"], sep=";", index=False)
    print(f"emparejados: {len(q)}, puntuación < {UMBRAL}: {len(bajas)}")
    for b in bajas:
        print("  ", b)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="haiku")
    main(ap.parse_args().model)
