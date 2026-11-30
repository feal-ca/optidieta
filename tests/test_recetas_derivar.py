import dataclasses

from optidieta.alimentos import Alimento
from optidieta.recetas.derivar import dietas, quitar_para, temporada
from optidieta.recetas.modelo import Ingrediente, Receta


def _a(bid, nombre, grupo, alergenos=()):
    return Alimento(bid, nombre, grupo, frozenset(alergenos), frozenset(), None)


ALIMENTOS = {a.bedca_id: a for a in [
    _a(189, "Lenteja, seca, cruda", "legumbre"), _a(2403, "Patata, cruda", "tuberculo"),
    _a(2543, "Aceite de oliva", "aceite_oliva"), _a(1924, "Cerdo, panceta, cruda", "carne_roja"),
    _a(1868, "Cubito de caldo", "condimento"), _a(2160, "Pan blanco, de barra", "cereal_refinado", ["gluten"]),
    _a(2127, "Huevo de gallina fresco", "huevo", ["huevo"]), _a(2507, "Queso fresco de burgos", "lacteo", ["leche"]),
    _a(2491, "Bebida de soja", "lacteo", ["soja"]), _a(2643, "Miel", "dulce"),
    _a(2421, "Tomate", "verdura"), _a(2376, "Calabacín", "verdura"), _a(2234, "Melón", "fruta"),
]}


def ing(aid, g=50, papel="nucleo"):
    return Ingrediente(ALIMENTOS[aid].bedca_nombre, aid, g, papel, 0 if papel == "opcional" else g * 0.9, g * 1.1)


def receta(*ings):
    return Receta("t:1", "Prueba", "t", "", "", 4, False, tuple(ings), ("Cocer",), 10, 30, False, 3, True,
                  frozenset({"comida"}))


def test_dietas_vegana_y_vegetariana():
    assert dietas(receta(ing(189), ing(2403), ing(2543)), ALIMENTOS) == {"vegetariana", "vegana", "sin_gluten",
                                                                          "sin_lactosa"}
    assert dietas(receta(ing(189), ing(2127)), ALIMENTOS) == {"vegetariana", "sin_gluten", "sin_lactosa"}
    assert dietas(receta(ing(189), ing(2507)), ALIMENTOS) == {"vegetariana", "sin_gluten"}
    assert "vegana" in dietas(receta(ing(2491)), ALIMENTOS)  # bebida de soja: lácteo vegetal
    assert "vegana" not in dietas(receta(ing(2643)), ALIMENTOS)  # miel


def test_dietas_opcional_no_impide():
    con_chorizo_opcional = receta(ing(189), ing(2403), ing(1924, 20, "opcional"))
    assert "vegetariana" in dietas(con_chorizo_opcional, ALIMENTOS)
    sin = quitar_para(con_chorizo_opcional, "vegetariana", ALIMENTOS)
    assert [i.alimento_id for i in sin.ingredientes] == [189, 2403]
    assert "vegetariana" not in dietas(receta(ing(189), ing(1924, 20)), ALIMENTOS)  # en el núcleo sí impide
    ajustable = receta(ing(189), ing(1924, 20, "ajustable"))
    assert "vegetariana" not in dietas(ajustable, ALIMENTOS)


def test_dietas_caldo_y_gluten():
    assert "vegetariana" not in dietas(receta(ing(189), ing(1868, 5)), ALIMENTOS)  # caldo: puede ser de carne
    d = dietas(receta(ing(2160), ing(2421)), ALIMENTOS)
    assert "sin_gluten" not in d and "vegana" in d


def test_dietas_alimento_que_falta():
    r = receta(ing(189), dataclasses.replace(ing(189), alimento_id=0, texto="chorizo", falta="chorizo"))
    assert dietas(r, ALIMENTOS) == frozenset()


def test_temporada():
    tabla = {2421: frozenset({5, 6, 7, 8, 9}), 2376: frozenset({6, 7, 8, 9, 10}), 2234: frozenset({6, 7, 8})}
    assert temporada(receta(ing(2421), ing(2376), ing(2543)), tabla) == {6, 7, 8, 9}
    assert temporada(receta(ing(189), ing(2403)), tabla) == frozenset(range(1, 13))
    assert temporada(receta(ing(189), ing(2234, 30, "opcional")), tabla) == frozenset(range(1, 13))
    assert temporada(receta(ing(2421), ing(2234)), {2421: frozenset({1}), 2234: frozenset({7})}) == frozenset()


def test_omitido_de_origen_animal_impide_vegetariana():
    caldo = dataclasses.replace(ing(189, 2), alimento_id=0, texto="½ pastilla de caldo de pollo",
                                falta="caldo de pollo")
    d = dietas(receta(ing(189), ing(2403), caldo), ALIMENTOS)
    assert "vegetariana" not in d and "vegana" not in d and "sin_gluten" in d
    vainilla = dataclasses.replace(ing(189, 1), alimento_id=0, texto="vainilla", falta="esencia de vainilla")
    assert "vegana" in dietas(receta(ing(189), vainilla), ALIMENTOS)
    miel = dataclasses.replace(ing(189, 2), alimento_id=0, texto="unas gotas de miel de caña", falta="miel de caña")
    assert "vegana" not in dietas(receta(ing(189), miel), ALIMENTOS)
