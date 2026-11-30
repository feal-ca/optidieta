from pathlib import Path

import pytest

from optidieta.alimentos import Alimento, load_alimentos
from optidieta.recetas.tablas import load_equivalentes, load_medidas, load_temporada, validar_equivalentes

ROOT = Path(__file__).resolve().parents[1]
ALIMENTOS = load_alimentos(ROOT / "data" / "alimentos.csv")


def test_equivalentes_validos():
    eq = load_equivalentes(ROOT / "config" / "equivalentes.toml", ALIMENTOS)
    assert validar_equivalentes(eq, ALIMENTOS) == []
    assert {2347, 2302} <= eq["pescado_blanco"]
    assert {1292, 898, 1126} == eq["legumbre_cocida"]


def test_equivalente_con_grupos_distintos(tmp_path):
    f = tmp_path / "eq.toml"
    f.write_text('[grupos]\nraro = [2347, 260]\n', encoding="utf-8")
    assert validar_equivalentes({"raro": frozenset({2347, 260})}, ALIMENTOS)
    with pytest.raises(ValueError, match="raro"):
        load_equivalentes(f, ALIMENTOS)


def test_equivalente_id_inexistente():
    assert any("999999" in p for p in validar_equivalentes({"x": frozenset({999999})}, ALIMENTOS))


def test_integral_y_refinado_son_equivalentes():
    a = {1: Alimento(1, "Pasta", "cereal_refinado", frozenset(), frozenset(), None),
         2: Alimento(2, "Pasta integral", "cereal_integral", frozenset(), frozenset(), None)}
    assert validar_equivalentes({"pasta": frozenset({1, 2})}, a) == []


def test_temporada():
    t = load_temporada(ROOT / "config" / "temporada.toml")
    assert 7 in t[2234] and 1 not in t[2234]  # melón
    assert 2421 not in t  # tomate: todo el año según el calendario del MAPA
    assert all(m <= set(range(1, 13)) and m for m in t.values())
    assert set(t) <= set(ALIMENTOS)


def test_medidas():
    m = load_medidas(ROOT / "data" / "medidas_caseras.csv")
    assert list(m.columns) == ["alimento", "medida", "gramos"]

    def g(alimento, medida):
        fila = m[m.alimento.str.lower().str.contains(alimento) & m.medida.str.lower().str.contains(medida)]
        assert len(fila), (alimento, medida)
        return float(fila.gramos.iloc[0])

    assert g("cebolla", "mediana") == 150
    assert g("garbanzo", "ración") == 80
    assert g("aceite", "cs") == 10
