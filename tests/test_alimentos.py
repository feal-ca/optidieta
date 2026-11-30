import pytest

from optidieta.alimentos import Alimento, grupo_producto, load_alimentos

CAB = "bedca_id;bedca_nombre;grupo;alergenos;contaminantes;usda_fdc_id;usda_desc;revisado\n"


def _csv(tmp_path, filas: str):
    f = tmp_path / "alimentos.csv"
    f.write_text(CAB + filas, encoding="utf-8")
    return f


def test_carga_solo_revisados(tmp_path):
    f = _csv(tmp_path, "1;Arroz blanco;cereal_refinado;;arsenico_arroz;;;sí\n2;Merluza;pescado;pescado;;;;no\n")
    al = load_alimentos(f)
    assert set(al) == {1}
    assert al[1].contaminantes == {"arsenico_arroz"}


def test_valores_invalidos(tmp_path):
    f = _csv(tmp_path, "7;Lechuga;verduras;;;;;sí\n")
    with pytest.raises(ValueError, match="7"):
        load_alimentos(f)


def test_alergeno_invalido(tmp_path):
    f = _csv(tmp_path, "8;Pan;cereal_refinado;gluten,maiz;;;;sí\n")
    with pytest.raises(ValueError, match="8"):
        load_alimentos(f)


def test_grupo_producto_integral():
    pan = Alimento(3, "Pan blanco, de barra", "cereal_refinado", frozenset({"gluten"}), frozenset(), None)
    assert grupo_producto(pan, "Pan de molde integral Hacendado") == "cereal_integral"
    assert grupo_producto(pan, "Pan de molde Hacendado") == "cereal_refinado"
    assert grupo_producto(None, "Lo que sea") == "sin_grupo"


def test_listas(tmp_path):
    f = _csv(tmp_path, "4;Queso;lacteo;gluten,leche;;12345;Cheese;sí\n5;Agua;otro;;;;;sí\n")
    al = load_alimentos(f)
    assert al[4].alergenos == frozenset({"gluten", "leche"})
    assert al[4].usda_fdc_id == 12345
    assert al[5].alergenos == frozenset()
    assert al[5].usda_fdc_id is None
