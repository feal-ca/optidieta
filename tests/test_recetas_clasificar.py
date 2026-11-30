from optidieta.recetas.clasificar import clasificar
from optidieta.recetas.modelo import Ingrediente, Receta


def receta(id_, nombre):
    ing = Ingrediente("lentejas", 189, 80, "nucleo", 72, 88)
    return Receta(id_, nombre, "t", "", "", 4, False, (ing,), ("Cocer",), 10, 30, False, 3, True,
                  frozenset({"comida", "cena"}))


def test_clasificar_usa_pistas_y_lotes(tmp_path):
    llamadas = []

    def run(cmd):
        llamadas.append(cmd)
        prompt = cmd[2]
        ids = [linea.split(" | ")[0] for linea in prompt.splitlines() if " | " in linea]
        return {"structured_output": {"tipos": [{"id": i, "tipo_plato": "unico"} for i in ids]}}

    rs = [receta("a:1", "Ensalada verde"), receta("a:2", "Lentejas estofadas"), receta("a:3", "Cocido"),
          receta("a:4", "Paella")]
    tipos = clasificar(rs, {"a:1": "primero"}, tmp_path, run=run, lote=2)
    assert tipos == {"a:1": "primero", "a:2": "unico", "a:3": "unico", "a:4": "unico"}
    assert len(llamadas) == 2 and "a:1 |" not in llamadas[0][2]
    assert "--json-schema" in llamadas[0] and "Lentejas estofadas" in llamadas[0][2]
    assert clasificar(rs, {"a:1": "primero"}, tmp_path, run=run, lote=2) == tipos
    assert len(llamadas) == 2  # de la caché


def test_clasificar_tipo_desconocido_queda_vacio(tmp_path):
    def run(cmd):
        return {"structured_output": {"tipos": [{"id": "a:2", "tipo_plato": "unico"}]}}

    tipos = clasificar([receta("a:2", "X"), receta("a:3", "Y")], {}, tmp_path, run=run)
    assert tipos == {"a:2": "unico", "a:3": ""}
