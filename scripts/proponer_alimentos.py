"""Propone data/alimentos.csv (grupo AESAN, alérgenos propios y contaminantes de cada alimento BEDCA del catálogo).

Reglas por palabras sobre el nombre BEDCA normalizado; gana la primera que encaja. Las filas `revisado=sí` no se
pisan: la propuesta es un punto de partida que se revisa a mano.
Uso: uv run python scripts/proponer_alimentos.py
"""

import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from optidieta.alimentos import COLUMNAS  # noqa: E402
from optidieta.mapping import read_mapping  # noqa: E402
from optidieta.textutil import norm  # noqa: E402

RUTA = ROOT / "data" / "alimentos.csv"

# (patrón, grupo, alérgenos, contaminantes)
R: list[tuple[str, str, str, str]] = [
    (r"emperador|pez espada|atun rojo|tiburon|cazon|lucio", "pescado", "pescado", "mercurio"),
    (r"atun|bacalao|caballa|lubina|merluza|salmon|sardina|trucha|boqueron|anchoa|dorada|rape", "pescado",
     "pescado", ""),
    (r"gamba|langostino|cigala|cangrejo", "marisco", "crustaceos", ""),
    (r"almeja|mejillon|calamar|pulpo|sepia|berberecho", "marisco", "moluscos", ""),
    (r"bebida de soja|yogur de soja", "lacteo", "soja", ""),
    (r"mantequilla", "otra_grasa", "leche", ""),
    (r"\bleche|queso|yogur|kefir|cuajada", "lacteo", "leche", ""),
    (r"arroz integral", "cereal_integral", "", "arsenico_arroz"),
    (r"\barroz", "cereal_refinado", "", "arsenico_arroz"),
    (r"pasta.*integral|harina de trigo, integral|pan integral|salvado|avena", "cereal_integral", "gluten", ""),
    (r"pasta.*con huevo", "cereal_refinado", "gluten,huevo", ""),
    (r"pasta|harina de trigo|\bpan\b|cereales desayuno|centeno|cuscus|semola", "cereal_refinado", "gluten", ""),
    (r"harina de maiz", "cereal_refinado", "", ""),
    (r"quinoa", "cereal_integral", "", ""),
    (r"\bhuevo", "huevo", "huevo", ""),
    (r"jamon|chorizo|salchich|bacon|embutido|fuet|lomo embuchado|salami", "carne_procesada", "", ""),
    (r"\bpollo|\bpavo|\bconejo|\bpato\b", "carne_blanca", "", ""),
    (r"\bcerdo|\bcordero|\bternera|\bvaca\b|\bbuey|vacuno", "carne_roja", "", ""),
    (r"aceite de oliva", "aceite_oliva", "", ""),
    (r"\baceite|margarina", "otra_grasa", "", ""),
    (r"patata|batata|boniato|yuca", "tuberculo", "", ""),
    (r"cacahuete", "fruto_seco", "cacahuete", ""),
    (r"almendra|anacardo|avellana|\bnuez|pistacho|macadamia", "fruto_seco", "frutos_cascara", ""),
    (r"sesamo", "fruto_seco", "sesamo", ""),
    (r"castana|\bpipa|semilla", "fruto_seco", "", ""),
    (r"\bsoja", "legumbre", "soja", ""),
    (r"altramuz", "legumbre", "altramuces", ""),
    (r"alubia|garbanzo|judia blanca|judia pinta|lenteja", "legumbre", "", ""),
    (r"azucar|\bmiel\b|mermelada", "dulce", "", ""),
    (r"\bsal\b|pimenton|comino|canela|oregano|pimienta|especia|vinagre|perejil|jengibre|\bajo\b|laurel|tomillo",
     "condimento", "", ""),
    (r"\bapio", "verdura", "apio", ""),
    (r"arandano|caqui|cereza|frambuesa|fresa|granada|kiwi|mandarina|mango|manzana|melocoton|melon|naranja|"
     r"papaya|\bpera\b|\bpina\b|platano|pomelo|\buva|aguacate|\blima\b|limon|datil|higo|ciruela|sandia|"
     r"albaricoque",
     "fruta", "", ""),
    (r"acelga|alcachofa|berenjena|brocoli|calabacin|calabaza|cebolla|champinon|seta|\bcol\b|coliflor|endibia|"
     r"escarola|esparrago|espinaca|guisante|\bhaba|judia verde|lechuga|maiz|pepino|pimiento|puerro|remolacha|"
     r"repollo|rabano|tomate|zanahoria|\bnabo|canonigo|rucula",
     "verdura", "", ""),
]
_R = [(re.compile(p), g, a, c) for p, g, a, c in R]


def proponer(nombre: str) -> tuple[str, str, str]:
    n = norm(nombre)
    for rx, g, a, c in _R:
        if rx.search(n):
            return g, a, c
    return "", "", ""


def main() -> None:
    m = read_mapping(ROOT / "data" / "mapping.csv")
    inc = m[(m.revisado == "sí") & (m.excluir != "sí") & m.bedca_id.notna()]
    actuales = {int(float(b)): n for b, n in zip(inc.bedca_id, inc.bedca_nombre, strict=True)}
    if RUTA.exists():
        prev = pd.read_csv(RUTA, sep=";", dtype=str, keep_default_na=False)
    else:
        prev = pd.DataFrame(columns=COLUMNAS)
    revisadas = {int(r.bedca_id): r for r in prev.itertuples() if r.revisado.strip().lower() in ("sí", "si")}
    previas = {int(r.bedca_id): r for r in prev.itertuples()}
    filas = []
    for bid, nombre in sorted(actuales.items(), key=lambda t: norm(t[1])):
        if bid in revisadas:
            filas.append({c: getattr(revisadas[bid], c) for c in COLUMNAS})
            continue
        g, a, c = proponer(nombre)
        p = previas.get(bid)
        filas.append({"bedca_id": bid, "bedca_nombre": nombre, "grupo": g, "alergenos": a, "contaminantes": c,
                      "usda_fdc_id": getattr(p, "usda_fdc_id", "") if p else "",
                      "usda_desc": getattr(p, "usda_desc", "") if p else "", "revisado": "no"})
    out = pd.DataFrame(filas, columns=COLUMNAS)
    out.to_csv(RUTA, sep=";", index=False)
    print(f"filas: {len(out)}, sin grupo: {(out.grupo == '').sum()}, revisadas: {(out.revisado == 'sí').sum()}")
    for r in out[out.grupo == ""].itertuples():
        print("  sin grupo:", r.bedca_id, r.bedca_nombre)


if __name__ == "__main__":
    main()
