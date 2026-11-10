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
| 4 y 5. Métricas | `evaluador/metricas/` | Pendiente |
| 6. Reporte | `evaluador/reporte/` | Pendiente |
| Experimentación | `evaluador/experimentacion/` | Pendiente |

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

## Trabajo en equipo

Cada uno trabaja en una rama propia y se integra a `main` mediante *pull requests*:
```powershell
git checkout -b ingesta          # crear tu rama
git add .
git commit -m "Extraer referencias desde .docx"
git push -u origin ingesta       # luego abrir el pull request en GitHub
```
Antes de integrar, el otro integrante revisa el código y se verifica que `pytest` pase.
