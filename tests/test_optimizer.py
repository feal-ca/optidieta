import pandas as pd
import pytest

from optidieta.nutrients import NUTRIENTS, col, known_col
from optidieta.optimizer import N_FOODS, compare, solve
from optidieta.targets import COSTE, PESO, Constraint


def food(fid, precio, vegano=True, vegetariano=True, **vals):
    row = {"id": fid, "nombre": f"F{fid}", "precio_100g": precio, "vegano": vegano, "vegetariano": vegetariano,
           "url": "", "fuente_etiqueta": "bedca"}
    for n in NUTRIENTS:
        v = vals.get(n.key)
        row[col(n.key)] = float("nan") if v is None else v
        row[known_col(n.key)] = v is not None
    return row


def C(key, mn=None, mx=None, **kw):
    return Constraint(key, key, "", mn, mx, **kw)


AB = pd.DataFrame([food("A", 0.10, proteina_g=10.0), food("B", 0.50, proteina_g=20.0)])


def test_cheapest_mix():
    s = solve(AB, [C("proteina_g", 30)])
    assert s.feasible
    assert [p.id for p in s.portions] == ["A"]
    assert s.portions[0].grams == pytest.approx(300)
    assert s.cost_day == pytest.approx(0.30)
    assert s.totals["proteina_g"].value == pytest.approx(30)


def test_respects_max_g():
    s = solve(AB, [C("proteina_g", 30)], max_g=200)
    g = {p.id: p.grams for p in s.portions}
    assert g["A"] == pytest.approx(200) and g["B"] == pytest.approx(50)


def test_exclusion():
    s = solve(AB, [C("proteina_g", 30)], excluded=frozenset({"A"}))
    assert [(p.id, round(p.grams)) for p in s.portions] == [("B", 150)]


def test_price_override():
    s = solve(AB, [C("proteina_g", 30)], price_overrides={"A": 5.0})
    assert [p.id for p in s.portions] == ["B"]


def test_diet_filter():
    df = pd.DataFrame([food("A", 0.10, vegano=False, proteina_g=10.0), food("B", 0.50, proteina_g=20.0)])
    s = solve(df, [C("proteina_g", 30)], diet="vegana")
    assert [p.id for p in s.portions] == ["B"]


def test_inactive_constraint_ignored():
    s = solve(AB, [C("proteina_g", 30, active=False)])
    assert s.feasible and s.portions == [] and s.cost_day == 0


def test_unknown_counts_zero_and_reports():
    df = pd.DataFrame([food("A", 0.10, proteina_g=10.0), food("B", 0.20, proteina_g=10.0, hierro_mg=5.0)])
    s = solve(df, [C("proteina_g", 30), C("hierro_mg", 1)], max_g=200)
    assert s.feasible
    assert s.totals["hierro_mg"].known_fraction == pytest.approx(100 / 300)
    s2 = solve(df, [C("proteina_g", 30), C("hierro_mg", mx=100)], max_g=200)
    assert "A" in {p.id for p in s2.portions}
    assert "hierro_mg" in s2.unverified_max


def test_known_fraction_partial():
    df = pd.DataFrame([food("A", 0.10, proteina_g=10.0, hierro_mg=1.0), food("B", 0.10, hierro_mg=1.0)])
    df.loc[1, known_col("proteina_g")] = False
    df.loc[1, col("proteina_g")] = float("nan")
    s = solve(df, [C("hierro_mg", 4)], max_g=200)
    assert s.totals["proteina_g"].known_fraction == pytest.approx(0.5)
    assert s.totals["hierro_mg"].known_fraction == pytest.approx(1.0)


def test_infeasible_names_blocking():
    df = pd.DataFrame([food("A", 0.10, proteina_g=10.0, vit_b12_ug=0.0)])
    s = solve(df, [C("proteina_g", 30), C("vit_b12_ug", 4)], diet="vegana")
    assert s.feasible is False
    assert s.blocking[0] == "vit_b12_ug"
    assert "proteina_g" not in s.blocking


def test_all_excluded_infeasible():
    s = solve(AB, [C("proteina_g", 30)], excluded=frozenset({"A", "B"}))
    assert s.feasible is False
    assert s.blocking == ["proteina_g"]


def test_pct_energy():
    df = pd.DataFrame([
        food("Pan", 0.10, energia_kcal=250.0, grasa_g=1.0, hidratos_g=50.0),
        food("Aceite", 0.50, energia_kcal=900.0, grasa_g=100.0, hidratos_g=0.0),
    ])
    s = solve(df, [C("energia_kcal", 2000, 2100), C("grasa_g", 0.20, 0.35, kind="pct_energia", kcal_por_g=9)],
              max_g=2000)
    assert s.feasible
    kcal, grasa = s.totals["energia_kcal"].value, s.totals["grasa_g"].value
    assert 9 * grasa >= 0.20 * kcal - 1e-6
    assert 9 * grasa <= 0.35 * kcal + 1e-6


def test_compare():
    a = solve(AB, [C("proteina_g", 30)])
    b = solve(AB, [C("proteina_g", 30)], excluded=frozenset({"A"}))
    d = compare(a, b)
    assert d.added == ["B"] and d.removed == ["A"]
    assert d.cost_delta == pytest.approx(0.75 - 0.30)


def test_blocking_scales_pct_rows_by_energy():
    # la grasa se queda a un 0,2 % E del mínimo; la B12 falta entera: la B12 es la causa principal
    df = pd.DataFrame([food("A", 0.10, energia_kcal=100.0, grasa_g=2.2, vit_b12_ug=0.0)])
    s = solve(df, [C("energia_kcal", 2000, 2100), C("grasa_g", 0.20, kind="pct_energia", kcal_por_g=9),
                   C("vit_b12_ug", 4)], max_g=3000)
    assert not s.feasible
    assert s.blocking[0] == "vit_b12_ug"


def _formats(price_a1, price_a2):
    a1, a2 = food("A1", price_a1, proteina_g=10.0), food("A2", price_a2, proteina_g=10.0)
    a1["nombre"] = a2["nombre"] = "Bebida de soja Hacendado"
    return pd.DataFrame([a1, a2, food("B", 0.50, proteina_g=20.0)])


def test_same_product_in_two_formats_shares_max_g():
    s = solve(_formats(0.10, 0.12), [C("proteina_g", 30)], max_g=200)
    g = {p.id: p.grams for p in s.portions}
    assert set(g) == {"A1", "B"}  # sin el segundo formato para saltarse el tope
    assert g["A1"] == pytest.approx(200) and g["B"] == pytest.approx(50)


def test_format_choice_follows_price_overrides_and_vetoes():
    df = _formats(0.10, 0.12)
    assert [p.id for p in solve(df, [C("proteina_g", 10)], price_overrides={"A1": 0.20}).portions] == ["A2"]
    assert [p.id for p in solve(df, [C("proteina_g", 10)], excluded=frozenset({"A1"})).portions] == ["A2"]


def test_same_bedca_food_counts_as_one():
    h1, h2 = food("H1", 0.10, proteina_g=12.5), food("H2", 0.12, proteina_g=12.5)
    h1["nombre"], h2["nombre"] = "Huevos", "Huevos medianos M"
    h1["bedca_nombre"] = h2["bedca_nombre"] = "Huevo de gallina"
    s = solve(pd.DataFrame([h1, h2, food("B", 0.50, proteina_g=20.0)]), [C("proteina_g", 30)], max_g=200)
    assert {p.id for p in s.portions} == {"H1", "B"}


# ---------- objetivo y topes ----------
# A: barato y poco denso; B: caro y denso (proteína por gramo)
def test_objective_weight_picks_dense_food():
    s = solve(AB, [C("proteina_g", 30)], objective="peso")
    assert [(p.id, round(p.grams)) for p in s.portions] == [("B", 150)]
    assert s.grams_day == pytest.approx(150)
    assert s.cost_day == pytest.approx(0.75)


def test_totals_include_cost_and_weight():
    s = solve(AB, [C("proteina_g", 30)])
    assert s.totals[COSTE].value == pytest.approx(0.30)
    assert s.totals[PESO].value == pytest.approx(300)
    assert s.grams_day == pytest.approx(300)


def test_cost_cap_with_weight_objective():
    # 0,1a + 0,2b ≥ 30 y 0,001a + 0,005b ≤ 0,6  →  a = b = 100
    s = solve(AB, [C("proteina_g", 30), C(COSTE, mx=0.6)], objective="peso")
    g = {p.id: p.grams for p in s.portions}
    assert g["A"] == pytest.approx(100) and g["B"] == pytest.approx(100)


def test_weight_cap_with_price_objective():
    s = solve(AB, [C("proteina_g", 30), C(PESO, mx=200)])
    g = {p.id: p.grams for p in s.portions}
    assert g["A"] == pytest.approx(100) and g["B"] == pytest.approx(100)
    assert s.cost_day == pytest.approx(0.60)


def test_inactive_cap_ignored():
    s = solve(AB, [C("proteina_g", 30), C(PESO, mx=10, active=False)])
    assert s.feasible and s.grams_day == pytest.approx(300)


def test_cap_reported_as_blocking():
    s = solve(AB, [C("proteina_g", 30), C(PESO, mx=50)])
    assert not s.feasible and PESO in s.blocking


# P solo proteína, V solo vitamina C (baratos); PV las dos cosas (caro)
PV = pd.DataFrame([food("P", 0.10, proteina_g=10.0), food("V", 0.10, vit_c_mg=10.0),
                   food("PV", 1.00, proteina_g=10.0, vit_c_mg=10.0)])
NEEDS = [C("proteina_g", 30), C("vit_c_mg", 30)]


def test_objective_fewest_foods():
    s = solve(PV, NEEDS, objective="alimentos")
    assert [(p.id, round(p.grams)) for p in s.portions] == [("PV", 300)]


def test_fewest_foods_breaks_ties_by_price():
    df = pd.DataFrame([food("X", 0.50, proteina_g=10.0), food("Y", 0.20, proteina_g=10.0)])
    s = solve(df, [C("proteina_g", 30)], objective="alimentos")
    assert [p.id for p in s.portions] == ["Y"]


def test_max_foods_with_price_objective():
    assert {p.id for p in solve(PV, NEEDS).portions} == {"P", "V"}
    s = solve(PV, NEEDS, max_foods=1)
    assert [p.id for p in s.portions] == ["PV"]


def test_max_foods_blocking():
    s = solve(PV, NEEDS, excluded=frozenset({"PV"}), max_foods=1)
    assert not s.feasible and s.blocking == [N_FOODS]


def test_compare_reports_weight_delta():
    a, b = solve(AB, [C("proteina_g", 30)]), solve(AB, [C("proteina_g", 30)], objective="peso")
    assert compare(a, b).grams_delta == pytest.approx(-150)
