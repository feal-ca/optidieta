# Capa de datos de la prueba de concepto: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ampliar `data/catalog.parquet` para que el modelo semanal pueda comprar envases enteros, respetar alérgenos y restricciones, aplicar grupos AESAN, contaminantes y caducidad, y saber de dónde sale cada valor nutricional, incluidos cuatro nutrientes nuevos.

**Architecture:** Se mantiene el flujo actual (`fetch` → `mapping.csv` → `build`) y el catálogo en Parquet, con columnas nuevas y un contrato explícito (`catalog_schema.py`). Lo nuevo va en módulos pequeños: envases (`pricing.py`), alérgenos (`allergens.py`), tabla de alimentos genéricos (`alimentos.py` + `data/alimentos.csv`), USDA para ALA, ácido linoleico, vitamina K y colina (`sources/usda.py`) y conservación (`conservacion.py` + `config/conservacion.toml`). La app de Streamlit actual sigue funcionando: las columnas son añadidas, no cambiadas.

**Tech Stack:** Python 3.13, uv, pandas, pyarrow, requests, rapidfuzz, `claude -p` (suscripción), pytest, ruff, mypy.

**Spec:** `docs/superpowers/specs/2026-11-30-optidieta-poc-design.md` (apartado "1. Datos de productos").

## Global Constraints

- Un valor desconocido nunca se guarda como 0: `NaN` + `k_<clave> = False`. Solo el optimizador lo trata como 0 en los mínimos.
- Cada nutriente conocido lleva su procedencia en `s_<clave>`, uno de: `mercadona`, `off`, `bedca`, `bedca_mismo_nombre`, `usda`, `estimado`.
- Prioridad de fuentes por nutriente: etiqueta de Mercadona > Open Food Facts > BEDCA (mismo id, luego mismo nombre) > USDA > estimación. USDA solo rellena lo que nadie más sabe.
- Un alérgeno no declarado en un producto envasado se considera ausente (reglamento UE 1169/2011). Las trazas excluyen para alergias y gluten, no para lactosa. Solo es "desconocido" un producto compuesto sin ingredientes ni alérgenos.
- Las llamadas a modelos de lenguaje van por `claude -p` como en `sources/etiqueta.py` (`--strict-mcp-config --disable-slash-commands --setting-sources ""`, `--json-schema`, caché por elemento). Sin clave de API.
- Los datos extraídos (Mercadona, BEDCA, auditoría) no se publican: `data/raw/` y `data/auditoria/` en `.gitignore`. Sí se versionan `data/mapping.csv`, `data/alimentos.csv`, `data/targets_efsa.json` y `config/`.
- Ruff y mypy limpios y `uv run pytest` en verde al final de cada tarea. Nombres y textos en castellano, como el resto del repo.
- `data/estado.json` es del usuario: no se toca en pruebas.

## Review Focus

1. Producto compuesto sin texto de ingredientes ni alérgenos (una salsa nueva): `alergenos_desconocidos = True`, `sin_gluten = False`, `sin_lactosa = False`; nunca se da por seguro. (Test en Task 6.)
2. Producto "sin gluten" con "puede contener trazas de leche": `sin_gluten = True`, `trazas` incluye `leche`, `sin_lactosa = True` si la leche no está en `contiene`. (Test en Task 2.)
3. Envase raro: solo peso escurrido (emperador congelado), por unidades sin `g_por_unidad` (lechuga), huevos por docena. El primero usa el escurrido, el segundo da `None` y sale en el informe de `build`, el tercero usa 60 g por huevo. Nada de 0 ni infinito. (Tests en Task 1 y Task 6.)
4. Alimento BEDCA de `mapping.csv` que no está en `data/alimentos.csv`: el producto entra con `grupo = "sin_grupo"` y `build` lo lista; no rompe. (Test en Task 6.)
5. Etiqueta y USDA con el mismo nutriente: gana la etiqueta y `s_` lo dice. (Test en Task 6.)

---

### Task 1: Tamaño del envase

**Files:**
- Modify: `src/optidieta/sources/mercadona.py` (`MercaProduct`, `parse_product`, refresco de precio en `fetch_all`)
- Modify: `src/optidieta/pricing.py`
- Test: `tests/test_mercadona.py`, `tests/test_pricing.py`

**Interfaces:**
- Produces: campos nuevos de `MercaProduct`, todos con valor por defecto para no romper constructores existentes: `envase_cantidad: float | None = None` (`unit_size`), `envase_formato: str | None = None` (`size_format`: `kg`, `l`, `ud`), `envase_unidades: int | None = None` (`total_units`), `peso_escurrido_kg: float | None = None` (`drained_weight`), `envase_aprox: bool = False` (`approx_size`).
- Produces: `pricing.package_grams(p: MercaProduct, g_por_unidad: float | None, densidad: float | None) -> float | None`: gramos que trae el envase.

Reglas de `package_grams` (sacadas de los 1.239 productos en caché):

| Caso | Gramos |
|---|---|
| `peso_escurrido_kg` presente | `peso_escurrido_kg × 1000` (garbanzo cocido 0,57 kg neto → 400 g; atún 6 latas → 360 g) |
| formato `kg` | `envase_cantidad × 1000` |
| formato `l` | `envase_cantidad × 1000 × densidad` (0,92 si el nombre normalizado contiene "aceite", si no 1,0, como `price_per_100g`) |
| formato `ud` y `formato_ref` en `dz`/`dc` | `envase_cantidad × HUEVO_G` |
| formato `ud` con `g_por_unidad` | `envase_cantidad × g_por_unidad` |
| cualquier otro | `None` |

- [ ] **Step 1: Tests que fallan**

En `tests/test_mercadona.py`, `test_parse_product_envase`: con `tests/fixtures/merca_product_13577.json`, `envase_cantidad == 0.5`, `envase_formato == "kg"`, `envase_aprox is False`. En `tests/test_pricing.py` (construye `MercaProduct` con los campos mínimos), uno por fila de la tabla:
`test_package_grams_escurrido` (0.57 kg, escurrido 0.4 → 400.0), `test_package_grams_kg` (0.25 → 250.0), `test_package_grams_aceite` (5.0 l, "Aceite de oliva" → 4600.0), `test_package_grams_leche` (6.0 l → 6000.0), `test_package_grams_huevos` (12 ud, ref `dc` → 720.0), `test_package_grams_ud_con_peso` (1 ud, `g_por_unidad=500` → 500.0), `test_package_grams_ud_sin_peso` (→ `None`).

- [ ] **Step 2: Comprobar que fallan**

Run: `uv run pytest tests/test_mercadona.py tests/test_pricing.py -q`
Expected: FAIL (`TypeError`/`AttributeError` por campos y función inexistentes)

- [ ] **Step 3: Implementar**

Leer los campos en `parse_product` desde `price_instructions` (del detalle, o del listado si falta). En `fetch_all`, al refrescar el precio desde el listado, refrescar también `envase_cantidad` y `envase_unidades`: el tamaño puede cambiar con el precio.

- [ ] **Step 4: Comprobar que pasan**

Run: `uv run pytest -q && uv run ruff check . && uv run mypy`
Expected: todo en verde

- [ ] **Step 5: Commit**

```bash
git add src/optidieta/sources/mercadona.py src/optidieta/pricing.py tests/test_mercadona.py tests/test_pricing.py
git commit -m "feat(datos): tamaño del envase de cada producto"
```

### Task 2: Alérgenos y restricciones por producto

**Files:**
- Create: `src/optidieta/allergens.py`
- Test: `tests/test_allergens.py`

**Interfaces:**
- Produces: `ALERGENOS: dict[str, tuple[str, ...]]`, claves de los 14 alérgenos UE con sus palabras (texto normalizado con `textutil.norm`, sin tildes):
  `gluten` (gluten, trigo, cebada, centeno, avena, espelta, kamut), `crustaceos` (crustaceo, gamba, langostino, cangrejo, cigala), `huevo`, `pescado`, `cacahuete`, `soja`, `leche` (leche, lacteo, lactosa, queso, mantequilla, nata, suero, caseina), `frutos_cascara` (frutos de cascara, almendra, avellana, nuez, anacardo, pistacho, macadamia, pacana), `apio`, `mostaza`, `sesamo`, `sulfitos` (sulfito, dioxido de azufre), `altramuces` (altramuz), `moluscos` (molusco, mejillon, almeja, berberecho, calamar, sepia, pulpo).
- Produces: `@dataclass(frozen=True) class Alergenos: contiene: frozenset[str]; trazas: frozenset[str]; declarado: bool`.
- Produces: `parse_alergenos(ingredientes: str, alergenos: str) -> Alergenos`. Las frases de trazas ("puede contener (trazas de) …", "elaborado en una fábrica que (también) utiliza/manipula …") van a `trazas`; las frases "sin X" y "libre de X" se quitan antes de buscar; el resto va a `contiene`. `declarado` es `True` si alguno de los dos textos no está vacío.
- Produces: `etiqueta_sin_lactosa(nombre: str, ingredientes: str) -> bool` y `etiqueta_sin_gluten(nombre: str, ingredientes: str) -> bool`: el texto dice "sin lactosa" / "sin gluten".

- [ ] **Step 1: Tests que fallan**

- `test_macarrones`: con los textos del fixture 13577 (`"Contiene trigo y productos derivados. Contiene cereales que contengan gluten."`, `"Lista de ingredientes : Sémola de trigo duro (gluten). Puede contener trazas de huevos, soja y mostaza."`) → `contiene == {"gluten"}`, `trazas == {"huevo", "soja", "mostaza"}`, `declarado`.
- `test_sin_gluten_con_trazas_de_leche`: `("Harina de maíz. Sin gluten. Puede contener trazas de leche.", "")` → `contiene == frozenset()`, `trazas == {"leche"}`; `etiqueta_sin_gluten("Pan sin gluten", ...)` es `True`.
- `test_sin_lactosa`: `parse_alergenos("Leche sin lactosa, lactasa.", "Contiene leche.")` → `"leche" in contiene`; `etiqueta_sin_lactosa("Leche semidesnatada sin lactosa", "")` es `True`.
- `test_vacio`: `parse_alergenos("", "")` → `declarado is False`, conjuntos vacíos.
- `test_plural_y_tildes`: "Contiene huevos y almendras" → `{"huevo", "frutos_cascara"}`.

- [ ] **Step 2: Comprobar que fallan**

Run: `uv run pytest tests/test_allergens.py -q`
Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Implementar `allergens.py`**

Reutiliza la idea de `_TRAZAS` de `diet.py` (expresión de trazas) y `_has` (palabra al inicio de límite de palabra, para que "huevos" case con "huevo").

- [ ] **Step 4: Comprobar que pasan**

Run: `uv run pytest -q && uv run ruff check . && uv run mypy`
Expected: todo en verde

- [ ] **Step 5: Commit**

```bash
git add src/optidieta/allergens.py tests/test_allergens.py
git commit -m "feat(datos): alérgenos, trazas y etiquetas sin gluten y sin lactosa"
```

### Task 3: Tabla de alimentos genéricos

**Files:**
- Create: `src/optidieta/alimentos.py`
- Create: `scripts/proponer_alimentos.py`
- Create: `data/alimentos.csv` (generado y revisado en esta tarea)
- Test: `tests/test_alimentos.py`

**Interfaces:**
- Produces: `GRUPOS: tuple[str, ...]` = (`verdura`, `fruta`, `cereal_integral`, `cereal_refinado`, `tuberculo`, `legumbre`, `fruto_seco`, `lacteo`, `huevo`, `pescado`, `marisco`, `carne_blanca`, `carne_roja`, `carne_procesada`, `aceite_oliva`, `otra_grasa`, `dulce`, `condimento`, `otro`).
- Produces: `CONTAMINANTES: tuple[str, ...]` = (`arsenico_arroz`, `mercurio`).
- Produces: `@dataclass(frozen=True) class Alimento: bedca_id: int; bedca_nombre: str; grupo: str; alergenos: frozenset[str]; contaminantes: frozenset[str]; usda_fdc_id: int | None`.
- Produces: `load_alimentos(path: Path) -> dict[int, Alimento]` (CSV `;`, columnas `bedca_id;bedca_nombre;grupo;alergenos;contaminantes;usda_fdc_id;usda_desc;revisado`; listas separadas por `,`). Solo carga filas con `revisado == "sí"`. Lanza `ValueError` con el id si un grupo, alérgeno o contaminante no está en las tuplas de arriba o en `ALERGENOS`.
- Produces: `grupo_producto(alimento: Alimento | None, nombre_producto: str) -> str`: `sin_grupo` si no hay alimento; `cereal_integral` si el grupo es `cereal_refinado` y el nombre normalizado contiene "integral"; si no, el grupo del alimento.
- Consumes: `ALERGENOS` (Task 2).

`scripts/proponer_alimentos.py` lee los `bedca_id` distintos de `data/mapping.csv` (filas incluidas: hoy 161) y escribe o completa `data/alimentos.csv` con reglas de palabras clave sobre el nombre BEDCA (mismo estilo que `scripts/revisar_mapping.py`). Las filas ya `revisado = sí` no se pisan. Reglas que fija la spec: arroz y derivados → `arsenico_arroz`; pez espada/emperador, atún rojo, tiburón/cazón, lucio → `mercurio`; embutidos, jamón, bacón, salchichas → `carne_procesada`; vacuno, cerdo, cordero → `carne_roja`; pollo, pavo, conejo → `carne_blanca`. Alérgenos inherentes por grupo y nombre: pescado → `pescado`; marisco → `crustaceos` o `moluscos`; lácteo → `leche`; huevo → `huevo`; trigo, cebada, centeno, avena → `gluten`; frutos secos → `frutos_cascara` (cacahuete → `cacahuete`); soja → `soja`; sésamo → `sesamo`.

- [ ] **Step 1: Tests que fallan**

`tests/test_alimentos.py` con un CSV temporal de tres filas:
- `test_carga_solo_revisados`: una fila con `revisado=no` no aparece.
- `test_valores_invalidos`: grupo `verduras` (no existe) → `ValueError` que menciona el `bedca_id`.
- `test_grupo_producto_integral`: alimento `cereal_refinado` + "Pan de molde integral Hacendado" → `cereal_integral`; con `None` → `sin_grupo`.
- `test_listas`: `alergenos="gluten,leche"` → `frozenset({"gluten", "leche"})`; vacío → `frozenset()`; `usda_fdc_id` vacío → `None`.

- [ ] **Step 2: Comprobar que fallan**

Run: `uv run pytest tests/test_alimentos.py -q`
Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Implementar `alimentos.py` y el script**

- [ ] **Step 4: Generar y revisar `data/alimentos.csv`**

Run: `uv run python scripts/proponer_alimentos.py`
Expected: imprime `filas: 161, sin grupo: N`. Revisar cada fila a mano (grupo, alérgenos, contaminantes), corregir y marcar `revisado = sí`. Al terminar, `sin grupo: 0`. Dejar `usda_fdc_id` vacío (lo llena Task 4).

- [ ] **Step 5: Comprobar**

Run: `uv run pytest -q && uv run ruff check . && uv run mypy && uv run python -c "from pathlib import Path; from optidieta.alimentos import load_alimentos; print(len(load_alimentos(Path('data/alimentos.csv'))))"`
Expected: todo en verde y `161`

- [ ] **Step 6: Commit**

```bash
git add src/optidieta/alimentos.py scripts/proponer_alimentos.py data/alimentos.csv tests/test_alimentos.py
git commit -m "feat(datos): tabla de alimentos genéricos con grupo AESAN, alérgenos y contaminantes"
```

### Task 4: Nutrientes nuevos desde USDA

BEDCA no trae ALA, ácido linoleico, vitamina K ni colina para los alimentos del catálogo (comprobado en la caché: solo AG poliinsaturados y monoinsaturados totales). Se toman de USDA FoodData Central SR Legacy, que es de dominio público (CC0).

**Files:**
- Modify: `src/optidieta/nutrients.py`, `data/targets_efsa.json`, `src/optidieta/cli.py`
- Create: `src/optidieta/sources/usda.py`, `scripts/emparejar_usda.py`
- Modify: `data/alimentos.csv` (columnas `usda_fdc_id`, `usda_desc`)
- Test: `tests/test_usda.py`, `tests/test_nutrients.py`, `tests/test_targets.py` si existe (si no, en `tests/test_nutrients.py`)
- Create: `tests/fixtures/usda_mini/` (tres CSV recortados: `food.csv`, `nutrient.csv`, `food_nutrient.csv` con dos alimentos)

**Interfaces:**
- Produces: campo nuevo `usda_nbrs: tuple[int, ...] = ()` en `Nutrient` (números de nutriente USDA en orden de preferencia) y cuatro nutrientes nuevos en `NUTRIENTS`:
  - `ala_g`, "Ácido alfa-linolénico (ALA)", g, `usda_nbrs=(851, 619)`
  - `la_g`, "Ácido linoleico", g, `usda_nbrs=(675, 618)`
  - `vit_k_ug`, "Vitamina K", µg, `usda_nbrs=(430,)`
  - `colina_mg`, "Colina", mg, `usda_nbrs=(421,)`
- Produces: `source_col(key: str) -> str` en `nutrients.py` → `f"s_{key}"`.
- Produces: `usda.fetch_sr_legacy(cache_dir: Path, session=None) -> Path` (descarga y descomprime el zip de SR Legacy en CSV a `data/raw/usda/`; con caché) y `usda.load_values(csv_dir: Path) -> pd.DataFrame` (índice `fdc_id`, columna `descripcion`, una columna `n_<clave>` por nutriente con `usda_nbrs`, `NaN` si no hay dato; el primer número de `usda_nbrs` con dato gana).
- Produces en `data/targets_efsa.json`: `ala_g` `{"kind": "pct_energia", "kcal_por_g": 9, "min": 0.005, "fuente": "EFSA AI 0,5 % E"}`; `la_g` `{"kind": "pct_energia", "kcal_por_g": 9, "min": 0.04, "fuente": "EFSA AI 4 % E"}`; `vit_k_ug` `{"min": {"por_kg": 1}, "fuente": "EFSA AI filoquinona 1 µg/kg"}`; `colina_mg` `{"min": 400, "fuente": "EFSA AI adultos"}`.

- [ ] **Step 1: Tests que fallan**

- `tests/test_usda.py::test_load_values`: con `tests/fixtures/usda_mini/`, un alimento con 851 y 619 toma el 851; otro solo con 618 toma ese para `la_g`; colina ausente → `NaN`.
- `tests/test_nutrients.py::test_nutrientes_nuevos`: las cuatro claves están en `BY_KEY` con su `usda_nbrs`; `source_col("ala_g") == "s_ala_g"`.
- Test de objetivos: `default_constraints(Profile("m", 35, 60.0))` incluye `vit_k_ug` con `min == 60.0` y `ala_g` con `kind == "pct_energia"`.

- [ ] **Step 2: Comprobar que fallan**

Run: `uv run pytest tests/test_usda.py tests/test_nutrients.py -q`
Expected: FAIL

- [ ] **Step 3: Implementar**

`nutrients.py`, `targets_efsa.json` y `sources/usda.py`. La URL del zip se toma de la página de descargas de FoodData Central (https://fdc.nal.usda.gov/download-datasets) y se comprueba antes de fijarla en el código. En `food_nutrient.csv` el nutriente va por id interno: se une con `nutrient.csv` por `id` para leer `nutrient_nbr`. Que las etiquetas de Mercadona no lean estos cuatro: en `sources/etiqueta.py`, añadirlos a la exclusión de `MICROS` junto a `sodio_mg`, `cloruro_mg` y `epa_dha_mg`, para no invalidar la caché de etiquetas.

- [ ] **Step 4: Comprobar que pasan**

Run: `uv run pytest -q && uv run ruff check . && uv run mypy`
Expected: todo en verde

- [ ] **Step 5: Emparejar BEDCA ↔ USDA**

`scripts/emparejar_usda.py`: para cada fila de `data/alimentos.csv` sin `usda_fdc_id`, pide a `claude -p` (esquema JSON `{"consulta": str}`) una descripción en inglés al estilo SR Legacy ("Lentils, mature seeds, raw"), busca con `rapidfuzz.process.extract` (`token_set_ratio`) entre las descripciones de `load_values` y escribe la mejor en `usda_fdc_id`/`usda_desc` con su puntuación en la salida. Caché por `bedca_id` en `data/raw/usda/emparejar/`. Añadir el paso de descarga a `optidieta fetch`, con dos opciones: `--sin-usda` lo salta y `--solo-usda` hace solo ese paso.

Run: `uv run optidieta fetch --solo-usda && uv run python scripts/emparejar_usda.py`
Expected: `emparejados: 161, puntuación < 80: N`. Revisar a mano los de puntuación baja y cualquier `usda_desc` que no sea el mismo alimento en el mismo estado (crudo/cocido); vaciar `usda_fdc_id` si no hay equivalente.

- [ ] **Step 6: Commit**

```bash
git add src/optidieta/nutrients.py src/optidieta/sources/usda.py src/optidieta/sources/etiqueta.py src/optidieta/cli.py data/targets_efsa.json data/alimentos.csv scripts/emparejar_usda.py tests/
git commit -m "feat(datos): ALA, linoleico, vitamina K y colina desde USDA SR Legacy"
```

### Task 5: Conservación y vida útil

**Files:**
- Create: `config/conservacion.toml`, `src/optidieta/conservacion.py`
- Test: `tests/test_conservacion.py`

**Interfaces:**
- Produces: `TIPOS = ("fresco", "refrigerado", "congelado", "conserva", "seco")`.
- Produces: `load_conservacion(path: Path) -> dict[int, tuple[str, int]]` (subcategoría → tipo y días).
- Produces: `conservacion(p: MercaProduct, tabla: dict[int, tuple[str, int]]) -> tuple[str, int]`. Si el nombre normalizado contiene "congelad" → `("congelado", 90)`; si contiene "fresc" y la subcategoría es 72 (leche) → `("refrigerado", 5)`; si la subcategoría no está en la tabla → `("refrigerado", 5)`.

Valores de `config/conservacion.toml` (días desde la compra):

| Subcategorías | Tipo | Días |
|---|---|---|
| 31 Pescado fresco, 32 Marisco | fresco | 2 |
| 37, 38, 40, 42, 44 carnes | fresco | 3 |
| 28 Lechuga y ensalada | fresco | 4 |
| 27 Fruta, 29 Verdura | fresco | 7 |
| 59 Pan de horno | fresco | 2 |
| 53 Queso untable y fresco, 36 Salazones y ahumados | refrigerado | 10 |
| 103, 104, 109 yogures, 106 postres de soja | refrigerado | 14 |
| 77 Huevos | refrigerado | 21 |
| 54, 56 quesos curados, lonchas y rallado; 75 Mantequilla | refrigerado | 30 |
| 72 Leche y bebidas vegetales (UHT) | conserva | 90 |
| 60 Pan de molde, 62 Pan tostado y rallado | seco | 14 |
| 34, 145, 149 congelados | congelado | 90 |
| 122, 123, 126, 127, 129 conservas y caldos; 135 Aceitunas | conserva | 365 |
| 112, 115, 118, 120, 121, 133, 69, 78, 89, 90 secos, aceite, especias | seco | 365 |

- [ ] **Step 1: Tests que fallan**

`test_por_subcategoria` (subcategoría 31 → `("fresco", 2)`), `test_congelado_por_nombre` (subcategoría 29, "Judías verdes congeladas" → `("congelado", 90)`), `test_leche_fresca` (72, "Leche fresca entera" → `("refrigerado", 5)`), `test_desconocida` (subcategoría 999 → `("refrigerado", 5)`), `test_tabla_real` (carga `config/conservacion.toml`; todas las subcategorías de `config/subcategorias.toml` tienen entrada y todos los tipos están en `TIPOS`).

- [ ] **Step 2: Comprobar que fallan**

Run: `uv run pytest tests/test_conservacion.py -q`
Expected: FAIL

- [ ] **Step 3: Implementar**

- [ ] **Step 4: Comprobar que pasan**

Run: `uv run pytest -q && uv run ruff check . && uv run mypy`
Expected: todo en verde (`test_tabla_real` puede pedir entradas para subcategorías que añade Task 7: añadirlas aquí ya, son las de la tabla)

- [ ] **Step 5: Commit**

```bash
git add config/conservacion.toml src/optidieta/conservacion.py tests/test_conservacion.py
git commit -m "feat(datos): conservación y días de vida útil por subcategoría"
```

### Task 6: Catálogo con el contrato nuevo

**Files:**
- Create: `src/optidieta/catalog_schema.py`
- Modify: `src/optidieta/catalog.py`, `src/optidieta/estimate.py`, `src/optidieta/cli.py` (`cmd_build`), `config/subcategorias.toml`
- Test: `tests/test_catalog.py`, `tests/test_catalog_schema.py`

**Interfaces:**
- Consumes: `package_grams` (Task 1); `parse_alergenos`, `etiqueta_sin_gluten`, `etiqueta_sin_lactosa` (Task 2); `Alimento`, `load_alimentos`, `grupo_producto` (Task 3); `usda.load_values`, `source_col` (Task 4); `conservacion`, `load_conservacion` (Task 5).
- Produces: `catalog_schema.COLUMNS: dict[str, str]` (columna → tipo: `str`, `float`, `int`, `bool`) y `validate_catalog(df: pd.DataFrame) -> list[str]` (lista de problemas; vacía si el catálogo cumple). Columnas nuevas, además de las actuales:
  `tienda` (str, `"mercadona"`), `alimento_id` (int, `bedca_id`), `grupo` (str), `contaminantes` (str, separado por `,`), `envase_g` (float, `NaN` si no se sabe), `envase_precio` (float), `envase_aprox` (bool), `conservacion` (str), `vida_util_dias` (int), `ingredientes` (str), `alergenos` (str), `trazas` (str), `alergenos_desconocidos` (bool), `sin_gluten` (bool), `sin_lactosa` (bool), `precio_fecha` (str ISO), y `s_<clave>` (str, vacío si desconocido) por cada nutriente.
- Produces: `build_catalog(products, bedca, mapping, labels, merca_labels=None, *, alimentos: Mapping[int, Alimento], usda: pd.DataFrame | None, conservacion_tabla: Mapping[int, tuple[str, int]], un_ingrediente: set[int], precio_fecha: str) -> tuple[pd.DataFrame, BuildReport]`. `BuildReport` añade `sin_grupo: list[str]`, `sin_envase: list[str]`, `alergenos_desconocidos: list[str]`, `con_usda: int`, y su `texto()` los muestra.
- Produces: en `config/subcategorias.toml`, una lista `un_ingrediente` con las subcategorías de productos de un solo ingrediente: 27, 28, 29, 31, 32, 37, 38, 40, 42, 77, 133.

Reglas de alérgenos por producto:

- Si el producto declara (texto de ingredientes o alérgenos): `alergenos` = `contiene`, `trazas` = `trazas`.
- Si no declara y su subcategoría está en `un_ingrediente`: `alergenos` = los del alimento genérico; `alergenos_desconocidos = False`.
- Si no declara y no está: `alergenos_desconocidos = True`.
- `sin_gluten` = no desconocido y `gluten` ni en `alergenos` ni en `trazas`, o bien `etiqueta_sin_gluten`.
- `sin_lactosa` = `etiqueta_sin_lactosa`, o bien no desconocido y `leche` no en `alergenos`.

- [ ] **Step 1: Tests que fallan**

En `tests/test_catalog.py` (los tests existentes pasan los parámetros nuevos con valores vacíos o mínimos):
- `test_envase_y_conservacion`: producto de 0,5 kg en subcategoría 120 → `envase_g == 500.0`, `envase_precio == precio_envase`, `conservacion == "seco"`.
- `test_sin_envase_se_informa`: producto `ud` sin `g_por_unidad` → `envase_g` es `NaN` y su id está en `rep.sin_envase`.
- `test_compuesto_sin_alergenos`: subcategoría 117, textos vacíos → `alergenos_desconocidos`, `not sin_gluten`, `not sin_lactosa`, id en `rep.alergenos_desconocidos`.
- `test_un_ingrediente_hereda`: merluza en subcategoría 31, textos vacíos, alimento con `alergenos={"pescado"}` → `alergenos == "pescado"`, `sin_gluten`, `sin_lactosa`.
- `test_sin_grupo`: `bedca_id` ausente de `alimentos` → `grupo == "sin_grupo"`, id en `rep.sin_grupo`.
- `test_usda_rellena_solo_desconocidos`: USDA da `vit_k_ug = 5` y `energia_kcal` no está en USDA → `s_vit_k_ug == "usda"`, `rep.con_usda == 1`; si la etiqueta de Mercadona trae `vit_k_ug`, gana la etiqueta y `s_vit_k_ug == "mercadona"`.
- `test_procedencia`: un nutriente de BEDCA → `s_ == "bedca"`; uno rellenado por mismo nombre → `"bedca_mismo_nombre"`; uno de `fill_estimates` → `"estimado"`; uno desconocido → `""` y `k_` falso.

En `tests/test_catalog_schema.py`: `test_valida_catalogo_correcto` (un catálogo de `build_catalog` con un producto → `[]`), `test_detecta_columna_que_falta` (se quita `grupo` → un problema que menciona `grupo`), `test_detecta_tipo` (`envase_g` como texto → un problema).

- [ ] **Step 2: Comprobar que fallan**

Run: `uv run pytest tests/test_catalog.py tests/test_catalog_schema.py -q`
Expected: FAIL

- [ ] **Step 3: Implementar**

`catalog_schema.py`; `build_catalog` rellena las columnas nuevas y `s_<clave>` en cada punto donde hoy pone `k_<clave> = True`; `fill_estimates` pone `s_ = "estimado"` en lo que estime. `cmd_build` carga alimentos, USDA (si existe `data/raw/usda/`), conservación y `un_ingrediente`, lee la fecha de `data/raw/mercadona/fetched_at.txt`, llama a `validate_catalog` y aborta con los problemas si la lista no está vacía.

- [ ] **Step 4: Comprobar que pasan, también la app antigua**

Run: `uv run pytest -q && uv run ruff check . && uv run mypy`
Expected: todo en verde, incluidos `tests/test_app.py` y `tests/test_optimizer.py` sin cambios en sus aserciones

- [ ] **Step 5: Commit**

```bash
git add src/optidieta/catalog_schema.py src/optidieta/catalog.py src/optidieta/estimate.py src/optidieta/cli.py config/subcategorias.toml tests/
git commit -m "feat(datos): catálogo con envases, alérgenos, grupos, conservación y procedencia"
```

### Task 7: Productos que piden las recetas

**Files:**
- Modify: `config/subcategorias.toml` (`include`), `scripts/revisar_mapping.py` (reglas), `data/mapping.csv`
- Test: `tests/test_mapping.py` si las reglas nuevas tocan funciones probadas; si no, la comprobación es `revisar_mapping.py --check`

Añadir a `include`: 115 Especias, 129 Sopa y caldo, 62 Pan tostado y rallado, 90 Mermelada y miel, 36 Salazones y ahumados, 135 Aceitunas y encurtidos, 56 Queso lonchas, rallado y en porciones, 109 Yogures griegos.

Las reglas de exclusión de procesados no deben excluir: tomate triturado y frito, caldo de verduras, pollo o pescado, legumbre cocida en bote, pan rallado, especias secas, vinagre, bacalao salado. Cada especia se empareja con su alimento BEDCA si existe (pimentón, comino, canela, orégano, pimienta) o con el más cercano; si no hay ninguno razonable, se excluye.

- [ ] **Step 1: Descargar**

Run: `uv run optidieta fetch --sin-usda`
Expected: termina sin errores; nuevos `product_*.json` en `data/raw/mercadona/` (unos minutos, 1 s por producto)

- [ ] **Step 2: Proponer y aplicar reglas**

Run: `uv run optidieta propose && uv run python scripts/revisar_mapping.py`
Expected: `sin regla: N`. Añadir reglas hasta `sin regla: 0`; revisar que los productos de la lista de arriba quedan con `excluir = no`.

- [ ] **Step 3: Completar alimentos genéricos nuevos**

Run: `uv run python scripts/proponer_alimentos.py && uv run python scripts/emparejar_usda.py`
Expected: filas nuevas en `data/alimentos.csv`; revisarlas a mano como en Task 3 y Task 4 hasta `sin grupo: 0`.

- [ ] **Step 4: Construir y comprobar**

Run: `uv run optidieta build && uv run pytest -q && uv run ruff check . && uv run mypy`
Expected: el informe lista `Sin grupo: 0`; tests en verde

- [ ] **Step 5: Commit**

```bash
git add config/subcategorias.toml scripts/revisar_mapping.py data/mapping.csv data/alimentos.csv
git commit -m "feat(datos): especias, caldos y otros productos que piden las recetas"
```

### Task 8: Auditoría del catálogo

**Files:**
- Create: `src/optidieta/auditoria.py` (funciones) y `scripts/auditar_catalogo.py` (solo argumentos y escritura de ficheros)
- Modify: `.gitignore` (añadir `data/auditoria/`)
- Test: `tests/test_auditoria.py`

**Interfaces:**
- Produces: `muestra(cat: pd.DataFrame, n: int, seed: int) -> pd.DataFrame` (filas al azar reproducibles; columnas `id`, `nombre`, `foto`, `fuente_etiqueta`, `energia_kcal`, `proteina_g`, `grasa_g`, `hidratos_g`, `sal_g` (= sodio × 2,5 / 1000), `envase_g`, `envase_precio`, `grupo`, `alergenos`, `correcto`, `nota`; `correcto` y `nota` vacías).
- Produces: `resumen(revisada: pd.DataFrame) -> dict[str, float]` con `revisados`, `errores`, `tasa_error` (solo filas con `correcto` en `sí`/`no`).
- CLI del script: `--n 100 --seed 0` escribe `data/auditoria/muestra.csv` y `data/auditoria/muestra.html` (foto de `data/raw/etiquetas/<id>.jpg` junto a los valores, una tarjeta por producto); `--resumen` lee el CSV rellenado e imprime el resumen.

- [ ] **Step 1: Tests que fallan**

`test_muestra_reproducible` (mismo `seed` → mismos ids; `n` mayor que el catálogo → todo el catálogo), `test_resumen` (3 filas: `sí`, `no`, vacía → `revisados == 2`, `errores == 1`, `tasa_error == 0.5`).

- [ ] **Step 2: Comprobar que fallan**

Run: `uv run pytest tests/test_auditoria.py -q`
Expected: FAIL

- [ ] **Step 3: Implementar** `muestra` y `resumen` en `src/optidieta/auditoria.py`; el test las importa de ahí.

- [ ] **Step 4: Generar la muestra**

Run: `uv run pytest -q && uv run python scripts/auditar_catalogo.py --n 100 --seed 0`
Expected: tests en verde; `data/auditoria/muestra.html` con 100 tarjetas. La revisión la hace el usuario; el plan no espera a que termine.

- [ ] **Step 5: Commit**

```bash
git add src/optidieta/auditoria.py scripts/auditar_catalogo.py .gitignore tests/test_auditoria.py
git commit -m "feat(datos): muestra para auditar el catálogo a mano"
```

### Task 9: Cierre de la capa de datos

**Files:**
- Modify: `docs/HANDOFF.md`

- [ ] **Step 1: Regenerar y comprobar de punta a punta**

Run: `uv run optidieta build && uv run python scripts/probar_dietas.py && uv run pytest -q && uv run ruff check . && uv run mypy`
Expected: `build` sin problemas de esquema; `probar_dietas.py` sigue dando una omnívora factible (el coste puede cambiar por los nutrientes nuevos: anotar el valor nuevo y por qué); todo en verde

- [ ] **Step 2: Comprobar que la app antigua arranca con el catálogo nuevo**

Copiar `data/estado.json`, arrancar `uv run streamlit run app.py --server.port 8599`, cargar la página, pararla en un comando aparte y comprobar que `data/estado.json` no ha cambiado (`cmp`).

- [ ] **Step 3: Actualizar `docs/HANDOFF.md`**

Columnas nuevas del catálogo, `data/alimentos.csv`, la fuente USDA, conservación, alérgenos, auditoría pendiente de revisión, cifras nuevas de `probar_dietas.py`, y que el siguiente plan es el recetario.

- [ ] **Step 4: Commit**

```bash
git add docs/HANDOFF.md
git commit -m "docs: handoff tras la capa de datos"
```

---

## Planes siguientes (se escribirán al terminar este)

1. **Recetario.** `optidieta recetas`: descarga de Canal Salut y recetarios ASPCAT y del conjunto RecetasDeLaAbuela; normalización con `claude -p` (gramos por ración con la tabla de raciones de la UCM, alimento genérico, papel de cada ingrediente, tiempos, días en nevera, franjas, dietas); grupos de equivalentes en `config/`; validación automática, cola de revisión, informe de cobertura por dieta y temporada.
2. **Modelo semanal.** Valores EFSA de niños y adolescentes; modelo conjunto sobre recetas con envases, presupuesto (frescos enteros, larga duración por uso), nutrientes por persona, grupos, contaminantes, tiempo, caducidad, restricciones estrictas y adaptables; medición en los tres casos; dos etapas solo si pasa de 5 s; precios sombra e informe de bloqueo; test que compara ambos métodos.
3. **App.** FastAPI + Jinja2 + HTMX + SQLite: hogar, generar, semana, receta, lista, resumen, exportar; retirada de Streamlit.
4. **Casos de referencia e informe para el dietista.** Tres hogares con cada restricción, MEDAS, tasas de error de datos y recetas, supuestos.
