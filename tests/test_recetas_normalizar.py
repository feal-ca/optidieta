import json

import pandas as pd
import pytest

from optidieta.alimentos import Alimento
from optidieta.recetas.fuentes import RecetaBruta
from optidieta.recetas.normalizar import normalizar, prompt, schema, sistema


def _a(bid, nombre, grupo):
    return Alimento(bid, nombre, grupo, frozenset(), frozenset(), None)


ALIMENTOS = {189: _a(189, "Lenteja, seca, cruda", "legumbre"), 2403: _a(2403, "Patata, cruda", "tuberculo"),
             2543: _a(2543, "Aceite de oliva", "aceite_oliva"), 866: _a(866, "Sal de mar", "condimento")}
MEDIDAS = pd.DataFrame({"alimento": ["Cebolla y cebolleta", "Aceite"], "medida": ["unidad (mediana)", "cs"],
                        "gramos": [150.0, 10.0]})
EQ = {"legumbre_seca": frozenset({189})}
BRUTA = RecetaBruta("aspcat:llenties", "canalsalut", "https://x", "ASPCAT", "Llenties estofades", 4,
                    ("320 g de llenties", "4 patates", "oli", "sal"), ("Coeu-ho tot.",), None, "comida", None)
SALIDA = {
    "es_receta": True, "nombre": "Lentejas estofadas", "raciones": 4, "raciones_estimadas": False,
    "ingredientes": [
        {"texto": "320 g de lentejas", "alimento_id": 189, "falta": "", "g_racion": 80, "papel": "sustituible",
         "grupo_equiv": "legumbre_seca", "g_min": None, "g_max": None, "g_estimado": False},
        {"texto": "4 patatas", "alimento_id": 2403, "falta": "", "g_racion": 150, "papel": "nucleo",
         "grupo_equiv": "", "g_min": None, "g_max": None, "g_estimado": True},
        {"texto": "aceite", "alimento_id": 2543, "falta": "", "g_racion": 10, "papel": "ajustable",
         "grupo_equiv": "", "g_min": None, "g_max": None, "g_estimado": True},
        {"texto": "sal", "alimento_id": 866, "falta": "", "g_racion": 1, "papel": "opcional",
         "grupo_equiv": "", "g_min": 0, "g_max": 2, "g_estimado": True},
        {"texto": "chorizo", "alimento_id": None, "falta": "chorizo", "g_racion": 20, "papel": "opcional",
         "grupo_equiv": "", "g_min": None, "g_max": None, "g_estimado": True}],
    "pasos": ["Cocer todo."], "activo_min": 15, "total_min": 60, "tiempo_estimado": True, "nevera_dias": 4,
    "congelable": True, "franjas": ["comida", "cena"]}


def runner(salida, llamadas):
    def run(cmd):
        llamadas.append(cmd)
        return {"structured_output": salida, "total_cost_usd": 0.004}
    return run


def test_normalizar_con_runner_falso(tmp_path):
    llamadas: list = []
    r = normalizar(BRUTA, ALIMENTOS, MEDIDAS, EQ, tmp_path, run=runner(SALIDA, llamadas))
    assert r is not None and r.id == "aspcat:llenties" and r.adaptada_de == "ASPCAT" and r.url == "https://x"
    assert r.nombre == "Lentejas estofadas" and r.franjas == {"comida", "cena"} and r.tiempo_estimado
    lent, pat, aceite, sal, chorizo = r.ingredientes
    assert (lent.g_min, lent.g_max) == pytest.approx((72, 88)) and lent.grupo_equiv == "legumbre_seca"
    assert (aceite.g_min, aceite.g_max) == (5, 15) and pat.g_estimado
    assert (sal.g_min, sal.g_max) == (0, 2)
    assert chorizo.alimento_id == 0 and chorizo.falta == "chorizo" and (chorizo.g_min, chorizo.g_max) == (0, 20)
    assert len(llamadas) == 1
    cmd = llamadas[0]
    assert "--strict-mcp-config" in cmd and cmd[cmd.index("--model") + 1] == "haiku"
    assert "320 g de llenties" in cmd[2]
    assert normalizar(BRUTA, ALIMENTOS, MEDIDAS, EQ, tmp_path, run=runner(SALIDA, llamadas)) == r
    assert len(llamadas) == 1  # de la caché
    assert json.loads((tmp_path / "aspcat_llenties.json").read_text(encoding="utf-8"))["coste_usd"] == 0.004


def test_normalizar_no_receta(tmp_path):
    assert normalizar(BRUTA, ALIMENTOS, MEDIDAS, EQ, tmp_path, run=runner({"es_receta": False}, [])) is None


def test_prompt_incluye_medidas_y_alimentos():
    s = sistema(ALIMENTOS, MEDIDAS, EQ)
    assert "189: Lenteja, seca, cruda (legumbre)" in s
    assert "Cebolla y cebolleta | unidad (mediana) | 150" in s
    assert "legumbre_seca: 189" in s
    assert "vinagre de Jerez" in s  # una variedad del mismo alimento no es una sustitución
    assert "raciones de la fuente están mal" in s  # 400 g de pasta "para 2" son 4 raciones
    p = prompt(BRUTA)
    assert "Llenties estofades" in p and "4 raciones" in p and "320 g de llenties" in p


def test_schema_limita_ids_y_grupos():
    ing = schema(ALIMENTOS, EQ)["properties"]["ingredientes"]["items"]["properties"]
    assert set(ing["alimento_id"]["enum"]) == {189, 2403, 2543, 866, None}
    assert set(ing["grupo_equiv"]["enum"]) == {"legumbre_seca", ""}


def test_grupo_equiv_solo_en_sustituibles(tmp_path):
    salida = {**SALIDA, "ingredientes": [{**SALIDA["ingredientes"][0], "papel": "nucleo"}, *SALIDA["ingredientes"][1:]]}
    r = normalizar(BRUTA, ALIMENTOS, MEDIDAS, EQ, tmp_path, run=runner(salida, []))
    assert r is not None and r.ingredientes[0].papel == "nucleo" and r.ingredientes[0].grupo_equiv == ""


def test_sistema_usa_nombre_para_recetas():
    s = sistema(ALIMENTOS, MEDIDAS, EQ, alias={2403: "Patata (nueva o vieja)"})
    assert "2403: Patata (nueva o vieja) (tuberculo)" in s and "2403: Patata, cruda" not in s


def test_sistema_da_porcion_comestible_y_pide_peso_comestible():
    s = sistema(ALIMENTOS, MEDIDAS, EQ, porcion={2403: 0.81, 189: 1.0, 866: 0.01})
    assert "2403: Patata, cruda (tuberculo) [comestible 0.81]" in s
    assert "189: Lenteja, seca, cruda (legumbre)\n" in s  # 1.0: no se anota
    assert "866: Sal de mar (condimento)\n" in s  # 0.01 es un error de BEDCA: no se anota
    assert "porción comestible" in s and "sin piel, cáscara, concha, hueso ni espinas" in s


def test_cache_se_rehace_si_cambia_el_sistema(tmp_path):
    llamadas: list = []
    normalizar(BRUTA, ALIMENTOS, MEDIDAS, EQ, tmp_path, run=runner(SALIDA, llamadas))
    normalizar(BRUTA, ALIMENTOS, MEDIDAS, EQ, tmp_path, run=runner(SALIDA, llamadas))
    assert len(llamadas) == 1
    normalizar(BRUTA, ALIMENTOS, MEDIDAS, EQ, tmp_path, run=runner(SALIDA, llamadas), alias={189: "Lenteja seca"})
    assert len(llamadas) == 2  # otro prompt de sistema: la caché está desfasada
