import dataclasses

import pytest

from optidieta.alimentos import Alimento
from optidieta.recetas.modelo import Ingrediente, Receta, problemas, rango_por_defecto


def _a(bid, nombre, grupo, alergenos=()):
    return Alimento(bid, nombre, grupo, frozenset(alergenos), frozenset(), None)


ALIMENTOS = {
    189: _a(189, "Lenteja, seca, cruda", "legumbre"),
    1126: _a(1126, "Lenteja, en conserva", "legumbre"),
    2403: _a(2403, "Patata, cruda", "tuberculo"),
    2424: _a(2424, "Zanahoria, cruda", "verdura"),
    2543: _a(2543, "Aceite de oliva", "aceite_oliva"),
    866: _a(866, "Sal de mar", "condimento"),
}
KCAL = {189: 314.0, 1126: 90.0, 2403: 80.0, 2424: 40.0, 2543: 900.0, 866: 0.0}


def ing(texto, aid, g, papel="nucleo", g_min=None, g_max=None, grupo_equiv=""):
    lo, hi = (g * 0.9, g * 1.1) if g_min is None else (g_min, g_max)
    return Ingrediente(texto, aid, g, papel, lo, hi, grupo_equiv)


def lentejas(**kw) -> Receta:
    base = dict(
        id="t:lentejas", nombre="Lentejas guisadas", fuente="test", url="https://x", adaptada_de="",
        raciones=4, raciones_estimadas=False,
        ingredientes=(ing("320 g de lentejas", 189, 80), ing("600 g de patata", 2403, 150),
                      ing("2 zanahorias", 2424, 60, "ajustable", 45, 75),
                      ing("aceite", 2543, 10, "ajustable", 5, 15)),
        pasos=("Rehogar", "Cocer"), activo_min=20, total_min=60, tiempo_estimado=False, nevera_dias=4,
        congelable=True, franjas=frozenset({"comida", "cena"}))
    base.update(kw)
    return Receta(**base)


def test_receta_valida():
    assert problemas(lentejas(), ALIMENTOS, KCAL) == []


def test_alimento_inexistente():
    r = lentejas()
    r = dataclasses.replace(r, ingredientes=(*r.ingredientes, ing("chorizo", 999, 20)))
    ps = problemas(r, ALIMENTOS, KCAL)
    assert len(ps) == 1 and "999" in ps[0]


def test_nucleo_a_cero():
    r = lentejas()
    r = dataclasses.replace(r, ingredientes=(*r.ingredientes, ing("sal", 866, 0, g_min=0, g_max=0)))
    assert any("0 g" in p for p in problemas(r, ALIMENTOS, KCAL))


def test_energia_fuera_de_rango():
    r = lentejas(ingredientes=(ing("zanahoria", 2424, 150),))  # 60 kcal, 150 g
    ps = problemas(r, ALIMENTOS, KCAL)
    assert any("kcal" in p for p in ps)
    desayuno = lentejas(ingredientes=(ing("zanahoria", 2424, 150),), franjas=frozenset({"desayuno"}))
    assert problemas(desayuno, ALIMENTOS, KCAL) == []


def test_gramos_fuera_de_rango_y_papel_invalido():
    r = lentejas(ingredientes=(ing("aceite", 2543, 60),))  # 540 kcal en 60 g
    assert any("gramos" in p for p in problemas(r, ALIMENTOS, KCAL))
    r = lentejas()
    r = dataclasses.replace(r, ingredientes=(*r.ingredientes, ing("sal", 866, 1, "decorativo")))
    assert any("papel" in p for p in problemas(r, ALIMENTOS, KCAL))
    assert any("franja" in p for p in problemas(lentejas(franjas=frozenset({"brunch"})), ALIMENTOS, KCAL))


def test_rango_y_grupo_equiv():
    r = lentejas()
    r = dataclasses.replace(r, ingredientes=(*r.ingredientes, ing("sal", 866, 1, "opcional", 2, 3)))
    assert any("rango" in p for p in problemas(r, ALIMENTOS, KCAL))
    r = dataclasses.replace(lentejas(), ingredientes=(ing("lentejas", 189, 80, grupo_equiv="legumbre_seca"),
                                                      *lentejas().ingredientes[1:]))
    assert any("grupo_equiv" in p for p in problemas(r, ALIMENTOS, KCAL))


def test_sustituible_fuera_de_su_grupo():
    eq = {"legumbre_seca": frozenset({189})}
    ok = dataclasses.replace(lentejas(), ingredientes=(ing("lentejas", 189, 80, "sustituible",
                                                           grupo_equiv="legumbre_seca"), *lentejas().ingredientes[1:]))
    assert problemas(ok, ALIMENTOS, KCAL, eq) == []
    malo = dataclasses.replace(ok, ingredientes=(ing("lentejas", 1126, 80, "sustituible", grupo_equiv="legumbre_seca"),
                                                 *ok.ingredientes[1:]))
    assert any("legumbre_seca" in p for p in problemas(malo, ALIMENTOS, KCAL, eq))
    otro = dataclasses.replace(ok, ingredientes=(ing("lentejas", 189, 80, "sustituible", grupo_equiv="inventado"),
                                                 *ok.ingredientes[1:]))
    assert any("inventado" in p for p in problemas(otro, ALIMENTOS, KCAL, eq))


def test_rango_por_defecto():
    assert rango_por_defecto("ajustable", "otra_grasa", 10) == (5, 15)
    assert rango_por_defecto("ajustable", "aceite_oliva", 30) == (5, 30)  # incluye lo que dice la receta
    assert rango_por_defecto("ajustable", "verdura", 200) == pytest.approx((150, 250))
    assert rango_por_defecto("nucleo", "legumbre", 80) == pytest.approx((72, 88))
    assert rango_por_defecto("sustituible", "pescado", 100) == pytest.approx((90, 110))
    assert rango_por_defecto("opcional", "condimento", 2) == (0, 2)
    with pytest.raises(ValueError):
        rango_por_defecto("decorativo", "verdura", 1)


def test_tiempos():
    assert any("tiempo" in p for p in problemas(lentejas(activo_min=40, total_min=30), ALIMENTOS, KCAL))
    assert any("tiempo" in p for p in problemas(lentejas(activo_min=0, total_min=30), ALIMENTOS, KCAL))
    assert any("tiempo" in p for p in problemas(lentejas(activo_min=10, total_min=700), ALIMENTOS, KCAL))
    assert any("raciones" in p for p in problemas(lentejas(raciones=0), ALIMENTOS, KCAL))


def test_alimento_que_falta_se_nombra():
    r = lentejas()
    falta = Ingrediente("100 g de chorizo", 0, 25, "nucleo", 22.5, 27.5, falta="chorizo")
    ps = problemas(dataclasses.replace(r, ingredientes=(*r.ingredientes, falta)), ALIMENTOS, KCAL)
    assert ps == ["«100 g de chorizo»: falta el alimento «chorizo» en alimentos.csv"]


def test_rango_grasa_incluye_la_cantidad_de_la_receta():
    assert rango_por_defecto("ajustable", "aceite_oliva", 20) == (5, 20)
    assert rango_por_defecto("ajustable", "aceite_oliva", 3) == (3, 15)


def test_opcional_que_falta_no_bloquea():
    r = lentejas()
    menta = Ingrediente("hojas de menta", 0, 1, "opcional", 0, 1, falta="menta fresca")
    assert problemas(dataclasses.replace(r, ingredientes=(*r.ingredientes, menta)), ALIMENTOS, KCAL) == []


def test_primer_plato_ligero_es_valido():
    ensalada = lentejas(ingredientes=(ing("zanahoria", 2424, 150), ing("aceite", 2543, 10, "ajustable", 5, 15)))
    assert problemas(ensalada, ALIMENTOS, KCAL) == []  # 150 kcal… y con 5 g de aceite, 105
    ligera = lentejas(ingredientes=(ing("zanahoria", 2424, 150), ing("aceite", 2543, 5, "ajustable", 5, 15)))
    assert problemas(ligera, ALIMENTOS, KCAL) == []


def test_energia_segun_tipo_de_plato():
    ensalada = lentejas(ingredientes=(ing("zanahoria", 2424, 250),), tipo_plato="primero")  # 100 kcal
    assert problemas(ensalada, ALIMENTOS, KCAL) == []
    assert any("kcal" in p for p in problemas(dataclasses.replace(ensalada, tipo_plato="unico"), ALIMENTOS, KCAL))
    postre = lentejas(ingredientes=(ing("zanahoria", 2424, 150),), tipo_plato="postre")  # 60 kcal, 150 g
    assert problemas(postre, ALIMENTOS, KCAL) == []
    assert any("tipo de plato" in p for p in problemas(lentejas(tipo_plato="entrante"), ALIMENTOS, KCAL))


def test_ingrediente_menor_que_falta_no_bloquea():
    r = lentejas()
    vainilla = Ingrediente("1 cucharadita de esencia de vainilla", 0, 1.5, "nucleo", 1.35, 1.65,
                           falta="esencia de vainilla")
    assert problemas(dataclasses.replace(r, ingredientes=(*r.ingredientes, vainilla)), ALIMENTOS, KCAL) == []
    queso = Ingrediente("100 g de queso crema", 0, 25, "nucleo", 22.5, 27.5, falta="queso crema")
    assert problemas(dataclasses.replace(r, ingredientes=(*r.ingredientes, queso)), ALIMENTOS, KCAL)
