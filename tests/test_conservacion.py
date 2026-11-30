import tomllib
from pathlib import Path

from helpers import product
from optidieta.conservacion import TIPOS, conservacion, load_conservacion

ROOT = Path(__file__).resolve().parents[1]
TABLA = {31: ("fresco", 2), 29: ("fresco", 7), 72: ("conserva", 90)}


def test_por_subcategoria():
    assert conservacion(product(subcategoria_id=31, nombre="Merluza"), TABLA) == ("fresco", 2)


def test_congelado_por_nombre():
    assert conservacion(product(subcategoria_id=29, nombre="Judías verdes congeladas"), TABLA) == ("congelado", 90)


def test_leche_fresca():
    assert conservacion(product(subcategoria_id=72, nombre="Leche fresca entera"), TABLA) == ("refrigerado", 5)


def test_desconocida():
    assert conservacion(product(subcategoria_id=999, nombre="Algo"), TABLA) == ("refrigerado", 5)


def test_tabla_real():
    tabla = load_conservacion(ROOT / "config" / "conservacion.toml")
    with open(ROOT / "config" / "subcategorias.toml", "rb") as f:
        incluidas = set(tomllib.load(f)["include"])
    nuevas = {115, 129, 62, 90, 36, 135, 56, 109,  # las que añade la tarea de productos para recetas
              116, 117, 43, 48, 50, 51, 52, 169, 170, 86, 142}  # y el camino A del recetario
    assert incluidas | nuevas <= set(tabla)
    assert all(t in TIPOS and d > 0 for t, d in tabla.values())


def test_descongelado_es_fresco():
    assert conservacion(product(subcategoria_id=31, nombre="Merluza descongelada"), TABLA) == ("fresco", 2)
