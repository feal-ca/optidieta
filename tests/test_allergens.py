from optidieta.allergens import etiqueta_sin_gluten, etiqueta_sin_lactosa, parse_alergenos

MACARRONES_ALERG = "Contiene trigo y productos derivados. Contiene cereales que contengan gluten."
MACARRONES_ING = ("Lista de ingredientes : Sémola de trigo duro (gluten). "
                  "Puede contener trazas de huevos, soja y mostaza.")


def test_macarrones():
    a = parse_alergenos(MACARRONES_ING, MACARRONES_ALERG)
    assert a.contiene == {"gluten"}
    assert a.trazas == {"huevo", "soja", "mostaza"}
    assert a.declarado


def test_sin_gluten_con_trazas_de_leche():
    a = parse_alergenos("Harina de maíz. Sin gluten. Puede contener trazas de leche.", "")
    assert a.contiene == frozenset()
    assert a.trazas == {"leche"}
    assert etiqueta_sin_gluten("Pan sin gluten", "")


def test_sin_lactosa():
    a = parse_alergenos("Leche sin lactosa, lactasa.", "Contiene leche.")
    assert "leche" in a.contiene
    assert etiqueta_sin_lactosa("Leche semidesnatada sin lactosa", "")
    assert not etiqueta_sin_lactosa("Leche semidesnatada", "Leche semidesnatada.")


def test_vacio():
    a = parse_alergenos("", "")
    assert a.declarado is False
    assert a.contiene == frozenset() and a.trazas == frozenset()


def test_plural_y_tildes():
    assert parse_alergenos("", "Contiene huevos y almendras").contiene == {"huevo", "frutos_cascara"}


def test_fabrica_que_manipula_va_a_trazas():
    a = parse_alergenos("Garbanzos. Elaborado en una fábrica que también utiliza sésamo y cacahuete.", "")
    assert a.contiene == frozenset()
    assert a.trazas == {"sesamo", "cacahuete"}


def test_marcador_x99_no_es_declaracion():
    assert parse_alergenos("", "x99.").declarado is False


def test_especies_sin_categoria():
    assert parse_alergenos("Atún, aceite de girasol y sal.", "").contiene == {"pescado"}
    assert parse_alergenos("Chirla viva.", "").contiene == {"moluscos"}
    assert parse_alergenos("Bogavante americano crudo.", "").contiene == {"crustaceos"}


def test_libre_de_no_cuenta():
    a = parse_alergenos("Harina de arroz.", "Libre de cereales que contengan gluten. Libre de leche y sus derivados.")
    assert a.contiene == frozenset()
    assert etiqueta_sin_gluten("Pan de arroz", "", "Libre de cereales que contengan gluten.")
