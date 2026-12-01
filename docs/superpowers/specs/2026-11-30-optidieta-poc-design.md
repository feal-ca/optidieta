# Optidieta como prueba de concepto: diseño

Fecha: 2026-11-30. Sustituye como guía de trabajo al diseño del 2026-11-22, que describía una herramienta personal de dieta diaria.

## Qué es y por qué

Optidieta pasa de ser una herramienta personal a una prueba de concepto académica. Dado un hogar (quién come, con su edad, sexo y actividad), un presupuesto semanal y el tiempo que hay para cocinar, devuelve:

- un menú de la semana con recetas reales (desayuno, comida, merienda y cena), con cantidades y tiempo de preparación;
- la lista de la compra en envases enteros de Mercadona, con el precio total;
- un resumen que demuestra que el menú cubre las necesidades nutricionales de cada persona (EFSA) y las recomendaciones por grupos de alimentos de la AESAN, y que explica qué cuesta cada objetivo.

El primer público es un dietista. Tiene que poder juzgar el resultado como juzgaría un menú hecho por un colega. Más adelante podría enseñarse a cadenas de supermercados, pero eso no condiciona esta versión.

El usuario quiere ir más allá de "la dieta más barata": la referencia académica (revisiones de van Dooren 2018 y de aceptabilidad en optimización de dietas) dice que el problema abierto es que la gente coma lo que sale, no el cálculo de nutrientes. Por eso se optimiza sobre recetas y no sobre ingredientes sueltos.

## Objetivos

1. Un catálogo de productos con un esquema común preparado para varias tiendas, con la procedencia de cada valor nutricional (etiqueta, tabla genérica, estimación) y con los nutrientes que hoy faltan.
2. Un recetario normalizado (gramos por ración, alimento genérico de cada ingrediente, tiempos, días que aguanta en nevera, tipo de comida) construido de forma automática desde fuentes existentes y revisado por muestreo.
3. Un modelo semanal de programación entera que elige recetas por franja, permite pequeñas modificaciones de las recetas, compra envases enteros y respeta presupuesto, nutrientes por persona, grupos de alimentos, tiempo de cocina y caducidad.
4. Una app web mínima y usable en el móvil: configurar el hogar, generar la semana, ver menú, lista y resumen, y exportar.
5. Tres casos de referencia (estudiante, pareja, familia de cuatro con presupuesto ajustado) que se puedan enseñar a un dietista, con una puntuación independiente del modelo (MEDAS, adherencia a la dieta mediterránea).

## No objetivos (en esta versión)

- Otra tienda además de Mercadona. El esquema la permite; no se implementa.
- Modo "cambios en tu cesta habitual" (importar ticket y proponer sustituciones). Se deja para después; el modelo debe poder añadir un término de desviación respecto a una cesta dada sin rehacerse.
- Cuentas de usuario, despliegue público, varios usuarios simultáneos.
- Planes mensuales. Un presupuesto mensual se trata como cuatro semanas.
- Objetivo de riesgo de enfermedad (curvas GBD). Se descartó por evidencia observacional y por dar soluciones empatadas; los grupos de alimentos de la AESAN cumplen ese papel como restricciones.
- Embarazo, lactancia, menores de 4 años y enfermedades. La app lo dice al configurar el hogar.

## Anti-objetivos

- Un menú que cumple todos los números pero que un dietista o una familia no aceptaría: platos raros, cantidades absurdas, el mismo plato cinco veces.
- Valores inventados presentados como medidos. Toda estimación (nutriente imputado, tiempo estimado, cantidad deducida de "un chorrito") queda marcada y se puede ver.
- Publicar los datos extraídos de Mercadona o de BEDCA. El repositorio sigue privado; las condiciones de ambas fuentes solo permiten uso personal, educativo o no comercial.

## Restricciones

- Python 3.13 con `uv`; scipy/HiGHS como resolvedor (ya en uso; `milp` para enteros). Ruff y mypy limpios y tests en verde en cada paso.
- Las llamadas a modelos de lenguaje van por `claude -p` con la suscripción del usuario, como en `sources/etiqueta.py` (sin MCP, sin skills, `--json-schema`, caché por elemento). Nada de clave de API.
- Tienda `bcn1` (Barcelona). Los precios cambian: el catálogo guarda la fecha de descarga y la app la muestra.
- Licencias: BEDCA solo para uso educativo y no comercial sin autorización expresa, y prohíbe modificar sus valores; Mercadona limita el uso a fines personales; Open Food Facts es ODbL (atribución y compartir igual). CIQUAL 2025 (ANSES, licencia Etalab 2.0, 3.484 alimentos, 74 componentes) es el sustituto limpio si el proyecto deja de ser académico. El esquema debe permitir cambiar la tabla genérica sin tocar el resto.
- Un plan semanal debe resolverse en menos de 5 s en el portátil del usuario (60 s como límite duro).

## Enfoques considerados

### Interfaz

- **Elegido: FastAPI con HTML generado en el servidor (Jinja2) y HTMX, pensado primero para móvil e instalable como app web (PWA).** Todo en Python, páginas ligeras, sin cadena de compilación de JavaScript. El usuario lo eligió tras descartar Streamlit por rendimiento y uso en el móvil.
- FastAPI como API más un frontend React o Svelte: mejor techo de interacción, pero dos lenguajes y compilación; demasiado para una app básica.
- NiceGUI o Reflex: un solo lenguaje, pero en el móvil pesan tanto como Streamlit.

### Origen de las recetas

- **Elegido: dos fuentes con el mismo proceso de normalización.**
  - Núcleo avalado: recetas de la Agència de Salut Pública de Catalunya (Canal Salut: unos 50 primeros platos más segundos y postres, cada una con raciones y un comentario dietético; recetarios enlazados como "100 receptes d'hivern", el de verano y el de legumbres). Cantidades a veces vagas y sin tiempos.
  - Volumen: el conjunto RecetasDeLaAbuela (SomosNLP, Hugging Face, licencia OpenRAIL): 20.447 recetas de RecetasGratis y webs latinoamericanas, con duración, raciones, dificultad, tipo de plato y valoración. Se filtra por país España y por valoración. Los ingredientes son texto libre.
  - Para pasar medidas caseras a gramos, la tabla de raciones estándar y medidas caseras de la UCM (por ejemplo, garbanzo seco 80 g por ración, cebolla mediana 150 g, cucharada sopera de harina 10 g).
- Descartados: escribir recetas a mano (el usuario lo rechazó), conjuntos en inglés como Food.com (cocina estadounidense, un dietista español no reconoce esos menús) y recetas generadas por IA para cada cesta (nadie las avala). La generación por IA queda solo para huecos concretos y marcada como "generada".

### Cómo se unen menú y cesta

- **Elegido: un único modelo entero sobre recetas**, con modificaciones acotadas de cada receta (cantidades dentro de un rango, ingredientes opcionales, sustituciones por equivalentes). Es lo que hace el estudio de desperdicio alimentario de 2024 (Resources, Conservation & Recycling, S092134492400154X: una receta por día, envases reales, ±10 g por ingrediente), ampliado con sustituciones.
- Descartado: primero la cesta más barata y después recetas encima. La cesta puede no ser cocinable y las recetas pueden romper los objetivos.

## Diseño

### 1. Datos de productos

Esquema común por tienda (dataclasses o tablas parquet, a elección del constructor):

- `Producto`: tienda, id, nombre, categoría de la tienda, envase (gramos o mililitros netos, precio del envase, si es a granel o de peso variable), ingredientes (texto), conservación (fresco, refrigerado, congelado, conserva, seco) y días de vida útil tras la compra.
- `AlimentoGenérico`: id en la tabla genérica (BEDCA ahora), grupo de alimentos AESAN, etiquetas de contaminantes (arroz y derivados por arsénico inorgánico; pez espada, atún rojo, tiburón y lucio por mercurio) y nivel de procesamiento (NOVA si se conoce).
- `Composición`: valor por 100 g de cada nutriente con su fuente (`etiqueta`, `off`, `tabla`, `estimado`) y, si es estimado, el método.
- Emparejamiento producto ↔ alimento genérico: el actual `data/mapping.csv`, ampliado con el grupo AESAN que se deduce del alimento genérico.

Cambios respecto a hoy:

- Nutrientes nuevos con valor de referencia EFSA: ácido alfa-linolénico y ácido linoleico (como porcentaje de energía), vitamina K y colina. Se toman de la tabla genérica cuando existen; si la tabla no los tiene para un alimento, quedan como desconocidos, no como cero.
- Un valor desconocido sigue contando como 0 en los mínimos (no ayuda a cumplir), pero en los máximos el producto se marca y el resumen avisa si el plan depende de él.
- Ingredientes de cada producto: `sources/mercadona.py` ya descarga el detalle con `nutrition_information.ingredients`; se guardan. Sirven para detectar integral frente a refinado y aditivos.
- Vida útil: por defecto según conservación y subcategoría (tabla en `config/`), editable.
- Auditoría: un script elige 100 productos al azar y saca, para cada uno, la foto de la etiqueta y los valores del catálogo, para revisarlos a mano. El resultado (tasa de error) va al informe para el dietista.
- La exclusión actual de procesados se relaja para los que las recetas necesitan y tienen etiqueta (tomate triturado, caldo, legumbre cocida en bote).
- Productos preparados (decidido con el usuario): platos listos, salsas, cremas, gazpacho, hummus, congelados preparados. Entran en el catálogo emparejados, por reglas como el resto, con el plato genérico equivalente de BEDCA (tiene gazpacho, lasaña, canelones, croquetas, paella, pizza, ensaladilla, salsas, cremas…) y, donde BEDCA no lo tenga (hummus, pisto…), de CIQUAL (licencia Etalab, unos 3.400 alimentos con muchos platos preparados). La etiqueta del producto manda en lo que declara (energía, grasas, hidratos, azúcares, proteína, sal) y el plato genérico aporta vitaminas y minerales, igual que hoy con los básicos; si la energía de la etiqueta no cuadra con la del plato genérico, el emparejamiento va a revisión. Nada de esto pasa por Haiku. En el modelo semanal cada producto preparado es una "receta" de un solo producto con tiempo activo 0, que el optimizador puede elegir libremente; una penalización opcional por ultraprocesado (NOVA) existe como interruptor, apagada por defecto. Además, el recetario amplía los grupos de equivalentes con atajos (sofrito, tomate frito, caldo o legumbre de bote frente a hacerlos en casa).

### 2. Recetario

Proceso `optidieta recetas`, con caché por receta como el de etiquetas:

1. Descarga: páginas de Canal Salut y recetarios PDF de la ASPCAT; el conjunto RecetasDeLaAbuela filtrado.
2. Normalización con `claude -p` y un esquema JSON. Por receta:
   - nombre, fuente y URL, raciones;
   - ingredientes: alimento genérico, gramos por ración (usando la tabla de la UCM para medidas caseras), y un papel:
     - `núcleo`: cantidad fija con una tolerancia pequeña;
     - `ajustable`: rango en gramos por ración (aceite de 5 a 15 g, verduras ±25 %);
     - `opcional`: se puede quitar (especias, perejil, guarnición);
     - `sustituible`: pertenece a un grupo de equivalentes (pescado blanco: merluza, bacalao, abadejo, panga; legumbre cocida: garbanzo, alubia, lenteja; hoja verde: espinaca, acelga);
   - tiempo activo y tiempo total en minutos (del dato si la fuente lo trae; si no, estimado y marcado);
   - días que aguanta en nevera una vez hecho, y si se puede congelar;
   - franjas posibles (desayuno, comida, merienda, cena) y dietas compatibles (omnívora, vegetariana, vegana);
   - gramos por ración en porción comestible, en crudo (revisado con el usuario): la misma convención que BEDCA y el catálogo. El modelo semanal pasa a peso de compra con la porción comestible de cada producto (gramos comestibles / porción) y de ahí a envases;
   - tipo de plato (primero, segundo, unico, guarnicion, postre, desayuno), para componer comidas de primero y segundo. La validación de energía por ración depende del tipo: un primero de ensalada puede tener 80 kcal, un plato único no.
3. Validación automática: los gramos por ración en un rango razonable por tipo de plato, energía por ración plausible, todos los ingredientes emparejados con un alimento genérico del catálogo. Lo que falla va a una cola de revisión.
4. Revisión humana por muestreo: un informe con N recetas al azar para que el usuario las compruebe; el porcentaje de errores se apunta.

*Decisión del diseñador:* la receta normalizada se guarda en castellano, que es el idioma de la app y del informe; las de Canal Salut se marcan "adaptada de ASPCAT" con el enlace al original en catalán.

Los grupos de equivalentes son una tabla en `config/`, revisable, no algo que decida el modelo de lenguaje en cada receta.

Desayunos y meriendas: combinaciones sencillas (tostada con tomate y aceite, fruta y yogur, leche con cereales) que entran como recetas de tiempo casi nulo. Salen del mismo proceso o de una lista corta revisada.

Objetivo de tamaño: más que un número total importa la cobertura tras filtrar. Para cada dieta y restricción (omnívora, vegetariana, vegana, sin gluten, sin lactosa) y cada temporada debe haber al menos 40 recetas válidas de comida o cena y 10 de desayuno o merienda; con menos, la variedad y el coste empeoran. Se espera que eso pida entre 500 y 1.500 recetas normalizadas, con todas las de la ASPCAT que se puedan procesar. El recetario puede ser grande porque el modelo solo ve las 150 candidatas preseleccionadas. El proceso informa de la cobertura por filtro.

### 3. Modelo semanal

Horizonte de 7 días con cuatro franjas por día. Todo el hogar come el mismo menú; la ración de cada persona es proporcional a su energía de referencia, así que lo que come cada uno es una fracción fija del total y los objetivos por persona siguen siendo lineales.

Variables principales (la formulación conjunta; el apartado de rendimiento la parte en dos etapas: `y` y `c` son de la etapa de calendario, el resto de la de selección):

- `y[r,d,f]` binaria: la receta r se sirve el día d en la franja f.
- `c[r,d]` binaria: se cocina r el día d. Una cocción cubre servicios de r hasta `días en nevera` después (cocinar una vez para dos días). El tiempo activo cuenta solo al cocinar.
- `A[r,i]` continua: gramos de la semana del ingrediente i en la receta r, entre `mín_i × raciones_r` y `máx_i × raciones_r`, donde `raciones_r` es una expresión lineal de las `y`. Así las modificaciones de cantidad siguen siendo lineales.
- `x[k]` continua: gramos usados del producto k. Los ingredientes sustituibles reparten su cantidad entre los productos de su grupo.
- `n[k]` entera: envases comprados del producto k; `x[k] ≤ tamaño_k × n[k] + despensa_k`.

Restricciones:

- Composición de cada franja (revisado con el usuario): una comida o cena es un plato único, o un primero y un segundo; en las dos se puede añadir un postre (fruta o lácteo) y pan. En la dieta vegana (revisado con el usuario) una comida o cena también puede ser dos primeros si uno lleva proteína (legumbre, tofu o frutos secos en el núcleo), porque los platos únicos y segundos veganos son pocos. Un desayuno o una merienda es uno o dos elementos de desayuno (tostada y fruta, yogur y frutos secos). Cada receta del recetario lleva su `tipo_plato` (primero, segundo, unico, guarnicion, postre, desayuno) para formar estas combinaciones.
- Reparto de energía por franjas (revisado con el usuario): restricción blanda. Cada franja se acerca a su parte habitual de la energía del día (desayuno 20 %, comida 35 %, merienda 15 %, cena 30 %; tabla editable en `config/`) con un margen de ±10 puntos y una penalización por desviarse; evita cenas de 1.200 kcal sin hacer el plan imposible. La energía del día sigue siendo la restricción dura (±15 %).
- Franjas que el hogar no hace en casa (por ejemplo, comida entre semana del estudiante) se pueden desactivar. *Decisión del diseñador:* al desactivar una franja, los objetivos de ese día (energía, nutrientes y grupos) se reducen en la parte de energía que suele aportar esa franja según el reparto habitual en España (desayuno 20 %, comida 35 %, merienda 15 %, cena 30 %; tabla editable en `config/`). El resumen dice "cubre el X % de lo que se come en casa".
- *Decisión del diseñador:* las comidas y cenas son comunes al hogar; desayuno y merienda pueden tener añadidos por persona (un vaso de leche, una pieza de fruta, un puñado de frutos secos) para cubrir necesidades que no escalan con la energía, como el calcio de un adolescente o el hierro de una mujer. Los suplementos no entran en el modelo; si un objetivo solo se cumple con suplemento (B12 en dieta vegana), el resumen lo dice como recomendación en lugar de declarar el plan imposible.
- Presupuesto (decidido por el usuario): los productos frescos y refrigerados se cobran en envases enteros (`precio_k × n[k]`); los de larga duración (secos, conservas, congelados, aceite, especias) se cobran solo por lo que se usa (`precio_k × x[k] / tamaño_k`), aunque la lista de la compra siga diciendo cuántos envases comprar. También lo de la despensa cuenta en el presupuesto por lo que se gasta. El resumen avisa de que el ticket de esa semana puede no coincidir con el coste del plan y muestra los dos números. El inventario entre semanas queda para después.
- Nutrientes por persona: media semanal entre mínimo y máximo EFSA; la energía además dentro de ±15 % cada día para evitar días de festín y de ayuno.
- Grupos AESAN por semana (raciones convertidas a gramos): verduras, fruta, legumbres, cereales con preferencia integral, pescado, carne roja y procesada como máximo.
- Contaminantes: topes semanales por etiqueta (arroz, pescado grande).
- Tiempo: `Σ tiempo_activo_r × c[r,d] ≤ T_d`, con un límite entre semana y otro en fin de semana.
- Caducidad: lo que se compra se consume antes de su vida útil (los frescos de vida corta solo pueden usarse en los primeros días; supuesto: una compra al inicio de la semana).
- Variedad: una receta no más de dos veces por semana, salvo las de desayuno y merienda.

Objetivo: minimizar el coste más una penalización pequeña por modificar recetas respecto a sus cantidades originales y por repetir. Con presupuesto dado, el usuario ve el plan más barato que cumple todo; si sobra presupuesto, la app lo dice. Un modo alternativo ("aprovecha el presupuesto") maximiza la variedad y el margen sobre los mínimos de los grupos AESAN con el coste como restricción; el constructor decide si entra en esta versión.

Restricciones activables (pedido del usuario): cada bloque de restricciones se puede incluir o quitar de la optimización desde la app, con valores por defecto sensatos: cada nutriente por separado (mínimo y máximo, estricto o blando), los grupos AESAN (en bloque y uno a uno), los topes de contaminantes, el tiempo de cocina, la caducidad, la variedad y el presupuesto. El modelo recibe esa configuración como entrada; quitar un bloque no cambia la formulación del resto. El resumen dice qué se ha desactivado, para que un plan sin grupos AESAN no se presente como si los cumpliera.

Explicaciones: fijadas las binarias de la solución, se resuelve el problema lineal restante y se leen los precios sombra (`marginals` de HiGHS) del presupuesto, de cada nutriente y de cada grupo: "cumplir la vitamina D te cuesta 0,40 € a la semana".

Si no hay solución: el LP elástico que ya existe se extiende para decir qué bloquea (presupuesto, tiempo, un nutriente) y cuánto faltaría.

Rendimiento (decidido por el usuario): menos de 5 s por plan como objetivo y 60 s como límite duro. Se decide midiendo (acordado con el usuario):

1. Primero se construye el modelo conjunto descrito arriba y se mide en los tres casos de referencia. Si resuelve en menos de 5 s, se usa tal cual.
2. Solo si es más lento, se resuelve en dos etapas:
   - Selección: qué recetas entran en la semana y cuántas raciones de cada una, con cantidades ajustables, productos, envases, presupuesto, nutrientes semanales por persona, grupos AESAN, contaminantes y variedad. Todo el coste vive aquí.
   - Calendario: reparte las raciones entre días y franjas respetando el tiempo de cocina de cada día, cocinar una vez para varios días, la energía diaria y la caducidad. Solo comprueba que la semana cabe; no cambia el coste.
   - Si el calendario no cabe, se añade a la selección un corte que excluye exactamente esa selección y se repite; así la primera selección que cabe es la óptima del modelo conjunto. Solo tras varias vueltas se usan cortes más amplios (por ejemplo, limitar las recetas largas), que convergen antes pero pueden descartar el óptimo.
   - El coste de la primera selección es un mínimo: ningún plan válido puede costar menos. La app muestra la distancia entre el plan final y ese mínimo ("como mucho un 3 % por encima del mejor posible").
3. Un test permanente compara el modelo conjunto (con más tiempo) y el de dos etapas en los casos de referencia, para poder decirle al dietista cuánto se acercan los planes rápidos.

Antes de resolver se filtran las recetas por dieta, ingredientes vetados y temporada, y se preseleccionan unas 150 candidatas. La temporada es una opción del usuario con tres valores: ignorarla, amplia (el producto se comercializa ese mes) o estricta (solo los meses de mayor comercialización según el calendario del MAPA, que favorece la producción próxima). Por defecto, estricta. Holgura del 1–2 % y, al agotar el tiempo, la mejor solución encontrada.

Valores por defecto del hogar: tiempo activo de 30 min entre semana y 60 min en fin de semana; despensa básica marcada (sal, aceite de oliva, pimienta, especias comunes), que no se compra esa semana pero sí cuenta en el coste por lo que se usa. Lo que no esté en despensa se compra.

Restricciones de dieta (pedidas explícitamente por el usuario): vegetariana, vegana, sin gluten, sin lactosa, y alergias a frutos secos, huevo, pescado y marisco. Cada persona tiene las suyas. Se distinguen dos tipos (revisado con el usuario):

- Estrictas: alergias, sin gluten, vegetariana y vegana. Las comidas comunes respetan la unión de las del hogar (si uno es celíaco, la comida y la cena son sin gluten para todos).
- Adaptables: sin lactosa. La receta común se mantiene y la ración de esa persona usa la variante del producto (leche, yogur o queso sin lactosa). En el modelo es lineal: la parte de esa persona de cada ingrediente con lactosa se compra en un producto sin lactosa del mismo grupo de equivalentes.

Una receta con ingredientes omitidos (menores u opcionales que no están en el catálogo) lleva sus dietas como "sin comprobar" (revisado con el usuario): nadie ha mirado sus alérgenos ni su origen. Para las restricciones estrictas solo cuentan las recetas con la dieta comprobada; para el resto sirven las dos.

Los añadidos por persona respetan solo las restricciones de esa persona. Las variantes por persona para vegetarianos en un hogar omnívoro (lentejas en lugar de pollo solo para uno) quedan para después.

Compatibilidad de productos (revisado con el usuario): el reglamento europeo 1169/2011 obliga a declarar los 14 alérgenos en la lista de ingredientes de todo producto envasado, así que un alérgeno no declarado se considera ausente. Un producto de un solo ingrediente (pollo, fruta, legumbre seca) se juzga por su alimento genérico. Las trazas ("puede contener") excluyen el producto para alergias y para celíacos, y no cuentan para la lactosa. Solo se excluye por falta de datos un producto compuesto que no tenga ni lista de ingredientes ni alérgenos.

Objetivos por persona: `data/targets_efsa.json` hoy solo cubre adultos. Hay que añadir los valores de referencia EFSA para niños y adolescentes (desde 4 años) para el caso de la familia.

### 4. App

FastAPI, plantillas Jinja2, HTMX y CSS propio, pensada para el móvil. Estado en SQLite local (hogar, despensa, planes guardados). Sin cuentas.

Pantallas:

1. Hogar: personas (edad, sexo, peso opcional, actividad), dieta, alimentos vetados, despensa, tiempo de cocina, presupuesto semanal. En un apartado "Ajustes avanzados", interruptores para cada bloque de restricciones (ver "Restricciones activables").
2. Generar: lanza el cálculo en segundo plano y muestra el progreso.
3. Semana: un día por tarjeta con sus cuatro franjas; cada receta con ración por persona, tiempo y las modificaciones aplicadas ("merluza → abadejo", "aceite 10 g").
4. Receta: ingredientes en gramos para el hogar, pasos, fuente.
5. Lista de la compra: envases agrupados por sección, precio total, fecha de los precios; se puede compartir como texto.
6. Resumen: por persona, cada nutriente en % de su referencia; grupos AESAN; puntuación MEDAS; precios sombra explicados en una frase; avisos de datos estimados.
7. Exportar: una vista imprimible (CSS de impresión) para guardar como PDF desde el navegador.

La app de Streamlit actual se retira cuando la nueva cubra estas pantallas. El gráfico de rangos (`web/rangos.js`) puede reutilizarse más adelante en una vista avanzada; no entra en esta versión.

### 5. Validación

- Tests unitarios de cada módulo nuevo; el modelo semanal con catálogos y recetarios pequeños de prueba donde la solución se conoce.
- Los casos de referencia (aprobados por el usuario) como test de extremo a extremo: se resuelven en menos de 5 s, cumplen todas las restricciones y su MEDAS queda registrada.

  | Caso | Personas | Presupuesto semanal | Come en casa | Tiempo activo (laborable / fin de semana) |
  |---|---|---|---|---|
  | Estudiante | hombre de 21 años, actividad moderada | 35 € | todo salvo la comida entre semana | 20 / 60 min |
  | Pareja | mujer y hombre de 35, sedentarios | 60 € | todo | 30 / 60 min |
  | Familia ajustada | dos adultos de 40, hijos de 8 y 14 | 90 € | todo salvo la comida de los hijos entre semana (comedor escolar) | 30 / 90 min |

  Los tres omnívoros. Además, cada caso se resuelve con cada restricción: vegetariana, vegana, sin gluten y sin lactosa (y en la familia, una sola persona con la restricción). Si alguna combinación no tiene solución con ese presupuesto, el informe lo dice con el motivo y el presupuesto mínimo que la haría posible.
- Informe para el dietista: los tres planes exportados, la tasa de error de la auditoría de datos y de recetas, y la lista de supuestos.

## Orden de trabajo

1. Confirmar en git el trabajo pendiente (minimizar peso y número de alimentos) para partir de un punto limpio.
2. Datos: esquema común, ingredientes, nutrientes nuevos, grupos AESAN, contaminantes, vida útil, auditoría.
3. Recetario: descarga, normalización, validación, revisión por muestreo.
4. Modelo semanal con objetivos por persona (incluidos los de niños), explicaciones e informe de bloqueo.
5. App FastAPI y exportación; retirar Streamlit.
6. Casos de referencia e informe para el dietista.

Cada paso deja tests en verde y algo que se pueda probar. Los pasos 2 y 3 pueden avanzar en paralelo una vez fijado el esquema. No hay fecha límite: cada paso se hace completo antes del siguiente, buscando la solución más sencilla que cumpla el diseño.

## Lo que queda al constructor

- Formato concreto del esquema (dataclasses, tablas parquet o SQLite) y su migración desde `catalog.parquet`.
- Cómo se descargan y trocean los recetarios PDF.
- Umbrales exactos de validación de recetas y de los rangos por defecto de cada papel de ingrediente.
- Las penalizaciones del objetivo y la formulación exacta de cocinar una vez para varios días.
- Organización de plantillas, estilos y rutas de la app.
