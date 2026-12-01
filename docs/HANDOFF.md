# Handoff: Optidieta

Estado a 2026-11-30. Repo en `~/optidieta`, rama `poc` (sale de `main`), con remoto privado en GitHub (`feal-ca/optidieta`). 275 tests en verde (`uv run pytest`); ruff y mypy limpios.

**Rumbo nuevo (2026-11-30):** el proyecto pasa a prueba de concepto académica: menú semanal con recetas, lista de la compra en envases y resumen nutricional para enseñar a un dietista. Diseño: `docs/superpowers/specs/2026-11-30-optidieta-poc-design.md`. Planes: `docs/superpowers/plans/`. Hecho: la capa de datos y el recetario (rama `recetario`; abajo). Siguiente: el modelo semanal.

El trabajo del 2026-11-23 está en commits separados por tema. El 2026-11-24 se hizo una auditoría: escritura atómica en las cachés (`fsutil.write_atomic`), `load_state` acota los valores a los rangos de los widgets, la tabla del catálogo cambia de clave al filtrar, y ruff y mypy en el grupo dev.

## Qué es

Herramienta local en Python que calcula la dieta diaria más barata que cumple unos objetivos nutricionales con productos de Mercadona (tienda `bcn1`, Barcelona). Replica la idea del Nutrient Optimizer de Right of the Bell (rightofthebell.com/nutrient), cuyo código no es público.

El usuario la quiere para planificar comida barata, con filtros vegetariano y vegano. Más adelante quiere sacar menús o recetas semanales del resultado, y quizá añadir Lidl o Carrefour. `data/estado.json` guarda su perfil; ese archivo es suyo y no se toca en las pruebas (hacer copia y comparar).

Arranque: `uv run streamlit run app.py` (http://localhost:8501). Streamlit no recarga los módulos `optidieta.*`: tras cambiar código hay que reiniciar el servidor.

## Cómo funciona

```
optidieta fetch     → data/raw/             Mercadona (precios), BEDCA (nutrientes), Open Food Facts, con caché
scripts/revisar_mapping.py → data/mapping.csv   producto Mercadona ↔ alimento BEDCA, por reglas
optidieta etiquetas → data/raw/etiquetas/   foto trasera de Mercadona leída con `claude -p` (suscripción, Haiku)
optidieta build     → data/catalog.parquet  une todo: €/100 g comestibles, nutrientes, flags de dieta, estimaciones
app.py              → Streamlit, una página: barra lateral (dieta, perfil, requisitos extra) y resultados
```

| Módulo | Qué hace |
|---|---|
| `nutrients.py` | Registro de 32 nutrientes: clave, unidad, `c_id` de BEDCA (con factor y suma opcionales) y campo de OFF |
| `sources/bedca.py` | API XML de BEDCA y limpieza |
| `sources/mercadona.py` | API no oficial `tienda.mercadona.es/api` con caché y reintentos |
| `sources/off.py` | Etiqueta por EAN en Open Food Facts |
| `sources/etiqueta.py` | Foto trasera (perspectiva 9) → `claude -p` con `--json-schema`; caché por producto |
| `pricing.py`, `diet.py` | €/100 g comestibles y flags vegetariano/vegano |
| `mapping.py` | Propuesta difusa y fusión de `mapping.csv` (las filas `revisado=sí` no se pisan) |
| `catalog.py` | Une las fuentes. Prioridad: etiqueta de Mercadona > OFF > BEDCA. Completa huecos con otros ids BEDCA del mismo nombre |
| `estimate.py` | Rellena grasa, saturada y azúcares por mediana de subcategoría o categoría; EPA+DHA = 0 en veganos; columna `estimados` |
| `targets.py` + `data/targets_efsa.json` | Objetivos EFSA por sexo, edad y peso; `apply_margin` (margen de seguridad) y `for_diet` (apaga lo que exige pescado) |
| `optimizer.py` | LP con `scipy.linprog` (HiGHS) que minimiza precio o peso de compra; número de alimentos (objetivo o máximo) con `scipy.optimize.milp`. Si no es factible, un LP elástico dice qué lo bloquea. Productos del mismo alimento BEDCA (o mismo nombre) cuentan como uno: se queda el formato más barato |
| `rangos.py`, `web/rangos.{js,css}` | Gráfico de nutrientes: datos puros (filas, aporte de alimentos, arrastre → objetivo) y componente `st.components.v2` |
| `state.py`, `ui.py`, `app.py` | Estado del usuario en `data/estado.json` e interfaz |

Diseño original: `docs/2026-11-22-optidieta-design.md`. Plan ejecutado: `docs/superpowers/plans/2026-11-22-optidieta.md`.

## La app

Todo está en una página, como pidió el usuario.

- Barra lateral: dieta; perfil; requisitos extra (máximo por alimento, margen de seguridad 0–30 %, interruptores para los objetivos apagados por defecto como azúcares u omega-3, y "Productos que no quiero").
- Arriba: coste, lista de alimentos (selección múltiple; botón para quitar los elegidos) y gráfico de barras. El desplegable "Barras" alterna entre gramos y "Quién aporta: X".
- Gráfico de nutrientes: cada uno en % de su referencia EFSA, banda verde con el rango sano, punto con el valor de la dieta. Arrastrar fija un mínimo (derecha) o un máximo (izquierda); doble clic en el nombre vuelve a EFSA; clic en el nombre cambia las barras a qué alimentos lo aportan. Con alimentos seleccionados, una barra azul muestra lo que aportan entre todos. ⚠ = falta el dato en algún alimento elegido; ≈ = hay estimación.
- Plegadas al final: tabla de nutrientes, editor de objetivos, catálogo con vetos y precios propios.
- En vegetariana y vegana, bajo el coste se avisa de que el precio no incluye el omega-3 y de cuánto costaría la omnívora con los mismos objetivos. El usuario vio la vegetariana más barata que la omnívora y lo señaló como un sinsentido; el aviso lo explica.

## Qué se minimiza

La barra lateral elige qué minimizar: precio, peso de compra o número de alimentos. Hay además un máximo de alimentos distintos (0 = sin límite).

- El peso es el de compra: legumbres, arroz y pasta cuentan en seco. Por eso la dieta de menos peso tira de leche en polvo, legumbre seca, frutos secos y sardinas.
- Coste (`coste_eur`) y peso (`peso_g`) son restricciones como un nutriente más (`targets.cap_constraints`), apagadas por defecto. En el gráfico van en el grupo "Límites", sin banda; su 100 % es lo mínimo posible con los objetivos actuales y sin topes. Arrastrar a la izquierda fija un tope.
- Si la dieta sería posible sin los topes, el LP elástico solo deja violar los topes, para que el aviso diga "Coste" o "Peso" y no un nutriente.
- Número de alimentos: primero el mínimo de alimentos, luego la más barata con ese número. El entero va con un 1 % de holgura (`MIP_GAP`) y tarda de 2 a 7 s; la app guarda en caché cada cálculo (`_solve`).
- Perfil por defecto, omnívora, 500 g por alimento: precio 1,84 €/día y 1.169 g; peso 655 g y 5,06 €/día; número de alimentos 3 (arroz integral, espinaca, sardinas) a 4,44 €/día; máximo de 6 alimentos 2,02 €/día. Con 1,25 veces el coste mínimo como tope, el peso baja a 723 g.

## Datos actuales

- 1.276 productos de 35 subcategorías. Entran 791 en el catálogo; 452 quedan fuera como procesados.
- Etiquetas: 610 productos usan la de la foto de Mercadona y 2 la de OFF; el resto, BEDCA. Se leyeron 727 fotos (64 productos no tienen foto trasera, casi todo fruta y verdura a granel). Coste equivalente de la suscripción: unos 0,83 $.
- OFF quedó a medias (485 de 1.239) por límites y un corte de red. Con las fotos ya casi no hace falta.
- `data/raw/` no está en git. Sí lo están `data/mapping.csv` y `data/targets_efsa.json`.
- Referencia (perfil por defecto de `probar_dietas.py`, 500 g por alimento, `uv run python scripts/probar_dietas.py`): omnívora 1,84 €/día (el omega-3 lo cubren 18 g de mejillón); vegetariana 1,83 €/día sin el objetivo de omega-3 (la omnívora en esas condiciones: 1,73); vegana no factible por B12 y vitamina D, factible con 1.000 g por alimento a 5,33 €/día. Antes de las etiquetas eran 3,13 y 6,03: la vitamina D de leches enriquecidas y margarinas no estaba en BEDCA.

## Decisiones tomadas

- La etiqueta de Mercadona manda en lo que declara, también en vitaminas y minerales de los enriquecidos. Lo que no declara sale de BEDCA. De OFF solo se usan macros.
- Una etiqueta se descarta si sus kcal no cuadran con sus macros (±20 %). La de OFF también si está fuera de ×3 respecto a BEDCA. La de Mercadona no: si no cuadra con BEDCA, lo sospechoso es el emparejamiento y `build` lo lista.
- Las etiquetas se leen con `claude -p` usando la suscripción del usuario, como pidió (nada de clave de API). La llamada va sin MCP, skills ni ajustes (`--strict-mcp-config --disable-slash-commands --setting-sources ""` y un `--system-prompt` corto); con el contexto normal costaba unas 90 veces más. No se usa `--bare` porque se salta el llavero y podría romper el login.
- Tesseract y OpenCV se descartaron: Tesseract lee "1,9 g" como "199" y pierde las filas blanco sobre negro, incluso con preprocesado.
- Un nutriente desconocido cuenta como 0 en el LP. Las estimaciones (≈) cuentan como dato.
- Huecos de BEDCA: primero, mediana de otros ids con el mismo nombre (mismo alimento, no estimación). Sardina y caballa en lata toman el EPA+DHA del crudo (`epa_equiv` en `catalog.py`, comprobado con USDA); el atún en lata no, porque el claro tiene unas 5 veces menos que el "Atún, crudo" de BEDCA.
- Omega-3 EPA+DHA (EFSA AI 250 mg/día) es un nutriente (`epa_dha_mg`, `c_id` 231 + 260, g → mg). Activo por defecto solo en omnívora. Se prefirió a "raciones de pescado" porque el modelo trabaja con nutrientes y la evidencia de pescado y de fruta y verdura es observacional (Aune 2017; ensayos de aceite de pescado como VITAL o STRENGTH sin beneficio en población general). El usuario eligió solo esta opción; el mínimo de fruta y verdura por grupo (OMS 400 g, AESAN ~700 g) quedó descartado.
- El margen de seguridad sube mínimos y baja máximos, salvo la energía y lo que el usuario haya movido. La banda verde sigue siendo EFSA; la raya negra es el objetivo real.
- En un LP de coste mínimo los nutrientes que cuestan dinero quedan justo en su límite. Para separarlos del borde está el margen de seguridad.
- El límite de azúcares (OMS, 10 % E) existe pero viene apagado.

## Peculiaridades de las fuentes

- **BEDCA:**
  - Repite alimentos con varios ids; no todos traen los mismos nutrientes (los ácidos grasos faltan a menudo).
  - "Judías blancas, cocidas" (id 2006) tiene valores de judía seca. Las alubias cocidas van a "Alubia blanca, en conserva".
  - Da EPA+DHA a nueces, cacahuete y aceite de girasol (seguramente ALA mal clasificado). En veganos se fuerza 0.
  - Muchos alimentos no traen energía (se calcula con 4/4/9/2), otros la dan en kJ, y algunos ids devuelven `<food/>` vacío. El cobre viene como µg con valores que son mg.
- **Mercadona:**
  - El precio de referencia puede ser por kg, L, "100 g", `dz` o `dc`. Un producto puede aparecer en dos subcategorías y en varios formatos con el mismo nombre.
  - La foto con `perspective` 9 es la etiqueta trasera (1.237 de 1.239 productos). Es el diseño impreso y se lee muy bien.
- **OFF:** limita pronto. Tiene errores claros (aceite de oliva con 6 g de hidratos, un queso con los valores de un aceite).
- **Streamlit:**
  - El gráfico es un `st.components.v2.component` con JS y CSS en línea (sin iframe ni npm). Eventos con `setTriggerValue`: `move`, `reset`, `pick`.
  - Un widget con `key` no se puede cambiar después de crearlo en la misma pasada: el clic en un nutriente se guarda en `_pick` y se aplica al selectbox en la siguiente.
  - Las tablas editables conservan ediciones entre reruns: se usan `editor_key()` y `reset_editors()`.
- **Entorno:** `pkill -f "streamlit run app.py"` dentro de un comando que contenga ese texto se mata a sí mismo (sale con código 144); lánzalo en un comando aparte. `optidieta fetch` aparece como proceso `optidieta`, no `python`.

## Capa de datos (2026-11-30)

El catálogo cumple un contrato (`catalog_schema.py`; `build` aborta si no). Columnas nuevas:

- Envase: `envase_g` (escurrido si la conserva lo da; huevos a 60 g), `envase_precio`, `envase_aprox`.
- `grupo` AESAN, `contaminantes` (`arsenico_arroz`, `mercurio`), `alimento_id` (BEDCA), de `data/alimentos.csv`. Esa tabla la propone `scripts/proponer_alimentos.py` y se revisa a mano (`revisado = sí`).
- `conservacion` y `vida_util_dias` por subcategoría (`config/conservacion.toml`).
- `alergenos`, `trazas`, `alergenos_desconocidos`, `sin_gluten`, `sin_lactosa` (`allergens.py`). Un alérgeno no declarado cuenta como ausente (reglamento 1169/2011); los productos de un solo ingrediente (`un_ingrediente` en `config/subcategorias.toml`) heredan los de su alimento; las trazas excluyen para alergias y gluten, no para lactosa.
- `s_<clave>`: procedencia de cada valor (`mercadona`, `off`, `bedca`, `bedca_mismo_nombre`, `usda`, `estimado`).
- `tienda`, `precio_fecha`, `ingredientes`.

Nutrientes nuevos de USDA SR Legacy (dominio público; `optidieta fetch --solo-usda`): ALA, ácido linoleico, vitamina K y colina. El emparejamiento BEDCA ↔ USDA está en `data/alimentos.csv` (`scripts/emparejar_usda.py` propone con `claude -p` + rapidfuzz; se revisó a mano). Cada objetivo de `targets_efsa.json` lleva su tipo EFSA (PRI, AI u otro). La colina es objetivo blando (`blando: true`, apagado en el LP diario): como mínimo estricto encarecía la vegana un 13 % y la llenaba de cebolla y coliflor. ALA, linoleico y vitamina K no cambian el coste.

Subcategorías nuevas para recetas: especias, caldos, pan tostado y rallado, mermelada y miel, salazones, aceitunas, quesos en lonchas y rallados, yogur griego. Vinagre y tomate frito ya no se excluyen. Hoy entran 956 productos; 18 tienen alérgenos desconocidos.

Auditoría: `scripts/auditar_catalogo.py --n 100 --seed 0` deja `data/auditoria/muestra.html` (foto + valores). **Pendiente de revisar por el usuario**; luego `--resumen` da la tasa de error para el informe del dietista.

`probar_dietas.py` tras la capa de datos: omnívora 1,79 €/día, vegetariana 1,80, vegana no factible por vitamina D (antes 1,84 / 1,83; bajan por los productos nuevos).

## Recetario (2026-11-30)

`optidieta recetas` construye el recetario que usará el modelo semanal. Cada receta queda en gramos por ración de alimentos genéricos de `data/alimentos.csv`, con el papel de cada ingrediente (núcleo, ajustable, opcional o sustituible), tiempos, días en nevera, franjas, tipo de plato, dietas y meses de temporada. El código está en el paquete `optidieta.recetas` y el plan en `docs/superpowers/plans/2026-11-30-recetario.md`.

Proceso:

1. Fuentes (`fuentes.py`): 108 recetas de Canal Salut, unas 238 de los recetarios PDF que enlaza la ASPCAT (troceados con `claude -p`) y 9.486 españolas de RecetasDeLaAbuela. El *Receptari de llegums* está detrás de un reto anti-bots y no se descarga; se puede dejar a mano en `data/raw/recetas/recetarios/legumbres.pdf`.
2. Preselección: entran todas las de la ASPCAT, todos los desayunos y meriendas y las `--n` mejor valoradas de la Abuela que pasan los filtros (≤90 min, ≤15 ingredientes, postres sencillos, sin duplicados).
3. Normalización (`normalizar.py`): `claude -p` con Haiku y esquema JSON, con caché por receta en `data/raw/recetas/norm/`. Lo fijo (alimentos, 756 medidas caseras de la UCM, grupos de equivalentes y reglas) va en el prompt de sistema. Si falta un alimento, el modelo lo nombra en lugar de inventarlo.
4. Tipo de plato (`clasificar.py`): se toma de la fuente cuando lo dice; si no, lo clasifica Haiku en lotes de 50.
5. Validación (`modelo.py`) y compilación (`recetario.py`): energía y gramos por ración según el tipo de plato, rangos y tiempos. Un opcional o un ingrediente de ≤3 g que falta se omite y queda en la columna `omitidos`. Las dietas y la temporada se derivan de los ingredientes (`derivar.py`).

Tablas revisables: `config/equivalentes.toml`; `config/temporada.toml`, con dos niveles (amplia y estricta) sacados del calendario del MAPA; `config/alias_alimentos.toml`, el nombre para recetas de los alimentos que cubren otro estado (la espinaca fresca usa el dato de la congelada); y `data/medidas_caseras.csv`, revisada fila a fila contra el PDF de la UCM.

Resultado: de 1.872 preseleccionadas salen 998 válidas, 831 en revisión y 43 que no son receta. Los gramos van en porción comestible, en crudo, como BEDCA y el catálogo; el modelo semanal pasa a peso de compra con la porción comestible de cada producto. Las recetas duplicadas entre fuentes se quitan al compilar.

Cobertura (5 dietas × 4 estaciones × comida o cena y desayuno o merienda, con temporada estricta): en comida y cena cuentan los platos únicos y los segundos, y en la vegana también los primeros con proteína vegetal (dos primeros hacen una comida); en desayuno y merienda, las recetas de desayuno. En las dietas estrictas solo cuentan las recetas con la dieta comprobada: 251 válidas llevan ingredientes omitidos y sus dietas van como "sin comprobar" (`dietas_sin_comprobar`). La columna `quitar_para` dice, por dieta, qué opcionales hay que quitar. Pasan 35 de 40 celdas; no llegan la vegana de comida y cena (25 a 33 de 40) y la vegana de desayuno o merienda en verano (9 de 10). El coste equivalente acumulado es de 4,99 $, pagado con la suscripción y no por API.

Salidas, que no se publican (están en `.gitignore`): `data/recetario.parquet`, `data/recetario_ingredientes.parquet` y, en `data/revision_recetas/`, `cola.csv` con los motivos, `faltan.csv` con los alimentos que faltan por número de recetas, `muestra.html` y `muestra.csv`.

Camino A, decidido con el usuario: el catálogo se amplió con lo que pedían las recetas (salsas, charcutería, vino para cocinar, cacao soluble, tofu, nata, carne picada y hojaldre), y los emparejamientos aproximados pasaron al alimento exacto (dorada, rape, langostino, cilantro, menta, rúcula). Hay 1.771 productos, 1.172 incluidos, y `alimentos.csv` pasa de 208 a 237 alimentos.

El usuario decidió en esta etapa, y ya está en la spec, que comida y cena son un plato único o un primero y un segundo, con postre y pan opcionales; que el reparto de energía por franjas es blando (±10 puntos); y que la temporada se elige en la app (ignorar, amplia o estricta, por defecto estricta). Las fuentes globales (MyPlate, Food.com) quedan aparcadas.

Pendiente del recetario:
- Revisar la muestra en `data/revision_recetas/muestra.html`, anotar `correcto` y `nota` en `muestra.csv` y sacar la tasa de error con `optidieta recetas --resumen`.
- La cola sigue en torno al 44 %. Casi todo es una cola larga de alimentos sin dato en BEDCA o poco frecuentes (queso crema, caldo de pollo líquido, chocolate negro, leche condensada, leche de coco). Otra ronda del camino A la bajaría, aunque la cobertura ya no lo necesita.
- Haiku a veces deja como alimento que falta uno que sí está en la lista (el chorizo, en 12 recetas).
- Los productos nuevos no tienen leída la foto de su etiqueta: falta `optidieta etiquetas`.
- Los umbrales de energía por tipo de plato están puestos a ojo (`KCAL_TIPO` en `modelo.py`).
- Cobertura vegana: comida y cena con 25 a 33 de 40, desayuno o merienda en verano con 9 de 10. Opciones: priorizar en la preselección las recetas de la Abuela marcadas "Recomendada para veganos" (unas 460), revisar a mano las veganas con dietas sin comprobar, o una fuente de recetas veganas (Food.com, aparcada).
- Menores aplazados de la revisión final (detalle en el ledger `.superpowers/sdd/2026-11-30-recetario/progress.md`, que se borra al cerrar la rama; resumidos aquí): sin rango de gramos para desayuno, postre y guarnición (zumos de 900 g de melón por ración); sin comprobación textual de estado (seco frente a conserva); rape y salchicha fresca sin energía en BEDCA, igual que el brócoli; `--muestra` pide por red las secciones de Canal Salut; con menos de 20 fallos sueltos, `recetas` sobrescribe el recetario sin esas recetas; `hoja_verde` mezcla espinaca congelada y acelga cruda.
- Las llamadas a `claude -p` usan un límite de 300 s que no corre con el portátil suspendido: si se cierra la tapa a mitad, pueden quedar colgadas hasta un rato después de despertar.

## Pendiente

- `build` lista 6 emparejamientos a revisar (alcachofas, dos bebidas de almendra, queso fresco 0 %, 26775, 61288) y descarta 10 etiquetas cuyas kcal no cuadran.
- Las bebidas de almendra, avena y arroz usan los minerales de la bebida de soja de BEDCA.
- Atún en lata, gamba y bacalao sin dato de EPA+DHA (cuentan como 0). Huevos tampoco.
- Menores: un nutriente puede quedar justo bajo el mínimo al quitar porciones de menos de 1 g; un precio 0 tecleado se ignora sin avisar; la comparación con la solución anterior desaparece en la siguiente interacción.

Siguientes pasos probables:
1. El modelo semanal (spec, apartado 3) sobre `data/recetario.parquet` y el catálogo: comidas de plato único o primero y segundo, envases, presupuesto, grupos AESAN y reparto blando de energía por franjas.
2. "Alimentos que quiero": el contrario de los vetos, con gramos mínimos. Se propuso y el usuario no lo ha pedido aún.
3. Variedad: mínimo de alimentos o máximo por grupo.
4. Otros supermercados: una fuente que produzca `MercaProduct` (o un tipo común) y reglas propias.

## Verificación

```
uv run pytest                              # 275 passed
uv run ruff check . && uv run mypy         # sin errores
uv run python scripts/probar_dietas.py     # omnívora 1,79 · vegetariana 1,80 · vegana no factible
uv run python scripts/revisar_mapping.py   # "sin regla: 0"
uv run optidieta etiquetas                 # solo lee las que falten
uv run optidieta build                     # informe de incluidos, etiquetas, descartes y emparejamientos a revisar
uv run optidieta recetas --n 1500          # recetario y cobertura (con la caché, solo normaliza lo nuevo)
```

Para la interfaz, arrancar en otro puerto (`--server.port 8599`), copiar antes `data/estado.json` y comprobar después que no ha cambiado.
