import dataclasses
import json

import pandas as pd

from optidieta.alimentos import Alimento
from optidieta.recetas.fuentes import RecetaBruta
from optidieta.recetas.modelo import Ingrediente, Receta
from optidieta.recetas.recetario import alimentos_que_faltan, cobertura, compilar, muestra


def _a(bid, nombre, grupo, alergenos=()):
    return Alimento(bid, nombre, grupo, frozenset(alergenos), frozenset(), None)


ALIMENTOS = {a.bedca_id: a for a in [
    _a(189, "Lenteja, seca, cruda", "legumbre"), _a(1126, "Lenteja, en conserva", "legumbre"),
    _a(2403, "Patata, cruda", "tuberculo"), _a(2543, "Aceite de oliva", "aceite_oliva"),
    _a(866, "Sal de mar", "condimento"), _a(2421, "Tomate", "verdura"),
    _a(2160, "Pan blanco, de barra", "cereal_refinado", ["gluten"]), _a(2231, "Manzana", "fruta"),
]}
KCAL = {189: 314.0, 1126: 90.0, 2403: 80.0, 2543: 900.0, 866: 0.0, 2421: 20.0, 2160: 260.0, 2231: 52.0}
EQ = {"legumbre_seca": frozenset({189})}
AMPLIA = {2421: frozenset({5, 6, 7, 8, 9}), 2231: frozenset({1, 2, 3, 4, 9, 10, 11, 12})}
ESTRICTA = {2421: frozenset({6, 7, 8}), 2231: frozenset({1, 2, 3, 10, 11, 12})}


def ing(aid, g, papel="nucleo", grupo_equiv="", falta="", lo=None, hi=None):
    lo = g * 0.9 if lo is None else lo
    hi = g * 1.1 if hi is None else hi
    return Ingrediente(ALIMENTOS[aid].bedca_nombre if aid in ALIMENTOS else falta, aid, g, papel, lo, hi,
                       grupo_equiv, False, falta)


def lentejas(id_="t:lentejas", **kw):
    base = dict(id=id_, nombre="Lentejas", fuente="t", url="https://x", adaptada_de="", raciones=4,
                raciones_estimadas=False,
                ingredientes=(ing(189, 80), ing(2403, 150), ing(2543, 10, "ajustable", lo=5, hi=15)),
                pasos=("Cocer",), activo_min=20, total_min=60, tiempo_estimado=False, nevera_dias=4,
                congelable=True, franjas=frozenset({"comida", "cena"}))
    base.update(kw)
    return Receta(**base)


def distinta(id_, base=None, **kw):
    """Receta con nombre propio que no se parece al de las demás (para que compilar no la tome por duplicada)."""
    import hashlib
    nombre = hashlib.sha1(id_.encode()).hexdigest()[:12]
    return (base or lentejas)(id_, nombre=nombre, **kw)


def tostada(id_="t:tostada", **kw):
    base = dict(ingredientes=(ing(2160, 60), ing(2421, 50), ing(2543, 10, "ajustable", lo=5, hi=15)),
                franjas=frozenset({"desayuno", "merienda"}), nombre="Tostada con tomate", activo_min=5,
                total_min=5)
    base.update(kw)
    return lentejas(id_, **base)


def comp(rs):
    return compilar(rs, ALIMENTOS, KCAL, AMPLIA, ESTRICTA, EQ)


def test_compilar_separa_validas_y_revision():
    mala = lentejas("t:mala", ingredientes=(*lentejas().ingredientes, ing(0, 30, falta="chorizo")))
    rec, ings, rev = comp([lentejas(), mala])
    assert list(rec.id) == ["t:lentejas"] and list(rev.receta_id) == ["t:mala"]
    assert "chorizo" in rev.problemas.iloc[0] and rev.faltan.iloc[0] == "chorizo"
    fila = rec.iloc[0]
    assert set(fila.dietas) == {"vegetariana", "vegana", "sin_gluten", "sin_lactosa"}
    assert list(fila.meses_amplia) == list(range(1, 13)) and 450 < fila.kcal_racion < 500
    assert list(ings.columns) == ["receta_id", "orden", "texto", "alimento_id", "g_racion", "g_min", "g_max",
                                  "papel", "grupo_equiv", "g_estimado"]
    assert list(ings.receta_id) == ["t:lentejas"] * 3 and list(ings.orden) == [0, 1, 2]


def test_compilar_temporada_dos_niveles():
    rec, _, _ = comp([tostada()])
    assert list(rec.iloc[0].meses_amplia) == [5, 6, 7, 8, 9] and list(rec.iloc[0].meses_estricta) == [6, 7, 8]
    assert "sin_gluten" not in set(rec.iloc[0].dietas)


def test_alimentos_que_faltan():
    rs = [lentejas(f"t:{k}", ingredientes=(*lentejas().ingredientes, ing(0, 20, falta=f)))
          for k, f in enumerate(["chorizo", "Chorizo", "nata"])]
    _, _, rev = comp(rs)
    f = alimentos_que_faltan(rev)
    assert list(f.alimento) == ["chorizo", "nata"] and list(f.recetas) == [2, 1]


def test_cobertura():
    rs = [distinta(f"t:l{k}") for k in range(40)] + [distinta(f"t:t{k}", tostada) for k in range(10)]
    c = cobertura(comp(rs)[0])
    assert len(c) == 5 * 4 * 2
    fila = c.set_index(["dieta", "estacion", "tipo"])
    assert fila.loc[("vegana", "invierno", "comida_cena"), "recetas"] == 40
    assert fila.loc[("vegana", "invierno", "comida_cena"), "ok"]
    assert fila.loc[("omnivora", "verano", "desayuno_merienda"), "recetas"] == 10  # tomate estricto: 6–8
    assert not fila.loc[("omnivora", "invierno", "desayuno_merienda"), "ok"]  # sin tomate en invierno
    assert not fila.loc[("sin_gluten", "verano", "desayuno_merienda"), "ok"]  # pan


def test_sin_raciones_estimadas():  # Review Focus 2
    rec, _, rev = comp([lentejas(raciones_estimadas=True)])
    assert rev.empty and bool(rec.iloc[0].raciones_estimadas)
    _, _, rev = comp([lentejas(raciones_estimadas=True, ingredientes=(ing(189, 320), ing(2403, 600)))])
    assert "energía" in rev.problemas.iloc[0]  # gramos de la receta entera tomados como ración


def test_ingrediente_al_gusto():  # Review Focus 3
    r = lentejas(ingredientes=(*lentejas().ingredientes, ing(866, 1, "opcional", lo=0, hi=1)))
    rec, _, rev = comp([r])
    assert rev.empty and len(rec) == 1
    cero = lentejas(ingredientes=(*lentejas().ingredientes, ing(866, 0, "nucleo", lo=0, hi=0)))
    assert "núcleo con 0 g" in comp([cero])[2].problemas.iloc[0]


def test_alimento_de_otro_estado():  # Review Focus 1
    conserva = lentejas(ingredientes=(ing(1126, 80, "sustituible", "legumbre_seca"), *lentejas().ingredientes[1:]))
    _, _, rev = comp([conserva])
    assert "legumbre_seca" in rev.problemas.iloc[0]
    solo_conserva = lentejas(ingredientes=(ing(1126, 80), ing(2421, 30)))  # 78 kcal por ración
    assert "energía" in comp([solo_conserva])[2].problemas.iloc[0]


def test_muestra():
    rec, ings, _ = comp([distinta(f"t:{k}") for k in range(5)])
    orig = {f"t:{k}": RecetaBruta(f"t:{k}", "t", "https://x", "", "Llenties", 4, ("320 g de llenties",),
                                  ("Coeu-les",), None, "comida", None) for k in range(5)}
    csv, html = muestra(rec, ings, orig, 3, seed=0)
    assert len(csv) == 3 and list(csv.columns[-2:]) == ["correcto", "nota"]
    assert "320 g de llenties" in html and "Lenteja, seca, cruda" in html and html.count("<section") == 3
    assert muestra(rec, ings, orig, 3, seed=0)[0].equals(csv)
    assert dataclasses.is_dataclass(lentejas())
    assert isinstance(csv, pd.DataFrame)


def test_opcional_que_falta_se_omite():
    r = lentejas(ingredientes=(*lentejas().ingredientes, ing(0, 1, "opcional", falta="menta fresca", lo=0, hi=1)))
    rec, ings, rev = comp([r])
    assert rev.empty and list(rec.omitidos) == ["menta fresca"]
    assert 0 not in set(ings.alimento_id) and len(ings) == 3
    assert "vegana" in set(rec.iloc[0].dietas)


def test_normalizar_todas_para_tras_fallos_seguidos():
    import pytest

    from optidieta.recetas.recetario import normalizar_todas

    def falla(b):
        raise RuntimeError("claude salió con 1")

    with pytest.raises(RuntimeError, match="seguidos"):
        normalizar_todas(list(range(100)), falla, workers=1, max_fallos_seguidos=5)

    def mezcla(b):
        if b % 3 == 0:
            raise RuntimeError("fallo suelto")
        return None if b % 3 == 1 else lentejas(f"t:{b}")

    rs, no_receta, fallos = normalizar_todas(list(range(30)), mezcla, workers=2, max_fallos_seguidos=5)
    assert (len(rs), no_receta, fallos) == (10, 10, 10)


def test_compilar_lleva_tipo_de_plato():
    rec, _, _ = comp([lentejas(tipo_plato="unico")])
    assert list(rec.tipo_plato) == ["unico"]


def test_ingrediente_menor_que_falta_se_omite():
    r = lentejas(ingredientes=(*lentejas().ingredientes, ing(0, 2, "nucleo", falta="bicarbonato", lo=1.8, hi=2.2)))
    rec, ings, rev = comp([r])
    assert rev.empty and list(rec.omitidos) == ["bicarbonato"] and 0 not in set(ings.alimento_id)


def test_muestra_redondea_rangos():
    r = lentejas(ingredientes=(ing(189, 56.25, lo=50.625, hi=61.875), *lentejas().ingredientes[1:]))
    rec, ings, _ = comp([r])
    _, html = muestra(rec, ings, {}, 1, seed=0)
    assert "50.6–61.9" in html and "50.625" not in html


def test_dietas_sin_comprobar_si_hay_omitidos():
    r = lentejas(ingredientes=(*lentejas().ingredientes, ing(0, 2, "nucleo", falta="salsa inglesa", lo=1.8, hi=2.2)))
    rec, _, _ = comp([r, distinta("t:limpia")])
    fila = rec.set_index("id")
    assert "sin_gluten" in set(fila.loc["t:lentejas", "dietas"])
    assert set(fila.loc["t:lentejas", "dietas_sin_comprobar"]) == set(fila.loc["t:lentejas", "dietas"])
    assert list(fila.loc["t:limpia", "dietas_sin_comprobar"]) == []


def test_cobertura_estricta_solo_cuenta_dietas_comprobadas():
    omit = ing(0, 2, "nucleo", falta="salsa inglesa", lo=1.8, hi=2.2)
    rs = [distinta(f"t:l{k}", ingredientes=(*lentejas().ingredientes, omit)) for k in range(40)]
    c = cobertura(comp(rs)[0]).set_index(["dieta", "estacion", "tipo"])
    assert c.loc[("vegana", "invierno", "comida_cena"), "recetas"] == 0
    assert c.loc[("sin_lactosa", "invierno", "comida_cena"), "recetas"] == 40  # adaptable: cuentan las dos
    assert c.loc[("omnivora", "invierno", "comida_cena"), "recetas"] == 40


# ---- revisión final: dietas con omitidos y opcionales, a través de compilar ----

def _dietas_y_quitar(*extra):
    rec, _, rev = comp([lentejas(ingredientes=(*lentejas().ingredientes, *extra))])
    assert rev.empty, rev.problemas.tolist()
    fila = rec.iloc[0]
    return set(fila.dietas), json.loads(fila.quitar_para)


def test_omitido_menor_de_origen_animal_quita_la_dieta():  # gelatina de 2 g en el núcleo
    d, _ = _dietas_y_quitar(ing(0, 2, "nucleo", falta="gelatina sin sabor", lo=1.8, hi=2.2))
    assert "vegana" not in d and "vegetariana" not in d and "sin_gluten" in d


def test_omitido_menor_con_gluten_o_lactosa():
    d, _ = _dietas_y_quitar(ing(0, 2, "nucleo", falta="cerveza", lo=1.8, hi=2.2))
    assert "sin_gluten" not in d and "vegana" in d
    d, _ = _dietas_y_quitar(ing(0, 2.5, "nucleo", falta="queso untable", lo=2.2, hi=2.8))
    assert "sin_lactosa" not in d and "vegana" not in d and "vegetariana" in d


def test_opcionales_que_hay_que_quitar_por_dieta():
    d, q = _dietas_y_quitar(ing(0, 25, "opcional", falta="morcilla", lo=0, hi=25),
                            ing(2160, 10, "opcional", lo=0, hi=10))
    assert {"vegana", "vegetariana", "sin_gluten"} <= d
    assert q["vegana"] == ["morcilla"] and q["vegetariana"] == ["morcilla"]
    assert q["sin_gluten"] == ["Pan blanco, de barra"]


def test_regex_nombres():
    from optidieta.recetas.derivar import _cumple_omitido
    for n in ("morcilla", "salsa inglesa", "panceta", "surimi", "fumet de pescado", "pernil"):
        assert not _cumple_omitido(n, "vegetariana"), n
    for n in ("clara de huevo", "mayonesa", "alioli", "ghee", "chocolate con leche"):
        assert not _cumple_omitido(n, "vegana") and _cumple_omitido(n, "vegetariana"), n
    assert _cumple_omitido("leche de coco", "vegana") and _cumple_omitido("leche de coco", "sin_lactosa")
    assert _cumple_omitido("harina de maíz", "sin_gluten") and not _cumple_omitido("pan rallado", "sin_gluten")
    assert _cumple_omitido("caldo vegetal", "vegana") and _cumple_omitido("esencia de vainilla", "vegana")


def test_compilar_quita_duplicados_entre_fuentes():
    a = lentejas("aspcat:bunyols-carabasso-alfabrega", nombre="Buñuelos de calabacín y albahaca", fuente="canalsalut")
    b = lentejas("facils:bunyols-de-carbasso-i-alfabrega", nombre="Buñuelos de calabacín y albahaca",
                 fuente="receptari:facils")
    c = lentejas("abuela:9519", nombre="Buñuelos de calabacin con albahaca", fuente="abuela")
    d = lentejas("abuela:1", nombre="Lentejas con chorizo", fuente="abuela")
    rec, _, rev = comp([c, b, a, d])
    assert sorted(rec.id) == ["abuela:1", "aspcat:bunyols-carabasso-alfabrega"]
    assert set(rev.receta_id) == {"facils:bunyols-de-carbasso-i-alfabrega", "abuela:9519"}
    assert all("duplicada de aspcat:bunyols-carabasso-alfabrega" in p for p in rev.problemas)


def test_cobertura_cuenta_por_tipo_de_plato():
    rs = ([distinta(f"t:u{k}", tipo_plato="unico") for k in range(3)]
          + [distinta(f"t:s{k}", tipo_plato="segundo") for k in range(2)]
          + [distinta(f"t:p{k}", tipo_plato="primero") for k in range(4)]
          + [distinta(f"t:g{k}", tipo_plato="guarnicion",
                      ingredientes=(ing(2403, 150), ing(2543, 5, "ajustable", lo=5, hi=15))) for k in range(5)]
          + [distinta(f"t:d{k}", tostada, tipo_plato="desayuno") for k in range(2)]
          + [distinta(f"t:x{k}", tostada, tipo_plato="postre") for k in range(6)])
    c = cobertura(comp(rs)[0]).set_index(["dieta", "estacion", "tipo"])
    assert c.loc[("omnivora", "verano", "comida_cena"), "recetas"] == 5  # únicos y segundos
    assert c.loc[("omnivora", "verano", "desayuno_merienda"), "recetas"] == 2  # sin los postres


def test_cobertura_vegana_cuenta_primeros_con_proteina():
    legumbre = [distinta(f"t:p{k}", tipo_plato="primero") for k in range(3)]  # lentejas en el núcleo
    ensalada = [distinta(f"t:e{k}", tipo_plato="primero",
                         ingredientes=(ing(2421, 200), ing(2403, 100), ing(2543, 10, "ajustable", lo=5, hi=15)))
                for k in range(4)]
    rec, _, _ = comp(legumbre + ensalada)
    assert sorted(rec.proteina_vegetal) == [False] * 4 + [True] * 3
    c = cobertura(rec).set_index(["dieta", "estacion", "tipo"])
    assert c.loc[("vegana", "otono", "comida_cena"), "recetas"] == 3  # dos primeros, uno con proteína
    assert c.loc[("omnivora", "otono", "comida_cena"), "recetas"] == 0
