# Recetario: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Construir de forma automática un recetario normalizado (gramos por ración, alimento genérico de cada ingrediente, papel del ingrediente, tiempos, días en nevera, franjas, dietas y temporada) desde recetas de la ASPCAT y de RecetasDeLaAbuela, con validación, cola de revisión e informe de cobertura.

**Architecture:** Paquete nuevo `optidieta.recetas` con módulos pequeños: modelo de datos y validación, fuentes (Canal Salut, recetarios PDF de la ASPCAT, RecetasDeLaAbuela), normalización con `claude -p` y esquema JSON (como `sources/etiqueta.py`, con caché por receta), dietas y temporada derivadas de los ingredientes, y compilación a `data/recetario.parquet` + `data/recetario_ingredientes.parquet`. Un subcomando `optidieta recetas` lo orquesta. Las tablas de apoyo revisables viven en `config/` y `data/`.

**Tech Stack:** Python 3.13, uv, pandas, pyarrow, requests, `pdftotext` (poppler), `claude -p` (suscripción, Haiku), pytest, ruff, mypy.

**Spec:** `docs/superpowers/specs/2026-11-30-optidieta-poc-design.md` (apartado "2. Recetario" y la cobertura de "Objetivo de tamaño").

## Global Constraints

- Llamadas a modelos de lenguaje solo por `claude -p` con `--strict-mcp-config --disable-slash-commands --setting-sources "" --no-session-persistence --json-schema`, modelo `haiku` por defecto, caché por elemento en `data/raw/recetas/`. Sin clave de API. Inyectable (`run=`) para los tests, como `etiqueta.read_label`.
- Las recetas normalizadas se guardan en castellano. Las de Canal Salut y los recetarios ASPCAT llevan `adaptada_de = "ASPCAT"` y el enlace al original en catalán.
- Toda cantidad o tiempo deducido por el modelo (no escrito en la fuente) lleva su marca: `g_estimado` por ingrediente, `tiempo_estimado` por receta.
- Cada ingrediente apunta a un `alimento_id` que existe en `data/alimentos.csv` (revisado). Si no hay alimento razonable, la receta va a la cola de revisión, nunca se inventa un id.
- Los grupos de equivalentes son una tabla revisable (`config/equivalentes.toml`); el modelo de lenguaje solo elige entre los grupos que existen.
- Papeles de ingrediente: `nucleo`, `ajustable`, `opcional`, `sustituible`. Rangos por defecto si el modelo no da otros: núcleo ±10 %; ajustable: aceite y grasas 5–15 g por ración, resto ±25 %.
- Franjas: `desayuno`, `comida`, `merienda`, `cena`.
- Los datos derivados de terceros no se publican: `data/raw/recetas/`, `data/recetario*.parquet` y `data/revision_recetas/` en `.gitignore`.
- Ruff y mypy limpios y `uv run pytest` en verde al final de cada tarea.

## Review Focus

1. Ingrediente que el modelo empareja con un `alimento_id` inexistente o con un alimento de otro tipo (lentejas → "Lenteja, en conserva" cuando la receta dice secas): la validación lo detecta y la receta va a revisión. (Test en Task 6.)
2. Receta sin raciones en la fuente ("para 4 personas" ausente): el modelo estima, `raciones_estimadas = True`, y los gramos por ración siguen siendo plausibles. (Test en Task 6.)
3. Ingredientes "al gusto" o sin cantidad (sal, pimienta, aceite "un chorrito"): papel `opcional` o `ajustable` con rango; nunca 0 g en un ingrediente de núcleo. (Test en Task 6.)
4. La misma receta en dos fuentes o dos veces en RecetasDeLaAbuela: se queda una (la de la ASPCAT si existe). (Test en Task 4.)
5. Receta vegetariana que lleva caldo de pollo o anchoas en un ingrediente secundario: la dieta se deriva de todos los ingredientes, incluidos los opcionales, salvo que el opcional se pueda quitar (entonces la receta es vegetariana sin él y lo dice). (Test en Task 5.)

---

### Task 1: Modelo de receta y validación

**Files:**
- Create: `src/optidieta/recetas/__init__.py`, `src/optidieta/recetas/modelo.py`
- Test: `tests/test_recetas_modelo.py`

**Interfaces:**
- Produces:
  - `PAPELES = ("nucleo", "ajustable", "opcional", "sustituible")`, `FRANJAS = ("desayuno", "comida", "merienda", "cena")`.
  - `@dataclass(frozen=True) class Ingrediente: texto: str; alimento_id: int; g_racion: float; papel: str; g_min: float; g_max: float; grupo_equiv: str = ""; g_estimado: bool = False`.
  - `@dataclass(frozen=True) class Receta: id: str; nombre: str; fuente: str; url: str; adaptada_de: str; raciones: int; raciones_estimadas: bool; ingredientes: tuple[Ingrediente, ...]; pasos: tuple[str, ...]; activo_min: int; total_min: int; tiempo_estimado: bool; nevera_dias: int; congelable: bool; franjas: frozenset[str]`.
  - `rango_por_defecto(papel: str, grupo: str, g: float) -> tuple[float, float]` con las reglas de Global Constraints (`grupo` es el AESAN del alimento).
  - `problemas(r: Receta, alimentos: Mapping[int, Alimento], kcal_100g: Mapping[int, float]) -> list[str]`: lista vacía si la receta es válida. Reglas: cada `alimento_id` existe; `papel` y `franjas` válidos; `g_min ≤ g_racion ≤ g_max`; ningún núcleo con 0 g; `grupo_equiv` vacío salvo en `sustituible`; `0 < activo_min ≤ total_min ≤ 600`; `1 ≤ raciones ≤ 20`; energía por ración (suma de `g_racion × kcal_100g / 100`) entre 150 y 1.000 kcal para comida/cena y entre 50 y 600 para desayuno/merienda; gramos totales por ración entre 100 y 900 para comida/cena.
- Consumes: `Alimento` de `optidieta.alimentos`.

- [ ] **Step 1: Tests que fallan**: `test_receta_valida` (lentejas guisadas con 4 ingredientes, ~500 kcal → `[]`), `test_alimento_inexistente` (id 999 → un problema que lo nombra), `test_nucleo_a_cero`, `test_energia_fuera_de_rango` (comida de 60 kcal → problema), `test_rango_por_defecto` (aceite `otra_grasa`/`aceite_oliva` ajustable → `(5, 15)`; verdura ajustable 200 g → `(150, 250)`; núcleo 80 g → `(72, 88)`), `test_tiempos` (activo 40 > total 30 → problema).
- [ ] **Step 2:** `uv run pytest tests/test_recetas_modelo.py -q` → FAIL (`ModuleNotFoundError`).
- [ ] **Step 3:** Implementar `modelo.py`.
- [ ] **Step 4:** `uv run pytest -q && uv run ruff check . && uv run mypy` → todo en verde.
- [ ] **Step 5:** Commit `feat(recetas): modelo de receta y validación`.

### Task 2: Tablas de apoyo: equivalentes, medidas caseras y temporada

**Files:**
- Create: `config/equivalentes.toml`, `config/temporada.toml`, `data/medidas_caseras.csv`, `src/optidieta/recetas/tablas.py`, `scripts/proponer_medidas.py`
- Test: `tests/test_recetas_tablas.py`

**Interfaces:**
- Produces: `load_equivalentes(path) -> dict[str, frozenset[int]]` (grupo → `bedca_id`s); `ValueError` si un id no está en `alimentos.csv` revisado o si los miembros no comparten grupo AESAN (`validar_equivalentes(eq, alimentos) -> list[str]`).
- Produces: `load_temporada(path, nivel="estricta") -> dict[int, frozenset[int]]` (`bedca_id` → meses 1–12) con `nivel` en `amplia` (nivel de comercialización mayor o menor) o `estricta` (solo mayor). Alimentos que no estén: todo el año.
- Produces: `load_medidas(path) -> pd.DataFrame` con columnas `alimento` (texto), `medida` (texto: "unidad mediana", "cucharada sopera", "ración"…), `gramos` (float).
- `config/equivalentes.toml` inicial (ampliable): `pescado_blanco` (merluza, bacalao, lubina…), `pescado_azul` (salmón, caballa, sardina, trucha), `legumbre_cocida` (garbanzo, alubia y lenteja en conserva), `legumbre_seca` (garbanzo, judía blanca, judía pinta, lenteja secos), `hoja_verde` (espinaca, acelga), `carne_blanca` (pollo, pavo), `pasta` (pasta cruda e integral), `arroz` (arroz e integral), `queso_curado` (curado, semicurado, manchego…), `fruto_seco` (almendra, avellana, nuez), `leche` (entera, semidesnatada, desnatada).
- `config/temporada.toml`: meses de las frutas y verduras frescas del catálogo según el calendario de temporada de frutas y hortalizas en España (fuente citada en el fichero). Congelados y conservas no llevan temporada porque su `alimento_id` es otro.
- `data/medidas_caseras.csv`: de la tabla de raciones estándar y medidas caseras de la UCM (https://www.ucm.es/idinutricion/file/tablas-de-raciones-estandar_web). `scripts/proponer_medidas.py` descarga el PDF, lo pasa por `pdftotext` y le pide a `claude -p` las filas `alimento;medida;gramos`; se revisan a mano contra el PDF.

- [ ] **Step 1: Tests que fallan**: `test_equivalentes_validos` (tabla real carga y `validar_equivalentes` devuelve `[]`), `test_equivalente_con_grupos_distintos` (merluza + pollo → problema), `test_temporada` (tabla real: tomate incluye 7 y no incluye 1 si así la fija la fuente; alimento ausente → `load_temporada` no lo trae), `test_medidas` (tabla real: "cebolla mediana" = 150 g, "garbanzo seco ración" = 80 g, "cucharada sopera aceite" existe).
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** Implementar `tablas.py`; escribir las dos tablas de `config/`; generar y revisar `data/medidas_caseras.csv` con el script.
- [ ] **Step 4:** Verde.
- [ ] **Step 5:** Commit `feat(recetas): equivalentes, temporada y medidas caseras`.

### Task 3: Fuentes ASPCAT

**Files:**
- Create: `src/optidieta/recetas/fuentes.py`
- Create: `tests/fixtures/canalsalut_amanida.html` (página real de "Amanida d'escarola, magrana i pinyons", guardada), `tests/fixtures/receptari_mini.txt` (dos recetas de un recetario tras `pdftotext`)
- Test: `tests/test_recetas_fuentes.py`

**Interfaces:**
- Produces: `@dataclass(frozen=True) class RecetaBruta: id: str; fuente: str; url: str; adaptada_de: str; nombre: str; raciones: int | None; ingredientes: tuple[str, ...]; pasos: tuple[str, ...]; duracion_min: int | None; franja_fuente: str; valoracion: float | None`.
- Produces: `canal_salut_enlaces(session=None) -> list[str]` (las tres secciones: primers-plats, segons-plats, postres; hoy 50 + 38 + 20) y `parse_canal_salut(html: str, url: str) -> RecetaBruta` (título, "Ingredients per a N persones", lista de ingredientes, "Elaboració"; id `aspcat:<slug>`; `franja_fuente` según la sección: primer/segon → comida, postres → merienda).
- Produces: `fetch_canal_salut(cache_dir: Path, session=None, delay: float = 1.0) -> list[RecetaBruta]` con caché de cada página.
- Produces: `RECETARIOS: dict[str, str]` (nombre → URL de los PDF enlazados desde Canal Salut: 100 receptes d'hivern, receptes d'estiu 2020, 24 receptes fàcils, receptari de llegums, receptari comunitari intercultural) y `trocear_recetario(texto: str, nombre: str, run=...) -> list[RecetaBruta]`: `claude -p` recibe el texto en trozos de ~8.000 caracteres y devuelve las recetas que contiene (`{nombre, raciones, ingredientes[], pasos[]}`), caché por trozo.

- [ ] **Step 1: Tests que fallan**: `test_parse_canal_salut` (fixture → nombre "Amanida d'escarola, magrana i pinyons", raciones 4, 7 ingredientes, 6 pasos, id `aspcat:amanida-escarola-magrana-pinyons-00001`), `test_trocear_recetario` (runner falso que devuelve dos recetas → dos `RecetaBruta` con `adaptada_de == "ASPCAT"`; la segunda llamada usa la caché y no llama al runner).
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** Implementar. HTML con `re`/`html.parser` de la biblioteca estándar (no añadir dependencias).
- [ ] **Step 4:** Verde.
- [ ] **Step 5:** Commit `feat(recetas): fuentes de la ASPCAT`.

### Task 4: RecetasDeLaAbuela y preselección

**Files:**
- Modify: `src/optidieta/recetas/fuentes.py`
- Create: `tests/fixtures/abuela_mini.csv` (8 filas reales recortadas: España y otros países, con y sin duración, un duplicado)
- Test: `tests/test_recetas_fuentes.py`

**Interfaces:**
- Produces: `ABUELA_URL = "https://huggingface.co/datasets/somosnlp/RecetasDeLaAbuela/resolve/main/recetasdelaabuela.csv"`, `fetch_abuela(cache_dir) -> Path`.
- Produces: `load_abuela(path: Path) -> list[RecetaBruta]`: solo `Pais == "España"`; `Duracion` "60 min"/"1h 30m" → minutos; `Comensales` o `Porciones` → raciones; `Tiempo` → `franja_fuente` (Desayuno → desayuno, Merienda → merienda, Plato principal/Entrante/Acompañamiento/Cena → comida); `Valoracion y Votos` → valoración; id `abuela:<Id>`; ingredientes partidos por comas fuera de paréntesis.
- Produces: `preseleccionar(recetas: list[RecetaBruta], n: int) -> list[RecetaBruta]`: descarta postres salvo los de fruta o lácteo sencillos, recetas de más de 90 min, de más de 15 ingredientes y sin duración ni raciones; quita duplicados por nombre normalizado (gana la ASPCAT, luego la de mayor valoración); ordena por valoración y devuelve `n`.

- [ ] **Step 1: Tests que fallan**: `test_load_abuela` (fixture → solo filas de España, "1h 30m" → 90, `franja_fuente` correcta), `test_preseleccion_duplicados` (misma receta en ASPCAT y abuela → se queda la ASPCAT), `test_preseleccion_filtros` (receta de 120 min y una de 20 ingredientes fuera).
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Verde.
- [ ] **Step 5:** Commit `feat(recetas): RecetasDeLaAbuela y preselección`.

### Task 5: Normalización con `claude -p`, dietas y temporada

**Files:**
- Create: `src/optidieta/recetas/normalizar.py`, `src/optidieta/recetas/derivar.py`
- Test: `tests/test_recetas_normalizar.py`, `tests/test_recetas_derivar.py`

**Interfaces:**
- Produces: `SCHEMA` (JSON) con los campos de `Receta` salvo `id`, `fuente`, `url`, `adaptada_de`; cada ingrediente con `alimento_id` como `enum` de los ids revisados de `alimentos.csv` y `grupo_equiv` como `enum` de los grupos de `equivalentes.toml` más `""`.
- Produces: `prompt(b: RecetaBruta, alimentos: Mapping[int, Alimento], medidas: pd.DataFrame) -> str`: pide traducir al castellano si hace falta, gramos por ración usando las medidas caseras (que van en el prompt en forma compacta `alimento | medida | g`), marcar `g_estimado` y `tiempo_estimado` cuando el dato no está en la fuente, papel de cada ingrediente, franjas plausibles, días en nevera y si se congela. Lista de alimentos como `id: nombre (grupo)`.
- Produces: `normalizar(b: RecetaBruta, alimentos, medidas, cache_dir: Path, run=_run_claude, model: str = "haiku") -> Receta | None` (None si el modelo dice que no es una receta cocinable); completa `g_min/g_max` con `rango_por_defecto` cuando el modelo no los da; caché `data/raw/recetas/norm/<id>.json`.
- Produces en `derivar.py`: `dietas(r: Receta, alimentos) -> frozenset[str]` ⊆ {`vegetariana`, `vegana`, `sin_gluten`, `sin_lactosa`}: un ingrediente `opcional` no impide la dieta (y `quitar_para(r, dieta)` devuelve la receta sin esos opcionales); `sin_gluten`/`sin_lactosa` miran los alérgenos del alimento genérico (el producto concreto lo resuelve el modelo semanal). `temporada(r: Receta, temporada: Mapping[int, frozenset[int]]) -> frozenset[int]`: intersección de los meses de sus ingredientes frescos no opcionales; todo el año si no tiene.

- [ ] **Step 1: Tests que fallan**: `test_normalizar_con_runner_falso` (runner devuelve un JSON válido → `Receta` con rangos completados; segunda llamada usa caché), `test_normalizar_no_receta` (runner devuelve `{"es_receta": false}` → None), `test_prompt_incluye_medidas_y_alimentos`, `test_dietas` (lentejas con chorizo opcional → vegetariana sí y `quitar_para` lo quita; con chorizo núcleo → no; con caldo de pollo núcleo → no vegetariana; pan → no `sin_gluten`), `test_temporada` (tomate + calabacín → intersección; solo legumbre seca → todo el año).
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** Implementar. `_run_claude` como en `etiqueta.py` (sin herramientas: el texto va en el prompt).
- [ ] **Step 4:** Verde.
- [ ] **Step 5:** Commit `feat(recetas): normalización, dietas y temporada`.

### Task 6: Compilación, cola de revisión y cobertura

**Files:**
- Create: `src/optidieta/recetas/recetario.py`
- Modify: `src/optidieta/cli.py` (subcomando `recetas`), `.gitignore`
- Test: `tests/test_recetario.py`

**Interfaces:**
- Produces: `compilar(recetas: list[Receta], alimentos, kcal_100g, temporada_tabla) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]`: tablas `recetas` (una fila por receta válida: id, nombre, fuente, url, adaptada_de, raciones, activo_min, total_min, tiempo_estimado, nevera_dias, congelable, franjas, dietas, meses_amplia, meses_estricta, kcal_racion), `ingredientes` (receta_id, orden, texto, alimento_id, g_racion, g_min, g_max, papel, grupo_equiv, g_estimado) y `revision` (receta_id, nombre, problemas).
- Produces: `cobertura(recetas_df) -> pd.DataFrame`: por dieta (`omnivora`, `vegetariana`, `vegana`, `sin_gluten`, `sin_lactosa`) × estación (invierno, primavera, verano, otoño, con la temporada estricta) × tipo (`comida_cena`, `desayuno_merienda`), número de recetas, con la columna `ok` según los mínimos de la spec (40 y 10).
- Produces: `optidieta recetas [--n 1500] [--workers 4] [--limit 0] [--model haiku]`: descarga fuentes, preselecciona, normaliza en paralelo (como `cmd_etiquetas`), compila a `data/recetario.parquet`, `data/recetario_ingredientes.parquet`, escribe `data/revision_recetas/cola.csv`, e imprime la tabla de cobertura y el coste equivalente.
- Produces: `optidieta recetas --muestra 30 --seed 0`: `data/revision_recetas/muestra.html` y `.csv` con N recetas válidas al azar (original y normalizada lado a lado; columnas `correcto`, `nota`) y, con `--resumen`, la tasa de error; reutiliza `auditoria.resumen` y `auditoria.puede_sobrescribir`.

- [ ] **Step 1: Tests que fallan**: `test_compilar_separa_validas_y_revision` (una válida y una con alimento inexistente → 1 fila en `recetas`, 1 en `revision`), `test_cobertura` (recetas sintéticas → `ok` falso donde faltan), `test_sin_raciones_estimadas` (Review Focus 2), `test_ingrediente_al_gusto` (Review Focus 3: sal sin cantidad → `opcional`, válida), `test_alimento_de_otro_estado` (Review Focus 1: legumbre seca emparejada con conserva y 80 g/ración → validación avisa por energía o por grupo de equivalentes incoherente).
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** Implementar y añadir `data/raw/recetas/`, `data/recetario*.parquet`, `data/revision_recetas/` a `.gitignore`.
- [ ] **Step 4:** Verde.
- [ ] **Step 5:** Commit `feat(recetas): recetario compilado, cola de revisión y cobertura`.

### Task 7: Ejecución real y revisión

- [ ] **Step 1:** `uv run optidieta recetas --limit 20` → sin errores; revisar a mano esas 20 (prompt y salida) y ajustar el prompt si hay fallos sistemáticos. Anotar los cambios en el ledger.
- [ ] **Step 2:** `uv run optidieta recetas --n 1500` (en segundo plano; Haiku, 4 hilos). Expected: tabla de cobertura impresa; recetas válidas ≥ 500; cola de revisión < 20 % de las normalizadas.
- [ ] **Step 3:** Si alguna celda de cobertura no llega al mínimo, ampliar la preselección para esa dieta o franja (`--n` mayor, o filtros de categoría "Recomendada para veganos/vegetarianos") y repetir solo lo que falte (la caché evita repetir).
- [ ] **Step 4:** `uv run optidieta recetas --muestra 30 --seed 0`; el usuario revisa la muestra cuando pueda.
- [ ] **Step 5:** Actualizar `docs/HANDOFF.md` (recetario, cifras de cobertura, coste, cola de revisión pendiente) y commit `docs: handoff tras el recetario`.
