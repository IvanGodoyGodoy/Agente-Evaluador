# Agente evaluador de desempeño y ética académica

Evaluador de trabajos basados en revisiones sistemáticas. Su arquitectura de tuberías y filtros se describe en el Capítulo 4 de la tesis (Figura 4.1).

## Estado actual

| Módulo | Carpeta | Estado |
|---|---|---|
| Capa de servicios externos (caché, reintentos, registro) | `evaluador/servicios/` | Listo |
| 2. Verificación de referencias | `evaluador/verificacion/` | Listo (con pruebas) |
| 1. Ingesta (Word, PDF y texto) | `evaluador/ingesta/` | Listo (con pruebas) |
| 3. Búsqueda por palabras clave (C) | `evaluador/busqueda/` | Listo (con pruebas) |
| 3. Búsqueda del agente ReAct (X) | `evaluador/busqueda/` | Listo (con pruebas); parámetros por calibrar en la prueba piloto |
| Cliente del LLM (cualquier proveedor) | `evaluador/servicios/llm.py` | Listo (con pruebas) |
| 4. Métricas de desempeño | `evaluador/metricas/` | Listo (con pruebas): recall@k (RF-10) y completitud de la búsqueda (RF-11) |
| 5. Métricas éticas | `evaluador/metricas/` | Listo (con pruebas): fiabilidad de la citación (RF-12), transparencia según PRISMA-S (RF-13) y diversidad de las fuentes (RF-14) |
| 6. Reporte | `evaluador/reporte/` | Listo (con pruebas): reporte JSON y página HTML, con `evaluar_cli` |
| Desempeño de la detección (PI2) | `evaluador/metricas/deteccion.py` | Listo (con pruebas): precisión, recall y F1 contra una anotación manual (RF-17), con `deteccion_cli` |
| Experimentación | `evaluador/experimentacion/` | En curso: recall@k de C y de X, con repeticiones. Faltan las pruebas estadísticas |

## Instalación en Windows

1. **Instala Python 3.11 o superior** desde https://www.python.org/downloads/. En el instalador, marca la casilla **"Add python.exe to PATH"**.
2. **Instala Git** desde https://git-scm.com/download/win (con las opciones por defecto).
3. **Abre PowerShell** en la carpeta del proyecto y crea un entorno virtual:
   ```powershell
   py -m venv .venv
   .venv\Scripts\Activate.ps1
   ```
   Si PowerShell bloquea el script, ejecuta una vez `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` y vuelve a intentarlo. Sabrás que el entorno está activo porque la línea empieza con `(.venv)`.
4. **Instala las dependencias:**
   ```powershell
   pip install -r requirements.txt
   ```
5. **Configura tus datos:** copia `.env.example` como `.env` y escribe tu correo. Las claves de OpenAlex y Semantic Scholar son opcionales para empezar. Para usar el agente (X) hace falta, además, la clave del LLM (ver [Configurar el LLM](#configurar-el-llm)).
   ```powershell
   copy .env.example .env
   ```
   Si ya tenías un `.env`, no lo reemplaces: copia en él la sección del LLM de `.env.example`.

## Uso

Correr las pruebas (no usan internet):
```powershell
pytest
```
Entre ellas hay una prueba de extremo a extremo (`tests/test_extremo_a_extremo.py`): un trabajo ficticio en Word y PDF (`tests/datos/trabajo_prueba_gamificacion.docx`) con 18 referencias, entre ellas errores puestos a propósito (autores invertidos, año equivocado, DOI de otra obra, dos referencias inventadas y una incompleta). La prueba simula las fuentes con los metadatos reales de cada obra y comprueba que la verificación informe cada caso como corresponde. Con las APIs reales, el resultado fue el mismo.

**Evaluar un trabajo completo y generar su reporte** (es el comando principal):
```powershell
python -m evaluador.evaluar_cli trabajos/trabajo.docx --abrir
```
Hace en orden la ingesta, la lista PRISMA-S, la verificación de las referencias, la fiabilidad de la citación y la diversidad de las fuentes, y guarda el reporte en `registros/reportes/`. Con `--abrir` lo abre en el navegador. Acepta también `--pregunta "…"` y `--usar-llm`, como la ingesta. Ver [Reporte](#reporte-rf-15).

Para estimar además la **completitud de la búsqueda**, se agrega `--completitud`. Usa el LLM configurado en el `.env` y tarda de 5 a 10 minutos más, lo que demore el agente:
```powershell
python -m evaluador.evaluar_cli trabajos/trabajo.docx --completitud --abrir
```
Si el trabajo no informa la fecha de su búsqueda, o se quiere usar otra, se indica con `--fecha-limite 2024-08-12`. Ver [Completitud de la búsqueda](#completitud-de-la-búsqueda-rf-11).

Los pasos también se pueden ejecutar por separado, como se describe a continuación.

Leer un trabajo (Word, PDF o texto), extraer su pregunta de investigación, sus referencias y la información de su búsqueda, y revisar su transparencia según PRISMA-S:
```powershell
python -m evaluador.ingesta_cli trabajos/trabajo1.docx
```
Guarda los trabajos en la carpeta `trabajos/`, que está excluida del repositorio para que nunca se suban a GitHub (RNF-07). Al terminar, el comando muestra la lista PRISMA-S del trabajo y la instrucción para verificar las referencias extraídas con `verificar_cli`. Ver [Ingesta](#ingesta) y [Transparencia de la búsqueda](#transparencia-de-la-búsqueda-prisma-s-rf-13).

Verificar las referencias de ejemplo contra las APIs reales:
```powershell
python -m evaluador.verificar_cli ejemplos/referencias_ejemplo.json
```

El archivo de ejemplo trae nueve casos con su resultado esperado (campo `_esperado`): una referencia correcta, una con el año equivocado, una sin DOI, una inventada, una inventada que usa el DOI de otro artículo, una con autores en formato Vancouver, una sin título ni DOI, una con DOI de arXiv y una citada sin el subtítulo. Al final, el comando muestra la fiabilidad de la citación del trabajo, con las tasas de referencias no encontradas y con metadatos incorrectos (ver [Fiabilidad de la citación](#fiabilidad-de-la-citación-rf-12)), y la diversidad de sus fuentes según OpenAlex (ver [Diversidad de las fuentes](#diversidad-de-las-fuentes-rf-14)). El resultado de cada referencia, la fiabilidad y la diversidad quedan en `registros/resultados_verificacion.json`, y cada consulta a las APIs en `registros/consultas.jsonl`.

Ejecutar la búsqueda por palabras clave (C) para una pregunta de investigación:
```powershell
python -m evaluador.buscar_cli "What is the effectiveness of mindfulness-based interventions on anxiety in university students?" --fecha-limite 2020-12-31
```
Muestra las palabras clave, la consulta enviada y los primeros 20 estudios. El resultado completo queda en `registros/busquedas/`.

Probar la conexión con el LLM configurado en el `.env` (conviene hacerlo cada vez que se cambia de proveedor):
```powershell
python -m evaluador.probar_llm
```

Ejecutar la búsqueda del agente (X) para la misma pregunta. Muestra el razonamiento y las consultas de cada ciclo, y el puntaje de pertinencia de cada estudio:
```powershell
python -m evaluador.buscar_cli "What is the effectiveness of mindfulness-based interventions on anxiety in university students?" --fecha-limite 2020-12-31 --metodo agente
```

Medir el recall@100 de la búsqueda por palabras clave (C) en las revisiones del experimento formal:
```powershell
python -m evaluador.recall_cli datos/experimento/revisiones.csv datos/experimento/incluidos.csv --mostrar-faltantes
```
Medir el del agente (X), con tres repeticiones por revisión, como indica la hipótesis:
```powershell
python -m evaluador.recall_cli datos/experimento/revisiones.csv datos/experimento/incluidos.csv --metodo agente --repeticiones 3
```
Con `--revision R01` se mide una sola revisión (se puede repetir la opción) y con `--k` se cambia la cantidad de resultados considerados. Cada repetición del agente usa una semilla distinta (1, 2, 3…; con `--semilla` se cambia la primera). Para la prueba piloto se usan los archivos de `datos/piloto/` (ver la sección siguiente).

Diagnosticar un experimento del agente ya ejecutado, sin volver a consultar las fuentes ni el LLM:
```powershell
python -m evaluador.diagnostico_cli registros/experimentos/agente_k100_20261124_195622
```
Para cada ejecución muestra el recall@k, cuántos incluidos trajo alguna consulta y, para cada incluido que no quedó entre los k primeros, si ninguna consulta lo trajo (hay que mejorar las consultas) o si lo encontró pero quedó más abajo y con qué puntaje (hay que mejorar el juicio o el orden). También muestra el error completo de las búsquedas incompletas. Con `--mostrar-faltantes`, `recall_cli` muestra lo mismo al terminar cada ejecución.

Calcular la precisión, el recall y el F1 de la detección de referencias (PI2), comparando los reportes de `evaluar_cli` con una anotación manual:
```powershell
python -m evaluador.deteccion_cli trabajos/anotacion.csv registros/reportes
```
Para probarlo con el trabajo de prueba, primero se evalúa (`python -m evaluador.evaluar_cli tests/datos/trabajo_prueba_gamificacion.docx`) y luego se usa su anotación, `ejemplos/anotacion_trabajo_prueba.csv`, en lugar de `trabajos/anotacion.csv`. Ver [Desempeño de la detección](#desempeño-de-la-detección-rf-17).

## Prueba piloto y experimento formal

Las revisiones con que se calibra el agente no se usan después para evaluarlo; si no, el agente quedaría ajustado a los mismos datos con que se mide la hipótesis. Por eso se guardan en carpetas distintas, con el mismo formato:

- `datos/piloto/revisiones.csv` e `incluidos.csv`: revisiones para ajustar las instrucciones y los parámetros del agente, y para confirmar el número de revisiones y la magnitud mínima de mejora;
- `datos/experimento/revisiones.csv` e `incluidos.csv`: las 25 revisiones del experimento formal, que se miden una vez fijados el agente y el modelo.

R01 pertenece a la prueba piloto. Con ella se hicieron tres ajustes:

1. Limitar las consultas del agente a 4 palabras y a dos conceptos, porque las consultas largas dejaban fuera estudios incluidos que nombran a la población de otra forma («young adults», estudiantes de medicina).
2. Tomar 100 resultados por fuente en cada consulta, igual que la búsqueda C, porque con consultas cortas otros estudios incluidos quedaban después de los 50 primeros resultados y nunca llegaban a juzgarse.
3. Exigir al menos dos ciclos. En una ejecución el agente terminó después del primero, con solo tres consultas y sin reformularlas, y su recall igualó al de C. El ajuste se apoya además en la definición de X, que exige reformular las consultas.

Cada ajuste de calibración conviene anotarlo con la revisión que lo motivó, para informarlo en la tesis. Como cada ejecución del agente propone consultas distintas, los ajustes se comparan con tres repeticiones y la mediana, igual que en el experimento, y no con una sola ejecución.

## Conjunto de referencia y recall@k

Para contrastar la hipótesis, cada búsqueda se compara con los estudios incluidos en revisiones sistemáticas publicadas. Esos datos se escriben a mano en dos archivos CSV (hay plantillas vacías en `ejemplos/`):

**`revisiones.csv`**: una fila por revisión publicada.

| Columna | Contenido |
|---|---|
| `id` | Código corto y único, por ejemplo `R01` |
| `pregunta` | Pregunta de investigación tal como la informa la revisión |
| `fecha_limite` | Fecha de la última búsqueda informada por la revisión (2020-12-31). Si solo informa el mes, se usa el último día del mes |
| `doi_revision` | DOI de la revisión (opcional). Se excluye de los resultados, para que la búsqueda no se encuentre a sí misma |
| `titulo_revision` | Título de la revisión (opcional, solo como referencia) |

**`incluidos.csv`**: una fila por estudio incluido en cada revisión.

| Columna | Contenido |
|---|---|
| `revision` | El `id` de la revisión a la que pertenece |
| `titulo` | Título del estudio |
| `doi` | DOI del estudio, si lo tiene. Cada fila necesita título o DOI |
| `anio` | Año de publicación (opcional, pero mejora la coincidencia por título) |
| `primer_autor` | Apellido del primer autor (opcional, igual que el año) |

La lista de estudios incluidos suele estar en la tabla de características de los estudios o marcada en las referencias de la revisión. Las plantillas usan punto y coma, que es el separador de Excel en español: así se abren directamente como tabla. Para llenarlas, conviene usar Excel y guardar con «CSV UTF-8». Los archivos se pueden preparar en Excel y guardar como CSV: se aceptan la coma o el punto y coma como separador, fechas como `31-12-2020` o `31/12/2020`, y la columna `año` con tilde. Si hay errores (una fecha que no se entiende, un estudio sin título ni DOI, un estudio repetido, una revisión sin estudios), el comando los lista todos con su número de fila antes de buscar.

Un resultado de la búsqueda corresponde a un estudio incluido si tienen el mismo DOI o el mismo título (similitud ≥ 90), salvo que el año sea claramente distinto, como el protocolo de un ensayo y su artículo de resultados; para un preprint no se exige el año. Si el título del CSV no trae el subtítulo, se acepta solo con el primer autor y el año iguales. Cada estudio se cuenta una sola vez. Así, el recall@k es la proporción de los estudios incluidos que aparecen entre los k primeros resultados (RF-10).

El comando crea una carpeta en `registros/experimentos/` con:

- un JSON por ejecución (`R01_rep1.json`, `R01_rep2.json`…): la búsqueda completa, los estudios encontrados con su posición y los no encontrados;
- `resumen.csv`: una fila por ejecución, que se abre directo en Excel. Con el agente incluye además `recall_candidatos` (la proporción de incluidos que trajo alguna consulta, aunque hayan quedado después del puesto k), la semilla, las consultas, los estudios juzgados y pertinentes, el criterio de parada, los tokens y el costo;
- `por_revision.csv`: el valor de cada revisión para el análisis estadístico. Con el agente es la mediana de sus repeticiones completas; con C, su única ejecución.

Si una fuente o el LLM fallan, la búsqueda queda marcada como incompleta y no se considera en la mediana; basta con volver a ejecutar el comando, porque la caché no repite las consultas a las fuentes que sí respondieron. Las llamadas al LLM no se guardan en caché: una repetición nueva es una ejecución nueva del modelo.

## Límite de consultas (error 429)

Si una API responde 429 (demasiadas consultas), el cliente espera 5, 10, 20, 40 y 60 segundos antes de cada nuevo intento (unos 2 minutos en total), o lo que indique la propia API en el encabezado `Retry-After`, sin superar 60 segundos por espera. Ante otros errores temporales intenta 4 veces, con esperas más cortas. Se insiste más con el 429 porque el bloqueo suele ser pasajero y una sola consulta fallida deja incompleta toda la búsqueda del agente. Cada espera queda anotada en `registros/consultas.jsonl`, junto con el mensaje con que el servicio rechazó la consulta (campo `respuesta`). Con las claves de OpenAlex y Semantic Scholar en el `.env`, este error es poco frecuente.

## Cómo funciona la búsqueda por palabras clave (C)

Es la búsqueda de referencia de la hipótesis (RF-08): una sola consulta, sin LLM, sin reformulación ni juicio de relevancia.

1. Se extraen las palabras clave de la pregunta: se quitan las palabras vacías y los términos genéricos de investigación ("effect", "impact", "estudio", "revisión"…) con una lista fija, en español e inglés.
2. La misma consulta se envía a OpenAlex (que combina las palabras con AND) y a Semantic Scholar, pidiendo k resultados a cada una (por defecto, k = 100).
3. Se quitan los avisos editoriales que no son estudios (correcciones, fe de erratas, retractaciones), los estudios publicados después de la fecha límite y los DOI excluidos (por ejemplo, la propia revisión).
4. Las dos listas se unen por turnos (1.º de OpenAlex, 1.º de Semantic Scholar, 2.º de OpenAlex…), sin duplicados, hasta reunir k estudios. Son duplicados los registros con el mismo DOI o con títulos casi idénticos (similitud ≥ 95), como un preprint y su artículo publicado; en ese caso se conserva la versión publicada.

Los pasos 3 y 4 están en `busqueda/condiciones.py` y los usa también el agente (X), para que ambas búsquedas se comparen en igualdad de condiciones (RF-09).

## Configurar el LLM

El agente usa el formato de la API de OpenAI, que aceptan DeepSeek, Groq, Gemini, OpenRouter y Ollama, entre otros. Cambiar de proveedor es cambiar tres líneas del `.env`: la dirección (`LLM_BASE_URL`), el modelo (`LLM_MODELO`) y la clave (`LLM_API_KEY`). Ningún otro módulo cambia (RNF-09). En `.env.example` están las tres líneas de cada proveedor.

| Proveedor | Costo | Uso recomendado |
|---|---|---|
| DeepSeek (`deepseek-flash`) | De pago: US$ 0,30 por millón de tokens de entrada y US$ 1,20 de salida en horario punta; la mitad el resto del día. Se estima que una ejecución del agente cuesta entre US$ 0,05 y 0,10, según el horario y cuántos estudios juzgue | Experimento formal |
| Groq | Gratis, con límites diarios bajos | Probar el código |
| Gemini | Gratis, con límites; en la capa gratuita, Google usa lo enviado para mejorar sus productos | Probar el código |
| OpenRouter (modelos `:free`) | Gratis: 50 consultas al día, o 1.000 con US$ 10 de crédito | Probar el código |
| Ollama | Gratis, en el propio computador; los modelos pequeños juzgan peor | Probar sin internet |

Pasos:

1. Crea la clave en el sitio del proveedor y escríbela en el `.env`, en `LLM_API_KEY`. **La clave va solo en el `.env`**: nunca en el código, en `.env.example`, en un mensaje ni en una captura.
2. Ejecuta `python -m evaluador.probar_llm`. Debe terminar con «La conexión funciona».
3. Si el proveedor responde con un error de parámetros (HTTP 400), deja vacías `LLM_ESFUERZO_RAZONAMIENTO` y `LLM_MODO_JSON`: son opciones de DeepSeek que no todos los proveedores admiten.

Antes de la prueba piloto se fija **un solo modelo** para todo el experimento (RNF-02). Cada resultado registra el modelo que informó el proveedor y su huella de servidor (`system_fingerprint`). Algunos nombres de modelo son alias que el proveedor actualiza (en noviembre de 2026, `deepseek-flash` corresponde a DeepSeek-V4.1-Flash-1017): conviene anotar la versión vigente y ejecutar todas las repeticiones en un período corto. Si responden modelos distintos durante un experimento, `recall_cli` lo advierte al final.

Cada llamada al LLM queda en `registros/llm.jsonl`, con la fecha, el modelo, los parámetros, los mensajes enviados, la respuesta, los tokens y el costo estimado (RNF-02, RNF-06). La clave nunca se registra.

**Privacidad (RNF-07).** El agente envía al LLM solo la pregunta de investigación y los títulos y resúmenes de estudios publicados, que son datos públicos. Con `evaluar_cli --completitud` ocurre lo mismo: del trabajo solo sale su pregunta, anonimizada, nunca sus referencias ni el resto del texto. Los trabajos de estudiantes, en cambio, deben anonimizarse antes de enviar cualquier fragmento al LLM, y no conviene procesarlos con capas gratuitas que usan los datos para entrenar.

## Cómo funciona la búsqueda del agente (X)

Es la búsqueda iterativa de la hipótesis (RF-07), basada en el ciclo ReAct de razonamiento y acción. En cada ciclo:

1. **Pensar.** El LLM analiza la pregunta (población, intervención y resultado) y propone hasta 3 consultas en inglés, de 2 a 4 palabras, que combinan como máximo dos conceptos y varían la forma de nombrar a la población y a la intervención. Las consultas más largas se descartan, porque las fuentes exigen todas las palabras y una consulta larga deja fuera estudios pertinentes. Desde el segundo ciclo recibe lo observado: cuántos estudios nuevos y pertinentes trajo cada consulta y ejemplos de estudios pertinentes y no pertinentes. Con eso decide si seguir y con qué terminología.
2. **Actuar.** Cada consulta se envía a OpenAlex y a Semantic Scholar y se toman 100 resultados por fuente, la misma profundidad que la búsqueda C, con su fecha límite, sus filtros y su eliminación de duplicados. Las consultas repetidas no se vuelven a ejecutar.
3. **Observar.** El LLM juzga la pertinencia de cada estudio nuevo por su título y resumen, en lotes de 20, con una escala de 0 (no pertinente) a 3 (claramente pertinente) y un motivo breve. Las revisiones, protocolos y editoriales reciben como máximo 1, porque una revisión sistemática incluye estudios primarios. Los estudios se presentan en **orden aleatorio**, para reducir el sesgo de posición del LLM, con una semilla que queda registrada. Si el LLM omite algún estudio, se le vuelve a pedir.

El ciclo se repite hasta que se cumple un **criterio de parada**: el agente decide que la búsqueda ya cubre la pregunta, un ciclo no trae estudios pertinentes nuevos, se alcanzan 4 ciclos o se reúnen 1.000 estudios distintos (este tope acota el costo). Los dos primeros ciclos son obligatorios: el agente siempre reformula sus consultas al menos una vez, porque eso es lo que define a la búsqueda iterativa (X). Recién desde el tercer ciclo se le ofrece terminar.

Al final, todos los estudios encontrados se ordenan por puntaje; a igual puntaje, va primero el que encontraron más consultas distintas y, luego, el que apareció antes. Los k primeros (100) son el resultado. Así ambas búsquedas entregan una lista de hasta k estudios y su recall@k es comparable; los estudios con puntaje 2 o 3 se marcan como pertinentes, que es lo que usa la [completitud](#completitud-de-la-búsqueda-rf-11) (RF-11).

Cada ejecución tarda entre 5 y 10 minutos, sobre todo por el juicio de pertinencia (unos 170 tokens de entrada y 35 de salida por estudio juzgado); el tiempo, los tokens y el costo de cada una quedan en `resumen.csv`.

El LLM no decide si un estudio existe: todos los estudios provienen de las APIs (RNF-01). Si una fuente no responde una consulta, el agente sigue con lo demás y vuelve a intentarla al final del ciclo, después del juicio de pertinencia, cuando ya pasaron algunos minutos; solo si vuelve a fallar, la búsqueda queda incompleta. Si el LLM falla después de sus reintentos, el agente se detiene. El JSON de cada búsqueda guarda el razonamiento de cada ciclo, las consultas, el juicio y el motivo de cada estudio, el criterio de parada, el modelo, la semilla, los tokens y el costo (RNF-02, RNF-08).

Las instrucciones que recibe el LLM están en `busqueda/instrucciones_agente.py` y los parámetros del agente (ciclos mínimos y máximos, consultas por ciclo, palabras por consulta, resultados por consulta, tamaño de lote, umbral de pertinencia) en `evaluador/config.py`. Ambos se ajustarán con la prueba piloto.

## Ingesta

La ingesta (RF-01 a RF-03) recibe un trabajo en Word (.docx), en PDF o en texto (.txt o .md, por ejemplo la respuesta copiada de una herramienta de IA) y extrae tres cosas:

1. **Las referencias.** Busca la última sección titulada «Referencias», «Bibliografía», «References» u otro título equivalente; la primera aparición suele estar en el índice. La sección termina en los anexos. En Word, cada párrafo es una referencia; en PDF, la sangría francesa indica dónde empieza cada una, y un DOI cortado al final de una línea se vuelve a unir. Cada referencia se descompone en título, autores, año y DOI, y conserva su texto original (RF-03). Se reconocen los estilos APA, ISO 690 y Vancouver; si ninguno calza, se usa una descomposición genérica y el comando marca la referencia para revisarla. Si el documento no tiene un título de referencias, como suele pasar en las respuestas de herramientas de IA, se toman los párrafos que parecen referencias.
2. **La pregunta de investigación.** Primero se busca con reglas: un párrafo que anuncia la pregunta de investigación y la formula como pregunta. Si no se encuentra, se puede indicar a mano con `--pregunta` o autorizar el LLM con `--usar-llm`.
3. **La información de la búsqueda.** La sección de método o de estrategia de búsqueda, las bases de datos nombradas, las fechas o períodos, las ecuaciones de búsqueda (frases con AND, OR o NOT) y si se mencionan criterios de inclusión y exclusión y la declaración PRISMA. Es la base de la lista PRISMA-S (RF-13), que revisa además los resultados y los anexos.

Las referencias y la información de búsqueda se extraen solo con reglas, nunca con el LLM: un modelo de lenguaje podría «corregir» una referencia inventada antes de verificarla, y entonces la verificación ya no detectaría el problema (RNF-01).

**Privacidad (RNF-07).** Sin `--usar-llm` no se envía nada al LLM. Con `--usar-llm`, y solo si las reglas no encuentran la pregunta, se envían a lo más cinco párrafos que anuncian la pregunta o el objetivo, después de quitarles correos, RUT, teléfonos y los nombres que siguen a «Autor:» o «Estudiante:». Nunca se envía el documento completo. Con trabajos de estudiantes, no conviene usar una capa gratuita que use los datos para entrenar, como la de Gemini: es mejor Ollama, que funciona en el propio computador, o indicar la pregunta a mano. Si el LLM dice haber copiado la pregunta del texto, se comprueba que de verdad esté ahí.

Resultados, en `registros/ingesta/`, que no se sube al repositorio:

- `<trabajo>_<fecha>.json`: todo lo extraído, con los avisos (referencias sin título ni DOI, pregunta no encontrada, etc.) y la lista PRISMA-S;
- `<trabajo>_<fecha>_referencias.json`: las referencias en el formato de `ejemplos/referencias_ejemplo.json`, listas para `verificar_cli`.

Un PDF escaneado no tiene texto seleccionable: el comando lo avisa, y hay que pasarlo antes por un programa de OCR.

## Cómo funciona la verificación

0. Si la referencia no trae título ni DOI, queda como `datos insuficientes`.
1. Si trae DOI, se consulta en CrossRef; si no está, en DataCite (DOI de repositorios y preprints, como arXiv o Zenodo) y, por último, en OpenAlex. Si el DOI lleva a otra obra (no coinciden ni el título ni el primer autor), se busca además el título citado y se agrega la alerta `doi_de_otra_obra`.
2. Si no trae DOI, o el DOI no lleva a la obra citada, se busca por título en OpenAlex (10 candidatos) y, si no aparece, en Semantic Scholar. Un título citado sin su subtítulo se acepta solo si el primer autor y el año coinciden, y queda la alerta `titulo_parcial`.
3. Se comparan título (similitud ≥ 90), primer autor (acepta apellidos compuestos y formato Vancouver), año y DOI. Si CrossRef informa las fechas en línea e impresa, solo se aceptan esos años; si la fuente informa un solo año, se tolera ±1 y queda la alerta `anio_aproximado`. Si varios registros tienen el título citado (duplicados), se elige el que menos difiere de la referencia. Si en la búsqueda por título solo difiere el año, se consulta además Semantic Scholar: si coincide en todo, la referencia se acepta con la alerta `anio_segun_otra_fuente`, porque a veces el error es de la fuente (por ejemplo, OpenAlex registra el *World mental health report* de la OMS, de 2022, con el año 2026). Si no lo confirma, el año queda como dato incorrecto y el detalle explica qué informó cada fuente, para la revisión humana.
4. Resultado: `correcta`, `con metadatos incorrectos` (indicando qué campos), `no encontrada`, `no verificada por error` o `datos insuficientes`, junto con las alertas que correspondan.

Ningún paso usa un LLM (RNF-01). Los umbrales están en `evaluador/config.py` y se ajustarán con la prueba piloto.

## Completitud de la búsqueda (RF-11)

Estima qué tan completa fue la búsqueda del trabajo. Con `evaluar_cli --completitud`, el agente hace su propia búsqueda con la pregunta del trabajo y el LLM juzga la pertinencia de lo que encuentra (ver [Cómo funciona la búsqueda del agente](#cómo-funciona-la-búsqueda-del-agente-x)). Después, con reglas y sin LLM, todos los estudios que juzgó pertinentes (puntaje 2 o 3) se comparan con las referencias del trabajo, igual que en el recall: mismo DOI o mismo título. Cada referencia se compara tal como se citó y tal como la encontró la verificación, así que cuenta aunque traiga un error, como el año. El DOI citado no se usa si la verificación mostró que es de otra obra.

El resultado tiene dos partes:

- **Cobertura:** la proporción de los estudios pertinentes del agente que el trabajo cita, por ejemplo «cita 9 de 40 (22,5 %)».
- **Estudios potencialmente omitidos:** los pertinentes que el trabajo no cita, agrupados por puntaje (primero los claramente pertinentes, con 3, y después los probablemente pertinentes, con 2), con el motivo que dio el LLM.

Para no contar como omitidos estudios que el estudiante no podía encontrar o que dejó fuera por sus propios criterios:

- **Fecha límite.** El agente solo considera estudios publicados hasta la fecha de búsqueda que informa el trabajo: la última fecha concreta que da al hablar de su búsqueda, igual que el ítem 13 de PRISMA-S. Si el trabajo no la informa, se puede indicar con `--fecha-limite AAAA-MM-DD`; si no se indica, el reporte lo advierte.
- **Período de publicación.** Si la sección de método declara un período («entre 2013 y 2024», «desde 2015», «hasta diciembre de 2023», «los últimos cinco años»), los estudios pertinentes fuera de él no se cuentan: se listan aparte. Un estudio fuera del período que el trabajo sí cita cuenta como citado.

Ambos se reconocen con reglas sobre el texto, y el reporte muestra la frase del trabajo de la que salieron.

Es una estimación. Depende de la búsqueda del agente, que se valida en el experimento (PI1), y del juicio del LLM: un estudio señalado puede no ser pertinente, por eso la tesis revisa a mano una muestra de los omitidos. Para que esa validación sirva, la completitud debe calcularse con el mismo modelo y los mismos parámetros del agente que se usen en el experimento.

La comparación no se limita a los 100 primeros resultados del agente. Con una pregunta amplia, el agente juzga pertinentes cientos de estudios, y entre los que tienen el mismo puntaje su orden no indica cuál es más pertinente: un corte en 100 dejaría fuera estudios tan pertinentes como los de arriba. El único límite es el tope de estudios que revisa el agente (1.000, `AGENTE_MAX_CANDIDATOS` en `config.py`); si lo alcanza, el reporte advierte que puede haber más estudios pertinentes y que la cobertura real podría ser menor.

## Fiabilidad de la citación (RF-12)

Con los resultados de la verificación, `evaluador/metricas/citacion.py` calcula dos tasas por trabajo:

- **Tasa de referencias no encontradas** = no encontradas / verificadas.
- **Tasa de referencias con metadatos incorrectos** = con metadatos incorrectos / verificadas.

Las *verificadas* son las referencias con un resultado concluyente: correctas, con metadatos incorrectos o no encontradas. Las de `datos insuficientes` (sin título ni DOI) y las `no verificadas por error` se informan aparte y no entran en las tasas, porque de ellas no se puede afirmar si existen. Así, un error de conexión no cambia la tasa de un trabajo. La tasa de referencias no encontradas de cada trabajo es la que compara la PI3.

Además se informan los campos que difieren en las referencias con metadatos incorrectos, las alertas de la verificación (por ejemplo, `doi_de_otra_obra`, frecuente en referencias fabricadas) y la lista de referencias que conviene revisar: todas las que no son correctas. En el trabajo de prueba de gamificación, por ejemplo, 2 de 17 referencias verificadas no se encuentran (11,8 %) y 3 de 17 tienen metadatos incorrectos (17,6 %); la referencia incompleta queda aparte.

## Transparencia de la búsqueda (PRISMA-S, RF-13)

`evaluador/metricas/prisma_s.py` revisa los 16 ítems de PRISMA-S (Rethlefsen et al., 2021) en el texto del trabajo, desde la sección de método hasta el final: resultados y anexos incluidos, sin la lista de referencias. Cada ítem queda como informado, no informado o «no aplica o no determinable», con la frase del trabajo que lo respalda. El **indicador de transparencia** es la proporción de los ítems aplicables que el trabajo informa.

| Grupo | Ítem | Qué se busca en el texto |
|---|---|---|
| Fuentes de información y métodos | 1. Bases de datos | Nombres de bases de datos (Scopus, Web of Science, PubMed, SciELO, ERIC, Dialnet, etc.) |
| | 2. Búsqueda simultánea en varias bases | Plataformas que reúnen varias bases: EBSCOhost, Ovid, ProQuest, BVS |
| | 3. Registros de estudios | ClinicalTrials.gov, ICTRP u otros registros de ensayos (PROSPERO no cuenta: registra revisiones) |
| | 4. Recursos en línea y búsqueda manual | Google Académico, literatura gris, sitios web, búsqueda manual, actas de congresos |
| | 5. Búsqueda de citas | Listas de referencias de los estudios incluidos, bola de nieve, artículos que los citan |
| | 6. Contacto con autores o expertos | Contacto con autores, expertos o fabricantes |
| | 7. Otros métodos | Otros métodos o fuentes de búsqueda mencionados como tales |
| Estrategias de búsqueda | 8. Estrategias de búsqueda completas | Ecuaciones con AND, OR o NOT, también en tablas y anexos |
| | 9. Límites y restricciones | Años de publicación, idioma, «sin restricciones» |
| | 10. Filtros de búsqueda | Filtros publicados o validados, no los límites de año o idioma |
| | 11. Trabajo previo | Estrategia adaptada o tomada de otra revisión |
| | 12. Actualizaciones | Búsqueda actualizada o repetida, alertas |
| | 13. Fechas de las búsquedas | Una fecha concreta en una frase sobre la búsqueda |
| Revisión por pares | 14. Revisión por pares de la búsqueda | Estrategia revisada por otra persona, guía PRESS |
| Gestión de registros | 15. Total de registros | Cantidad de registros obtenidos, total o por base |
| | 16. Eliminación de duplicados | Duplicados eliminados y el programa usado |

Criterios:

- Un ítem cuenta como informado si el trabajo lo menciona, aunque sea para decir que no se hizo («no se contactó a los autores»), porque PRISMA-S pide indicar si se hizo.
- Si se informa de forma incompleta, cuenta como informado y la nota lo explica: por ejemplo, el total de registros sin el de cada base (ítem 15), menos ecuaciones que bases (ítem 8) o la eliminación de duplicados sin el programa usado (ítem 16).
- Los ítems **condicionales** (2, 3, 4, 7, 11, 12, 14 y 16) solo corresponden a algunas búsquedas: su redacción en PRISMA-S empieza con un «si» o pide describir «cualquier» fuente o método usado. Si el trabajo los menciona, cuentan como informados. Si no los menciona, con reglas no se puede saber si los omitió o si no le correspondían, así que se marcan como «no aplica o no determinable» y quedan fuera de la base del indicador.
- La eliminación de duplicados (16) siempre corresponde cuando el trabajo nombra más de una base: en ese caso, si no la menciona, cuenta como no informada.
- Los ítems que no son condicionales siempre entran en la base, incluidos los que piden «indicar si» se hizo algo (5, 6 y 10).
- La lista de condicionales está en una sola línea, `CONDICIONALES`, al comienzo de `prisma_s.py`; el reporte guarda la lista usada. Para volver a los cuatro de la versión anterior, basta con cambiarla por `frozenset({2, 3, 11, 12})`.

Son reglas sobre el texto, sin LLM: pueden fallar con redacciones poco comunes. Por eso la tesis contrasta el resultado con el de un revisor humano en una muestra de trabajos. En el trabajo de prueba de gamificación se informan 7 de 10 ítems aplicables (70,0 %), con 6 condicionales sin mención, y en el de mindfulness, 5 de 9 (55,6 %), con 7 sin mención.

## Diversidad de las fuentes (RF-14)

`evaluador/metricas/diversidad.py` calcula, con los metadatos de OpenAlex, la proporción de las referencias del trabajo según:

- **Idioma** (`language` en OpenAlex): el del título y el resumen registrados, que OpenAlex detecta automáticamente. Un artículo en español con título en inglés puede quedar como inglés.
- **Acceso abierto** (`open_access.is_oa`): si la obra se puede leer gratis. El resultado guarda también el tipo de acceso (`gold`, `green`, `hybrid`, `bronze`, `diamond` o `closed`).
- **País de la institución del primer autor** (`authorships`, la autoría marcada como `first`).

Se calcula sobre las referencias que la verificación encontró, con la obra encontrada: si la referencia citaba el DOI de otra obra, cuenta la obra citada. Para cada una se consulta OpenAlex por DOI o por su ID; estas consultas no consumen la cuota diaria y aprovechan la caché de la verificación. Cada proporción usa como denominador las referencias que tienen ese dato; las que no lo tienen se informan como «sin dato», y las que no tienen registro en OpenAlex, aparte.

Los metadatos de OpenAlex tienen imprecisiones conocidas en afiliaciones e idiomas, así que estos indicadores son descriptivos. El detalle de cada referencia (ID de OpenAlex, idioma, acceso y país) queda en `diversidad_fuentes.por_referencia` dentro de `registros/resultados_verificacion.json`, para compararlo con un revisor humano.

## Reporte (RF-15)

`evaluar_cli` guarda dos archivos por trabajo en `registros/reportes/`, con el nombre del trabajo y la fecha:

- **`<trabajo>_<fecha>.html`**: la versión legible para el docente, pensada para leerse sin conocimientos técnicos (RNF-10). Se abre en el navegador y se puede imprimir o guardar como PDF. Tiene un resumen con los indicadores, las referencias que conviene revisar con la evidencia de cada una, la fiabilidad de la citación, la lista PRISMA-S con la frase que respalda cada ítem, la diversidad de las fuentes con el detalle por referencia y la lista completa de referencias.
- **`<trabajo>_<fecha>.json`**: los mismos resultados, completos, para procesarlos después (por ejemplo, en los experimentos). La página HTML se genera solo a partir de este JSON.

El reporte no emite un juicio final sobre el trabajo: entrega indicadores y la evidencia que los respalda, para que el docente revise los casos señalados y decida. Guarda solo el nombre del archivo evaluado, no su ruta, e indica si se usó un LLM y cuál (RNF-02) y cuánto tardó la evaluación, para medir el rendimiento en los experimentos (RNF-05). Como contiene la pregunta y las referencias del trabajo, queda en `registros/`, que no se sube al repositorio (RNF-07). La completitud de la búsqueda (RF-11) se incluye solo si se usa `--completitud`; si no, aparece como «no evaluada». En ese caso, el JSON guarda además la búsqueda completa del agente: sus consultas, el razonamiento de cada ciclo y el puntaje y el motivo de cada estudio juzgado.

## Desempeño de la detección (RF-17)

Responde la PI2: qué tan bien detecta el evaluador las referencias inexistentes o con metadatos incorrectos. `evaluador/metricas/deteccion.py` compara el resultado de cada referencia en los reportes de `evaluar_cli` con una **anotación manual**, hecha verificando cada referencia a mano, y calcula:

- **Precisión** = VP / (VP + FP): de las referencias que el evaluador señala, cuántas tienen un problema.
- **Recall** = VP / (VP + FN): de las referencias con un problema, cuántas señala.
- **F1** = 2·VP / (2·VP + FP + FN): la media armónica de las dos.

Una referencia tiene un problema si la anotación dice `inexistente` o `metadatos`, y el evaluador la señala si la informa como `no encontrada` o `con metadatos incorrectos`. VP, FP, FN y VN son los verdaderos y falsos positivos y negativos. Los totales suman las referencias de todos los trabajos anotados (micropromedio). No se usa un LLM.

La anotación es un CSV con una fila por referencia (plantilla en `ejemplos/anotacion_plantilla.csv`):

| Columna | Contenido |
|---|---|
| `trabajo` | Nombre del archivo del trabajo; la extensión puede omitirse |
| `numero` | Número de la referencia, como lo muestran `ingesta_cli` y el reporte |
| `anotacion` | `correcta`, `inexistente`, `metadatos` o `incompleta` |
| `campo` | En las de `metadatos`, el campo que difiere: `titulo`, `autores`, `anio` o `doi` (varios, separados por coma) |
| `referencia` | Opcional: el comienzo de la referencia, por ejemplo «Buckley y Doyle (2016)», para comprobar que el número corresponde a la misma referencia del reporte |
| `nota` | Opcional: no se usa |

`ejemplos/anotacion_trabajo_prueba.csv` es la anotación del trabajo de prueba de gamificación y sirve de modelo. La de trabajos de estudiantes se guarda en `trabajos/`, que no se sube al repositorio (RNF-07). Para no sesgarla, conviene anotar antes de mirar el reporte, con la numeración que muestra `ingesta_cli`, que extrae las referencias sin verificarlas. Las referencias falsas insertadas de forma controlada se anotan como `inexistente`.

Criterios:

- Las anotadas como `incompleta` (sin datos para identificarlas) quedan fuera del cálculo, porque no son inexistentes ni tienen metadatos incorrectos.
- Las que el evaluador deja con `datos insuficientes` o `no verificada por error` también quedan fuera, igual que en las tasas del RF-12. Con `--inconclusas negativas` cuentan como no señaladas; si son muchas, conviene informar ambos resultados.
- Las medidas se calculan además por tipo: una referencia inexistente que el evaluador informa con metadatos incorrectos cuenta como detectada en el total, pero no en su tipo. La matriz de confusión muestra todos los cruces entre la anotación y el resultado.
- En las referencias con metadatos incorrectos detectadas se informa si el evaluador indicó el campo anotado.

Se pueden indicar varios reportes o carpetas; de cada trabajo anotado se usa su reporte más reciente. El comando avisa si hay referencias sin anotar, trabajos sin reporte o una numeración que no coincide con la anotación. Crea una carpeta en `registros/deteccion/` con `resumen.json` (las medidas en total, por tipo y por trabajo, la matriz y los avisos), `por_referencia.csv` (cada referencia con su clase) y `por_trabajo.csv`, que se abren directo en Excel.

Con el trabajo de prueba, el evaluador señala las 5 referencias con un problema y ninguna correcta: precisión, recall y F1 de 1,00, y en las 3 con metadatos incorrectos indica el campo anotado. Como es un solo trabajo, construido por el equipo, esto confirma que el cálculo funciona, pero no estima el desempeño: eso se hace con el conjunto de trabajos verificados de la PI2.

## Flujo de trabajo

Cada módulo se desarrolla en una rama propia y se integra a `main` mediante un *pull request*:
```powershell
git checkout -b agente           # crear la rama
git add .
git commit -m "Agente ReAct (X) y cliente del LLM"
git push -u origin agente        # luego abrir el pull request en GitHub
```
Antes de integrar, se verifica que `pytest` pase.
