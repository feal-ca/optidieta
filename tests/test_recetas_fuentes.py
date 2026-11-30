import json
from pathlib import Path

from optidieta.recetas.fuentes import RecetaBruta, parse_canal_salut, trocear_recetario

FIX = Path(__file__).parent / "fixtures"
URL = "https://canalsalut.gencat.cat/ca/detalls/article/amanida-escarola-magrana-pinyons-00001"


def test_parse_canal_salut():
    r = parse_canal_salut((FIX / "canalsalut_amanida.html").read_text(encoding="utf-8"), URL, "comida")
    assert r.nombre == "Amanida d'escarola, magrana i pinyons"
    assert r.id == "aspcat:amanida-escarola-magrana-pinyons-00001"
    assert r.raciones == 4
    assert len(r.ingredientes) == 7 and r.ingredientes[2] == "40-50 g de pinyons (o ametlles)"
    assert len(r.pasos) == 6 and r.pasos[0] == "Esgraneu la magrana i reserveu-la."
    assert r.adaptada_de == "ASPCAT" and r.url == URL and r.fuente == "canalsalut"
    assert r.franja_fuente == "comida" and r.duracion_min is None and r.valoracion is None


def test_parse_canal_salut_sin_raciones():
    html = (FIX / "canalsalut_amanida.html").read_text(encoding="utf-8").replace("per a 4 persones", "")
    assert parse_canal_salut(html, URL, "comida").raciones is None


DOS = {"recetas": [
    {"nombre": "Amanida de llenties amb vinagreta de maduixes", "raciones": 4,
     "ingredientes": ["250 g de llenties crues", "2 unitats d'enciam romà mitjà"], "pasos": ["Coeu les llenties."]},
    {"nombre": "Amanida de mongetes tendres amb tomàquet al perfum d'all", "raciones": 4,
     "ingredientes": ["800 g de mongetes tendres", "4 tomàquets carnosos"], "pasos": ["Coeu les mongetes."]},
]}


def test_trocear_recetario(tmp_path):
    llamadas: list[list[str]] = []

    def run(cmd):
        llamadas.append(cmd)
        return {"structured_output": DOS, "total_cost_usd": 0.01}

    texto = (FIX / "receptari_mini.txt").read_text(encoding="utf-8")
    rs = trocear_recetario(texto, "facils", tmp_path, run=run)
    assert len(rs) == 2 and all(isinstance(r, RecetaBruta) for r in rs)
    assert all(r.adaptada_de == "ASPCAT" and r.fuente == "receptari:facils" for r in rs)
    assert rs[0].id == "facils:amanida-de-llenties-amb-vinagreta-de-maduixes"
    assert rs[0].raciones == 4 and rs[0].ingredientes[0] == "250 g de llenties crues"
    assert len(llamadas) == 1 and "--json-schema" in llamadas[0] and "--strict-mcp-config" in llamadas[0]
    assert "Amanida de llenties" in llamadas[0][2]
    # segunda vez: de la caché, sin llamar al modelo
    assert trocear_recetario(texto, "facils", tmp_path, run=run) == rs
    assert len(llamadas) == 1


def test_trocear_recetario_trozos_solapados_sin_duplicados(tmp_path):
    def run(cmd):
        return {"structured_output": DOS}

    texto = "\n".join(f"línea {i} " + "x" * 90 for i in range(300))  # ~30.000 caracteres: varios trozos
    rs = trocear_recetario(texto, "facils", tmp_path, run=run, trozo=8000)
    assert len(rs) == 2  # la misma receta en dos trozos se queda una vez
    assert len(list(tmp_path.glob("facils_*.json"))) >= 4


def test_trocear_recetario_codinucat(tmp_path):
    rs = trocear_recetario("texto", "hivern", tmp_path, run=lambda cmd: {"structured_output": DOS})
    assert rs[0].adaptada_de == "CoDiNuCat"
    json.dumps([r.id for r in rs])


def test_raciones_en_palabras():
    html = (FIX / "canalsalut_amanida.html").read_text(encoding="utf-8")
    for texto, n in [("INGREDIENTS PER A DUES-TRES PERSONES", 2), ("INGREDIENTS PER A QUATRE PERSONES", 4),
                     ("Ingredients per a 6 racions", 6), ("Ingredients (per a 2-3 persones)", 2)]:
        assert parse_canal_salut(html.replace("Ingredients per a 4 persones", texto), URL).raciones == n
