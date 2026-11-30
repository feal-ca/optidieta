import pandas as pd
from test_catalog import BEDCA, mrow

from helpers import product
from optidieta.catalog import build_catalog
from optidieta.catalog_schema import COLUMNS, validate_catalog


def _cat():
    p = product(id="1", subcategoria_id=120, envase_cantidad=0.5, envase_formato="kg")
    return build_catalog([p], BEDCA, pd.DataFrame([mrow("1")]), {})[0]


def test_valida_catalogo_correcto():
    assert validate_catalog(_cat()) == []


def test_detecta_columna_que_falta():
    probs = validate_catalog(_cat().drop(columns=["grupo"]))
    assert len(probs) == 1 and "grupo" in probs[0]


def test_detecta_tipo():
    df = _cat()
    df["envase_g"] = "quinientos"
    probs = validate_catalog(df)
    assert any("envase_g" in p for p in probs)


def test_columnas_de_procedencia():
    assert "s_proteina_g" in COLUMNS and COLUMNS["s_proteina_g"] == "str"
