import json
from pathlib import Path

from optidieta.recetas.fuentes import (
    RecetaBruta,
    duracion_min,
    load_abuela,
    parse_canal_salut,
    preseleccionar,
    trocear_recetario,
)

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


# ---------- RecetasDeLaAbuela y preselección ----------

def test_load_abuela():
    rs = {r.id: r for r in load_abuela(FIX / "abuela_mini.csv")}
    assert set(rs) == {"abuela:1008", "abuela:1", "abuela:8088", "abuela:1117", "abuela:2", "abuela:17924",
                       "abuela:18012"}  # solo España
    tarta = rs["abuela:1008"]
    assert tarta.duracion_min == 90 and tarta.raciones == 4 and tarta.franja_fuente == "comida"
    assert tarta.ingredientes[1] == "300 gramos de suprema de pollo" and tarta.pasos[0].startswith("Limpia")
    assert tarta.fuente == "abuela" and tarta.adaptada_de == "" and tarta.url.startswith("https://")
    ber = rs["abuela:1"]
    assert ber.duracion_min == 45 and ber.raciones == 4 and ber.franja_fuente == ""
    assert ber.ingredientes[-1] == "Aceite y sal" and ber.pasos[1] == "Lava toda la verdura y córtala en dados."
    assert rs["abuela:1117"].franja_fuente == "desayuno" and rs["abuela:1117"].duracion_min == 30
    assert rs["abuela:8088"].duracion_min is None and rs["abuela:8088"].valoracion is not None
    assert "400 g de carne picada (mitad ternera, mitad cerdo)" in rs["abuela:2"].ingredientes


def test_duracion():
    assert [duracion_min(s) for s in ("1h 30m", "45 min", "30m", "1 h 20 m", "24h", "", "rápido")] == \
        [90, 45, 30, 80, 1440, None, None]


def bruta(id_, nombre, **kw):
    base = dict(id=id_, fuente="abuela", url="", adaptada_de="", nombre=nombre, raciones=4,
                ingredientes=("a", "b", "c"), pasos=("x",), duracion_min=30, franja_fuente="comida", valoracion=4.0)
    base.update(kw)
    return RecetaBruta(**base)


def test_preseleccion_duplicados():
    rs = [bruta("abuela:1", "Lentejas estofadas", valoracion=4.9),
          bruta("aspcat:lentejas", "Lentejas  estofadas", fuente="canalsalut", adaptada_de="ASPCAT",
                duracion_min=None, valoracion=None),
          bruta("abuela:2", "Alcachofas con almejas", valoracion=3.0),
          bruta("abuela:3", "alcachofas con almejas", valoracion=4.5)]
    ids = [r.id for r in preseleccionar(rs, 10)]
    assert ids == ["aspcat:lentejas", "abuela:3"]  # ASPCAT primero; del duplicado, la mejor valorada


def test_preseleccion_filtros():
    rs = [bruta("abuela:largo", "Cocido", duracion_min=120),
          bruta("abuela:muchos", "Paella", ingredientes=tuple("i" * 20)),
          bruta("abuela:sindatos", "Sopa", duracion_min=None, raciones=None),
          bruta("abuela:tarta", "Tarta de queso", franja_fuente="postre", ingredientes=("queso", "harina", "azúcar")),
          bruta("abuela:fruta", "Macedonia", franja_fuente="postre", ingredientes=("naranja", "plátano", "kiwi")),
          bruta("aspcat:sinraciones", "Crema de carbassa", fuente="canalsalut", adaptada_de="ASPCAT",
                duracion_min=None, raciones=None, valoracion=None),
          bruta("aspcat:vacia", "Daus gelats", fuente="canalsalut", adaptada_de="ASPCAT", ingredientes=()),
          bruta("abuela:ok", "Ensalada")]
    assert {r.id for r in preseleccionar(rs, 10)} == {"abuela:fruta", "aspcat:sinraciones", "abuela:ok"}
    assert [r.id for r in preseleccionar(rs, 1)] == ["aspcat:sinraciones"]


def test_tipo_de_plato_de_la_fuente():
    r = parse_canal_salut((FIX / "canalsalut_amanida.html").read_text(encoding="utf-8"), URL, "comida", "primero")
    assert r.tipo_fuente == "primero"
    rs = {r.id: r for r in load_abuela(FIX / "abuela_mini.csv")}
    assert rs["abuela:17924"].tipo_fuente == "primero"  # Entrante
    assert rs["abuela:1117"].tipo_fuente == "desayuno"
    assert rs["abuela:1008"].tipo_fuente == ""  # Plato principal: único o segundo, lo decide el clasificador


def test_preseleccion_incluye_siempre_desayunos():
    rs = [bruta(f"abuela:{k}", f"Guiso {k}", valoracion=5.0) for k in range(5)] + \
         [bruta("abuela:d", "Tostada con tomate", franja_fuente="desayuno", valoracion=3.0),
          bruta("abuela:m", "Batido de plátano", franja_fuente="merienda", valoracion=3.0)]
    ids = [r.id for r in preseleccionar(rs, 3)]
    assert {"abuela:d", "abuela:m"} <= set(ids) and len(ids) == 3 + 2
