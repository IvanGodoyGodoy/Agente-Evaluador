# Agente evaluador de desempeño y ética académica

Evaluador de trabajos basados en revisiones sistemáticas. Su arquitectura de tuberías y filtros se describe en el Capítulo 4 de la tesis (Figura 4.1).

## Estado actual

| Módulo | Carpeta | Estado |
|---|---|---|
| Capa de servicios externos (caché, reintentos, registro) | `evaluador/servicios/` | Listo |
| 2. Verificación de referencias | `evaluador/verificacion/` | Listo (con pruebas) |
| 1. Ingesta | `evaluador/ingesta/` | Pendiente |
| 3. Búsqueda (palabras clave C y agente ReAct X) | `evaluador/busqueda/` | Pendiente |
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

El archivo de ejemplo trae siete casos con su resultado esperado (campo `_esperado`): una referencia correcta, una con el año equivocado, una sin DOI, una inventada, una inventada que usa el DOI de otro artículo, una con autores en formato Vancouver y una sin título ni DOI. Los resultados quedan en `registros/resultados_verificacion.json` y cada consulta a las APIs en `registros/consultas.jsonl`.

## Cómo funciona la verificación

0. Si la referencia no trae título ni DOI, queda como `datos insuficientes`.
1. Si trae DOI, se consulta en CrossRef (y en OpenAlex si CrossRef no la tiene). Si el DOI lleva a otra obra (no coinciden ni el título ni el primer autor), se busca además el título citado y se agrega la alerta `doi_de_otra_obra`.
2. Si no trae DOI, o el DOI no lleva a la obra citada, se busca por título en OpenAlex y, si no aparece, en Semantic Scholar.
3. Se comparan título (similitud ≥ 90), primer autor (acepta apellidos compuestos y formato Vancouver), año (±1) y DOI.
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
