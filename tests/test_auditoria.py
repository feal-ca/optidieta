import pandas as pd

from optidieta.auditoria import muestra, resumen


def _cat(n=5):
    return pd.DataFrame({"id": [str(i) for i in range(n)], "nombre": [f"P{i}" for i in range(n)],
                         "fuente_etiqueta": "mercadona", "n_energia_kcal": 100.0, "n_proteina_g": 1.0,
                         "n_grasa_g": 1.0, "n_hidratos_g": 1.0, "n_sodio_mg": 400.0, "envase_g": 500.0,
                         "envase_precio": 1.0, "grupo": "fruta", "alergenos": ""})


def test_muestra_reproducible():
    a, b = muestra(_cat(), 3, seed=0), muestra(_cat(), 3, seed=0)
    assert list(a.id) == list(b.id) and len(a) == 3
    assert len(muestra(_cat(), 50, seed=0)) == 5
    r = a.iloc[0]
    assert r["sal_g"] == 1.0 and r["correcto"] == "" and r["foto"].endswith(f"{r['id']}.jpg")


def test_resumen():
    rev = pd.DataFrame({"correcto": ["sí", "no", ""]})
    assert resumen(rev) == {"revisados": 2, "errores": 1, "tasa_error": 0.5}


def test_no_pisa_muestra_rellenada(tmp_path):
    from optidieta.auditoria import puede_sobrescribir
    f = tmp_path / "m.csv"
    assert puede_sobrescribir(f)
    f.write_text("id;correcto\n1;\n", encoding="utf-8")
    assert puede_sobrescribir(f)
    f.write_text("id;correcto\n1;sí\n", encoding="utf-8")
    assert not puede_sobrescribir(f)
