from pathlib import Path

import pytest

from optidieta.alimentos import Alimento, load_alimentos
from optidieta.recetas.tablas import (
    load_alias,
    load_equivalentes,
    load_medidas,
    load_temporada,
    validar_equivalentes,
)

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
    amplia = load_temporada(ROOT / "config" / "temporada.toml", "amplia")
    estricta = load_temporada(ROOT / "config" / "temporada.toml", "estricta")
    assert amplia[2234] == frozenset({5, 6, 7, 8, 9}) and estricta[2234] == frozenset({6, 7, 8})  # melón
    assert 2421 not in amplia and 2421 not in estricta  # tomate: todo el año en los dos niveles
    assert amplia[2378] == frozenset(range(1, 13)) and 5 not in estricta[2378]  # calabaza: en mayo, nivel menor
    assert set(amplia) == set(estricta) <= set(ALIMENTOS)
    assert all(estricta[k] <= amplia[k] for k in amplia)
    with pytest.raises(ValueError):
        load_temporada(ROOT / "config" / "temporada.toml", "media")


def test_temporada_estricta_fuera_de_amplia(tmp_path):
    f = tmp_path / "t.toml"
    f.write_text("[meses]\n2234 = { amplia = [6, 7], estricta = [5] }\n", encoding="utf-8")
    with pytest.raises(ValueError, match="2234"):
        load_temporada(f, "estricta")


def test_medidas():
    m = load_medidas(ROOT / "data" / "medidas_caseras.csv")
    assert list(m.columns) == ["alimento", "medida", "gramos"]

    def g(alimento, medida):
        fila = m[m.alimento.str.lower().str.contains(alimento, regex=False)
                 & m.medida.str.lower().str.contains(medida, regex=False)]
        assert len(fila), (alimento, medida)
        return float(fila.gramos.iloc[0])

    assert g("cebolla", "mediana") == 150
    assert g("garbanzo", "ración") == 80
    assert g("aceite", "cs") == 10
    # correcciones de la revisión fila a fila contra el PDF
    assert g("huevo entero", "unidad (mediano") == 58  # 53–63 g en la fuente: punto medio
    assert g("magdalena", "unidad") == 30 and not len(m[(m.alimento == "Magdalena y valenciana")
                                                         & (m.medida == "ración")])
    assert g("pan para hamburguesa", "pequeño") == 55 and len(m[m.alimento == "Pan para perrito"]) == 1
    assert g("palomitas", "grande de cine") == 100 and len(m[m.alimento == "Patatas fritas"]) == 2
    assert g("mejillón en conserva", "lata mediana") == 70
    assert not m.duplicated(["alimento", "medida"]).any()


def test_alias():
    a = load_alias(ROOT / "config" / "alias_alimentos.toml", ALIMENTOS)
    assert "fresca" in a[1282] and "congelada" in a[1282]  # espinaca: los productos frescos usan el congelado
    assert set(a) <= set(ALIMENTOS)


def test_alias_id_inexistente(tmp_path):
    f = tmp_path / "a.toml"
    f.write_text('[nombres]\n999999 = "Nada"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="999999"):
        load_alias(f, ALIMENTOS)
