import math
from pathlib import Path

import pytest

from optidieta.sources.usda import load_values

MINI = Path(__file__).parent / "fixtures" / "usda_mini"


def test_load_values():
    v = load_values(MINI)
    assert v.loc[100, "descripcion"] == "Nuts, walnuts, english"
    assert v.loc[100, "n_ala_g"] == pytest.approx(9.08)  # 851 gana a 619
    assert v.loc[100, "n_la_g"] == pytest.approx(38.09)
    assert v.loc[200, "n_la_g"] == pytest.approx(0.14)  # solo 618
    assert v.loc[200, "n_vit_k_ug"] == pytest.approx(5.0)
    assert math.isnan(v.loc[200, "n_colina_mg"])
    assert math.isnan(v.loc[200, "n_ala_g"])
