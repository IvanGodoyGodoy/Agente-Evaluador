# Agente evaluador de desempeño y ética académica

Evaluador de trabajos basados en revisiones sistemáticas. Su arquitectura de tuberías y filtros se describe en el Capítulo 4 de la tesis (Figura 4.1).

## Estado actual

| Módulo | Carpeta | Estado |
|---|---|---|
| Capa de servicios externos (caché, reintentos, registro) | `evaluador/servicios/` | Listo |
| 2. Verificación de referencias | `evaluador/verificacion/` | Listo (con pruebas) |
| 1. Ingesta | `evaluador/ingesta/` | Pendiente |
| 3. Búsqueda por palabras clave (C) | `evaluador/busqueda/` | Listo (con pruebas) |
| 3. Búsqueda del agente ReAct (X) | `evaluador/busqueda/` | Pendiente |
| 4. Métricas de desempeño (recall@k) | `evaluador/metricas/` | Listo (con pruebas) |
| 5. Métricas éticas | `evaluador/metricas/` | Pendiente |
| 6. Reporte | `evaluador/reporte/` | Pendiente |
| Experimentación | `evaluador/experimentacion/` | En curso: conjunto de referencia y recall@k de la búsqueda C |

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
5. **Configura tus datos:** copia `.env.example` como `.env` y escribe tu correo. Las claves de OpenAlex y Semantic Scholar son opcionales para empezar.
   ```powershell
   copy .env.example .env
   ```

## Uso

Correr las pruebas (no usan internet):
```powershell
pytest
```

Verificar las referencias de ejemplo contra las APIs reales:
```powershell
python -m evaluador.verificar_cli ejemplos/referencias_ejemplo.json
```

El archivo de ejemplo trae nueve casos con su resultado esperado (campo `_esperado`): una referencia correcta, una con el año equivocado, una sin DOI, una inventada, una inventada que usa el DOI de otro artículo, una con autores en formato Vancouver, una sin título ni DOI, una con DOI de arXiv y una citada sin el subtítulo. Los resultados quedan en `registros/resultados_verificacion.json` y cada consulta a las APIs en `registros/consultas.jsonl`.

Ejecutar la búsqueda por palabras clave (C) para una pregunta de investigación:
```powershell
python -m evaluador.buscar_cli "What is the effectiveness of mindfulness-based interventions on anxiety in university students?" --fecha-limite 2020-12-31
```
Muestra las palabras clave, la consulta enviada y los primeros 20 estudios. El resultado completo queda en `registros/busquedas/`.

Medir el recall@100 de la búsqueda por palabras clave en las revisiones publicadas del conjunto de referencia:
```powershell
python -m evaluador.recall_cli datos/revisiones.csv datos/incluidos.csv --mostrar-faltantes
```
Con `--revision R01` se mide una sola revisión (se puede repetir la opción) y con `--k` se cambia la cantidad de resultados considerados.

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

La lista de estudios incluidos suele estar en la tabla de características de los estudios o marcada en las referencias de la revisión. Los archivos se pueden preparar en Excel y guardar como CSV: se aceptan la coma o el punto y coma como separador, fechas como `31-12-2020` o `31/12/2020`, y la columna `año` con tilde. Si hay errores (una fecha que no se entiende, un estudio sin título ni DOI, un estudio repetido, una revisión sin estudios), el comando los lista todos con su número de fila antes de buscar.

Un resultado de la búsqueda corresponde a un estudio incluido si tienen el mismo DOI o el mismo título (similitud ≥ 90), salvo que el año sea claramente distinto, como el protocolo de un ensayo y su artículo de resultados; para un preprint no se exige el año. Si el título del CSV no trae el subtítulo, se acepta solo con el primer autor y el año iguales. Cada estudio se cuenta una sola vez. Así, el recall@k es la proporción de los estudios incluidos que aparecen entre los k primeros resultados (RF-10).

El comando crea una carpeta en `registros/experimentos/` con un JSON por revisión (la búsqueda completa, los estudios encontrados con su posición y los no encontrados) y un `resumen.csv` que se abre directo en Excel. Si una fuente falla, la búsqueda queda marcada como incompleta y no se considera en la mediana; basta con volver a ejecutar el comando, porque la caché no repite las consultas que sí respondieron.

## Límite de consultas (error 429)

Si una API responde 429 (demasiadas consultas), el cliente espera 5, 10 y 20 segundos antes de reintentar, o lo que indique la propia API en el encabezado `Retry-After`, sin superar 60 segundos. Cada espera queda anotada en `registros/consultas.jsonl`. Con las claves de OpenAlex y Semantic Scholar en el `.env`, este error casi no aparece.

## Cómo funciona la búsqueda por palabras clave (C)

Es la búsqueda de referencia de la hipótesis (RF-08): una sola consulta, sin LLM, sin reformulación ni juicio de relevancia.

1. Se extraen las palabras clave de la pregunta: se quitan las palabras vacías y los términos genéricos de investigación ("effect", "impact", "estudio", "revisión"…) con una lista fija, en español e inglés.
2. La misma consulta se envía a OpenAlex (que combina las palabras con AND) y a Semantic Scholar, pidiendo k resultados a cada una (por defecto, k = 100).
3. Se quitan los avisos editoriales que no son estudios (correcciones, fe de erratas, retractaciones), los estudios publicados después de la fecha límite y los DOI excluidos (por ejemplo, la propia revisión).
4. Las dos listas se unen por turnos (1.º de OpenAlex, 1.º de Semantic Scholar, 2.º de OpenAlex…), sin duplicados, hasta reunir k estudios. Son duplicados los registros con el mismo DOI o con títulos casi idénticos (similitud ≥ 95), como un preprint y su artículo publicado; en ese caso se conserva la versión publicada.

Los pasos 3 y 4 están en `busqueda/condiciones.py` y los usará también el agente (X), para que ambas búsquedas se comparen en igualdad de condiciones (RF-09).

## Cómo funciona la verificación

0. Si la referencia no trae título ni DOI, queda como `datos insuficientes`.
1. Si trae DOI, se consulta en CrossRef; si no está, en DataCite (DOI de repositorios y preprints, como arXiv o Zenodo) y, por último, en OpenAlex. Si el DOI lleva a otra obra (no coinciden ni el título ni el primer autor), se busca además el título citado y se agrega la alerta `doi_de_otra_obra`.
2. Si no trae DOI, o el DOI no lleva a la obra citada, se busca por título en OpenAlex (10 candidatos) y, si no aparece, en Semantic Scholar. Un título citado sin su subtítulo se acepta solo si el primer autor y el año coinciden, y queda la alerta `titulo_parcial`.
3. Se comparan título (similitud ≥ 90), primer autor (acepta apellidos compuestos y formato Vancouver), año y DOI. Si CrossRef informa las fechas en línea e impresa, solo se aceptan esos años; si la fuente informa un solo año, se tolera ±1 y queda la alerta `anio_aproximado`.
4. Resultado: `correcta`, `con metadatos incorrectos` (indicando qué campos), `no encontrada`, `no verificada por error` o `datos insuficientes`, junto con las alertas que correspondan.

Ningún paso usa un LLM (RNF-01). Los umbrales están en `evaluador/config.py` y se ajustarán con la prueba piloto.

## Flujo de trabajo

Cada módulo se desarrolla en una rama propia y se integra a `main` mediante un *pull request*:
```powershell
git checkout -b recall           # crear la rama
git add .
git commit -m "Recall@k sobre el conjunto de referencia"
git push -u origin recall        # luego abrir el pull request en GitHub
```
Antes de integrar, se verifica que `pytest` pase.
