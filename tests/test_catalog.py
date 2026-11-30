import math

import pandas as pd

from helpers import product
from optidieta.catalog import build_catalog
from optidieta.nutrients import NUTRIENTS, col, known_col


def bedca_row(bid, **vals):
    row = {"bedca_id": bid, "bedca_nombre": f"B{bid}", "porcion_comestible": 1.0}
    for n in NUTRIENTS:
        v = vals.get(n.key)
        row[col(n.key)] = float("nan") if v is None else v
        row[known_col(n.key)] = v is not None
    return row


BEDCA = pd.DataFrame([bedca_row(1, proteina_g=12.0, hierro_mg=3.0, energia_kcal=300.0, hidratos_g=50.0, grasa_g=2.0)])


def mrow(mid, rev="sí", excl="no", g=None, veg="", vegan=""):
    return {"mercadona_id": mid, "nombre": "x", "bedca_id": 1, "bedca_nombre": "B1", "confianza": 90,
            "revisado": rev, "excluir": excl, "porcion_comestible": 1.0, "g_por_unidad": g,
            "vegetariano": veg, "vegano": vegan}


def build(products, rows, labels=None):
    return build_catalog(products, BEDCA, pd.DataFrame(rows), labels or {})


def test_build_skips_unreviewed_and_excluded():
    ps = [product(id="1"), product(id="2"), product(id="3")]
    cat, rep = build(ps, [mrow("1"), mrow("2", rev="no"), mrow("3", excl="sí")])
    assert list(cat.id) == ["1"]
    assert rep.incluidos == 1
    assert rep.sin_revisar == 1
    assert cat.precio_100g[0] == 0.1


def test_build_reports_vanished_product():
    cat, rep = build([product(id="1")], [mrow("1"), mrow("9")])
    assert rep.desaparecidos == ["9"]
    assert "9" not in set(cat.id)


def test_build_reports_no_price():
    cat, rep = build([product(id="1", formato_ref="ud")], [mrow("1")])
    assert rep.sin_precio == ["1"]
    assert cat.empty


def test_mapping_overrides_diet_flags():
    ps = [product(id="1", nombre="Lentejas")]
    cat, _ = build(ps, [mrow("1", veg="no", vegan="no")])
    assert not cat.vegetariano[0] and not cat.vegano[0]
    cat, _ = build(ps, [mrow("1")])
    assert cat.vegetariano[0] and cat.vegano[0]


def test_label_overrides_bedca_macros():
    labels = {"1": {"proteina_g": 13.0, "energia_kcal": 300.0, "hidratos_g": 55.0, "grasa_g": 2.0, "azucares_g": 1.0}}
    cat, rep = build([product(id="1")], [mrow("1")], labels)
    assert cat.n_proteina_g[0] == 13.0
    assert cat.fuente_etiqueta[0] == "off"
    assert cat.n_hierro_mg[0] == 3.0
    assert cat.k_azucares_g[0]
    assert rep.con_etiqueta == 1


def test_implausible_label_ignored():
    labels = {"1": {"proteina_g": 13.0, "energia_kcal": 50.0, "hidratos_g": 55.0, "grasa_g": 2.0}}
    cat, rep = build([product(id="1")], [mrow("1")], labels)
    assert cat.n_proteina_g[0] == 12.0
    assert cat.fuente_etiqueta[0] == "bedca"
    assert rep.etiqueta_descartada == ["1"]


def test_sugar_unknown_without_label():
    cat, _ = build([product(id="1")], [mrow("1")])
    assert not cat.k_azucares_g[0]
    assert math.isnan(cat.n_azucares_g[0])


def test_duplicate_mapping_rows_deduped():
    cat, rep = build([product(id="1")], [mrow("1"), mrow("1")])
    assert list(cat.id) == ["1"]
    assert rep.duplicados == ["1"]


def test_label_far_from_bedca_ignored():
    # etiqueta coherente consigo misma pero de otro producto (612 kcal frente a 300 → no; 1000 frente a 300 → sí)
    labels = {"1": {"energia_kcal": 1000.0, "proteina_g": 20.0, "hidratos_g": 14.0, "grasa_g": 100.0}}
    cat, rep = build([product(id="1")], [mrow("1")], labels)
    assert cat.fuente_etiqueta[0] == "bedca"
    assert rep.etiqueta_descartada == ["1"]


def test_light_label_kept():
    labels = {"1": {"energia_kcal": 110.0, "proteina_g": 12.0, "hidratos_g": 14.0, "grasa_g": 0.5}}
    cat, _ = build([product(id="1")], [mrow("1")], labels)
    assert cat.fuente_etiqueta[0] == "off"



def test_mercadona_label_wins_and_brings_micros():
    merca = {"energia_kcal": 310.0, "proteina_g": 20.0, "hidratos_g": 50.0, "grasa_g": 2.0, "vit_b12_ug": 1.5}
    off = {"energia_kcal": 290.0, "proteina_g": 15.0, "hidratos_g": 50.0, "grasa_g": 2.0}
    cat, rep = build_catalog([product(id="1")], BEDCA, pd.DataFrame([mrow("1")]), {"1": off}, {"1": merca})
    assert cat.fuente_etiqueta[0] == "mercadona"
    assert cat[col("proteina_g")][0] == 20.0
    assert cat[col("vit_b12_ug")][0] == 1.5 and cat[known_col("vit_b12_ug")][0]
    assert cat[col("hierro_mg")][0] == 3.0  # lo que la etiqueta no dice sigue siendo BEDCA
    assert rep.con_etiqueta_mercadona == 1 and rep.con_etiqueta == 0


def test_implausible_mercadona_label_falls_back_to_off():
    bad = {"energia_kcal": 900.0, "proteina_g": 1.0, "hidratos_g": 1.0, "grasa_g": 1.0}
    off = {"energia_kcal": 290.0, "proteina_g": 15.0, "hidratos_g": 50.0, "grasa_g": 2.0}
    cat, rep = build_catalog([product(id="1")], BEDCA, pd.DataFrame([mrow("1")]), {"1": off}, {"1": bad})
    assert cat.fuente_etiqueta[0] == "off" and rep.etiqueta_descartada == []


def test_mercadona_label_far_from_bedca_is_kept_and_reported():
    lab = {"energia_kcal": 80.0, "proteina_g": 6.0, "hidratos_g": 12.0, "grasa_g": 0.5}  # BEDCA dice 300 kcal
    cat, rep = build_catalog([product(id="1")], BEDCA, pd.DataFrame([mrow("1")]), {"1": lab}, {"1": lab})
    assert cat.fuente_etiqueta[0] == "mercadona" and rep.revisar_emparejamiento == ["1"]


def test_missing_nutrient_taken_from_same_name_bedca_entry():
    b = pd.DataFrame([bedca_row(1, proteina_g=20.0, energia_kcal=150.0, hidratos_g=0.0, grasa_g=8.0),
                      bedca_row(2, epa_dha_mg=900.0)])
    b.loc[1, "bedca_nombre"] = "B1"  # mismo alimento con otro id
    cat, _ = build_catalog([product(id="1")], b, pd.DataFrame([mrow("1", veg="no", vegan="no")]), {})
    assert cat[col("epa_dha_mg")][0] == 900.0 and cat[known_col("epa_dha_mg")][0]


def test_canned_sardine_epa_from_raw_but_not_tuna():
    b = pd.DataFrame([bedca_row(1, proteina_g=24.0, energia_kcal=220.0, hidratos_g=0.0, grasa_g=14.0),
                      bedca_row(2, epa_dha_mg=930.0), bedca_row(3, proteina_g=25.0, energia_kcal=200.0,
                                                                hidratos_g=0.0, grasa_g=12.0),
                      bedca_row(4, epa_dha_mg=749.0)])
    b["bedca_nombre"] = ["Sardina, enlatada, en aceite, escurrida", "Sardina", "Atún en aceite de oliva isabel",
                         "Atún, crudo"]
    m = pd.DataFrame([dict(mrow("1", veg="no", vegan="no"), bedca_id=1),
                      dict(mrow("2", veg="no", vegan="no"), bedca_id=3)])
    cat, _ = build_catalog([product(id="1"), product(id="2")], b, m, {})
    s, t = cat.set_index("id").loc["1"], cat.set_index("id").loc["2"]
    assert s[col("epa_dha_mg")] == 930.0 and "epa_dha_mg" in s["estimados"]
    assert not t[known_col("epa_dha_mg")]


# --- contrato nuevo: envases, alérgenos, grupos, conservación, procedencia ---

from optidieta.alimentos import Alimento  # noqa: E402
from optidieta.catalog_schema import validate_catalog  # noqa: E402
from optidieta.nutrients import source_col  # noqa: E402

ARROZ = Alimento(1, "B1", "cereal_refinado", frozenset(), frozenset({"arsenico_arroz"}), 10)
MERLUZA = Alimento(1, "B1", "pescado", frozenset({"pescado"}), frozenset(), None)
TABLA = {120: ("seco", 365), 31: ("fresco", 2)}


def build_nuevo(p, alimentos=None, usda=None, merca=None, un_ingrediente=frozenset({31})):
    return build_catalog([p], BEDCA, pd.DataFrame([mrow(p.id)]), {}, merca or {}, alimentos={1: ARROZ}
                         if alimentos is None else alimentos, usda=usda, conservacion_tabla=TABLA,
                         un_ingrediente=set(un_ingrediente), precio_fecha="2026-11-30T10:00")


def test_envase_y_conservacion():
    p = product(id="1", subcategoria_id=120, precio_envase=0.85, envase_cantidad=0.5, envase_formato="kg")
    cat, _ = build_nuevo(p)
    r = cat.iloc[0]
    assert r["envase_g"] == 500.0 and r["envase_precio"] == 0.85
    assert r["conservacion"] == "seco" and r["vida_util_dias"] == 365
    assert r["grupo"] == "cereal_refinado" and r["contaminantes"] == "arsenico_arroz"
    assert r["tienda"] == "mercadona" and r["alimento_id"] == 1 and r["precio_fecha"] == "2026-11-30T10:00"


def test_sin_envase_se_informa():
    p = product(id="1", subcategoria_id=29, formato_ref="kg", envase_cantidad=1.0, envase_formato="ud")
    cat, rep = build_nuevo(p)
    assert math.isnan(cat.iloc[0]["envase_g"])
    assert "1" in rep.sin_envase


def test_compuesto_sin_alergenos():
    p = product(id="1", subcategoria_id=117, ingredientes="", alergenos="")
    cat, rep = build_nuevo(p)
    r = cat.iloc[0]
    assert r["alergenos_desconocidos"] and not r["sin_gluten"] and not r["sin_lactosa"]
    assert "1" in rep.alergenos_desconocidos


def test_un_ingrediente_hereda():
    p = product(id="1", subcategoria_id=31, nombre="Merluza", ingredientes="", alergenos="")
    cat, rep = build_nuevo(p, alimentos={1: MERLUZA})
    r = cat.iloc[0]
    assert r["alergenos"] == "pescado" and not r["alergenos_desconocidos"]
    assert r["sin_gluten"] and r["sin_lactosa"]
    assert rep.alergenos_desconocidos == []


def test_declarado_con_trazas():
    p = product(id="1", subcategoria_id=120, ingredientes="Sémola de trigo. Puede contener trazas de leche.",
                alergenos="Contiene gluten.")
    r = build_nuevo(p)[0].iloc[0]
    assert r["alergenos"] == "gluten" and r["trazas"] == "leche"
    assert not r["sin_gluten"] and r["sin_lactosa"]


def test_sin_grupo():
    p = product(id="1", subcategoria_id=120)
    cat, rep = build_nuevo(p, alimentos={})
    assert cat.iloc[0]["grupo"] == "sin_grupo" and "1" in rep.sin_grupo


def test_usda_rellena_solo_desconocidos():
    usda = pd.DataFrame({"descripcion": ["Rice"], col("vit_k_ug"): [5.0], col("colina_mg"): [float("nan")],
                         col("ala_g"): [0.1], col("la_g"): [0.2]}, index=pd.Index([10], name="fdc_id"))
    p = product(id="1", subcategoria_id=120)
    cat, rep = build_nuevo(p, usda=usda)
    r = cat.iloc[0]
    assert r[col("vit_k_ug")] == 5.0 and r[source_col("vit_k_ug")] == "usda" and rep.con_usda == 1
    assert not r[known_col("colina_mg")] and r[source_col("colina_mg")] == ""
    lab = {"energia_kcal": 300.0, "proteina_g": 12.0, "grasa_g": 2.0, "hidratos_g": 50.0, "vit_k_ug": 9.0}
    r2 = build_nuevo(p, usda=usda, merca={"1": lab})[0].iloc[0]
    assert r2[col("vit_k_ug")] == 9.0 and r2[source_col("vit_k_ug")] == "mercadona"


def test_procedencia():
    b = pd.DataFrame([bedca_row(1, proteina_g=20.0, energia_kcal=150.0, hidratos_g=0.0, grasa_g=8.0),
                      bedca_row(2, hierro_mg=2.0)])
    b.loc[1, "bedca_nombre"] = "B1"
    cat, _ = build_catalog([product(id="1", subcategoria_id=120)], b, pd.DataFrame([mrow("1")]), {},
                           alimentos={1: ARROZ}, conservacion_tabla=TABLA)
    r = cat.iloc[0]
    assert r[source_col("proteina_g")] == "bedca"
    assert r[source_col("hierro_mg")] == "bedca_mismo_nombre"
    assert r[source_col("vit_c_mg")] == "" and not r[known_col("vit_c_mg")]
    assert r[source_col("grasa_sat_g")] in ("estimado", "")
    assert (r[source_col("grasa_sat_g")] == "estimado") == ("grasa_sat_g" in r["estimados"])


def test_catalogo_valido():
    p = product(id="1", subcategoria_id=120, envase_cantidad=0.5, envase_formato="kg")
    assert validate_catalog(build_nuevo(p)[0]) == []


def test_declarado_sin_categoria_hereda_del_alimento():
    p = product(id="1", subcategoria_id=122, nombre="Atún claro", ingredientes="Atún claro, aceite de oliva y sal.")
    assert "pescado" in build_nuevo(p, alimentos={1: MERLUZA})[0].iloc[0]["alergenos"].split(",")


def test_un_ingrediente_sin_alimento_es_desconocido():
    p = product(id="1", subcategoria_id=31, nombre="Rape", ingredientes="", alergenos="")
    r = build_nuevo(p, alimentos={})[0].iloc[0]
    assert r["alergenos_desconocidos"] and not r["sin_gluten"]


def test_x99_en_un_ingrediente_hereda():
    p = product(id="1", subcategoria_id=31, nombre="Merluza", ingredientes="", alergenos="x99.")
    r = build_nuevo(p, alimentos={1: MERLUZA})[0].iloc[0]
    assert r["alergenos"] == "pescado" and not r["alergenos_desconocidos"]
