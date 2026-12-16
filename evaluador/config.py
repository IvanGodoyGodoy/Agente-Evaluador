"""Configuración general del evaluador.

Los valores sensibles (claves de API, correo) se leen desde el archivo .env,
que NO se sube a GitHub. Copia .env.example a .env y completa tus datos.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
load_dotenv(RAIZ / ".env")

# Correo de contacto: CrossRef y OpenAlex lo piden para dar mejor servicio.
CORREO_CONTACTO = os.getenv("CORREO_CONTACTO", "")

# Claves de API (opcionales en desarrollo, recomendadas para los experimentos).
OPENALEX_API_KEY = os.getenv("OPENALEX_API_KEY", "")
SEMANTIC_SCHOLAR_API_KEY = os.getenv("SEMANTIC_SCHOLAR_API_KEY", "")

# Carpetas de trabajo.
CARPETA_REGISTROS = RAIZ / "registros"
RUTA_CACHE = CARPETA_REGISTROS / "cache.sqlite"
RUTA_REGISTRO_CONSULTAS = CARPETA_REGISTROS / "consultas.jsonl"

# Reintentos ante errores de red o límites de tasa (RNF-03).
MAX_REINTENTOS = 4
ESPERA_INICIAL_SEG = 1.0
TIEMPO_LIMITE_SEG = 20
# Ante un error 429 (demasiadas consultas) se espera más y se intenta más veces: 5, 10, 20,
# 40 y 60 segundos (unos 2 minutos en total), o lo que indique el servicio en el encabezado
# Retry-After. Ninguna espera supera el máximo. Una sola consulta fallida deja incompleta
# toda la búsqueda del agente, por eso conviene esperar a que pase el bloqueo.
ESPERA_429_SEG = 5.0
ESPERA_MAXIMA_SEG = 60.0
MAX_REINTENTOS_429 = 6

# Tiempo mínimo entre dos consultas al mismo servicio (segundos).
# Semantic Scholar permite 1 solicitud por segundo con clave: se deja un margen.
INTERVALO_MINIMO_SEG = {
    "semantic_scholar": 1.1,
}

# Umbrales de comparación de metadatos (ajustar con la prueba piloto).
UMBRAL_TITULO = 90       # similitud mínima de título (0 a 100)
TOLERANCIA_ANIO = 1      # diferencia de años aceptada cuando la fuente informa un solo año
PALABRAS_MINIMAS_TITULO_PRINCIPAL = 3  # para aceptar un título citado sin subtítulo

# Candidatos que se piden a OpenAlex en cada búsqueda por título.
CANDIDATOS_POR_TITULO = 10

# ---------------------------------------------------------------------- LLM
# Cualquier proveedor compatible con la API de OpenAI: DeepSeek, Groq, Gemini, OpenRouter
# u Ollama. Cambiar de proveedor es cambiar estas tres variables en el .env (RNF-09).
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "")
LLM_MODELO = os.getenv("LLM_MODELO", "")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
# Opcionales del .env, propios de cada proveedor (se validan en servicios/llm.py):
LLM_PRECIO_ENTRADA_USD = os.getenv("LLM_PRECIO_ENTRADA_USD", "")        # US$ por millón de tokens
LLM_PRECIO_SALIDA_USD = os.getenv("LLM_PRECIO_SALIDA_USD", "")
LLM_PRECIO_ENTRADA_CACHE_USD = os.getenv("LLM_PRECIO_ENTRADA_CACHE_USD", "")
LLM_ESFUERZO_RAZONAMIENTO = os.getenv("LLM_ESFUERZO_RAZONAMIENTO", "")  # reasoning_effort
LLM_MODO_JSON = os.getenv("LLM_MODO_JSON", "")                          # "si" para response_format
LLM_PARAMETROS_EXTRA = os.getenv("LLM_PARAMETROS_EXTRA", "")            # JSON con otros parámetros

# Parámetros del LLM que forman parte del diseño experimental: quedan en el código
# (versionados en Git) y se registran en cada ejecución (RNF-02).
LLM_TEMPERATURA = 0.2
LLM_MAX_TOKENS = 8192          # tope de la respuesta; los juicios de un lote usan ~1.000
LLM_TIEMPO_LIMITE_SEG = 180    # un modelo que razona puede tardar más de un minuto
LLM_MAX_REINTENTOS = 5         # una falla del LLM deja incompleta la ejecución del agente
LLM_REINTENTOS_FORMATO = 1     # si la respuesta no es un JSON válido, se pide una vez más
RUTA_REGISTRO_LLM = CARPETA_REGISTROS / "llm.jsonl"

# ---------------------------------------------------------------------- agente (X)
# Valores iniciales: se ajustarán con la prueba piloto, antes del experimento formal.
AGENTE_MAX_CICLOS = 4                # ciclos de pensar, consultar y observar
AGENTE_MIN_CICLOS = 2                # reformula al menos una vez: sin eso no es una búsqueda iterativa
AGENTE_CONSULTAS_POR_CICLO = 3       # consultas nuevas que puede proponer en cada ciclo
AGENTE_MAX_PALABRAS_CONSULTA = 4     # las fuentes exigen todas las palabras: más palabras, menos estudios
AGENTE_RESULTADOS_POR_CONSULTA = 100 # estudios que se piden a cada fuente por consulta (igual que C)
AGENTE_MAX_CANDIDATOS = 1000         # tope de estudios distintos a juzgar (acota el costo)
AGENTE_LOTE_JUICIO = 20              # estudios por cada llamada de juicio de pertinencia
AGENTE_UMBRAL_PERTINENCIA = 2        # puntaje mínimo (escala 0 a 3) para considerarlo pertinente
AGENTE_MAX_CARACTERES_RESUMEN = 800  # el resumen se recorta para acotar los tokens

# ---------------------------------------------------------------------- completitud (RF-11)
# Se comparan con el trabajo los estudios pertinentes entre los k primeros resultados del
# agente: el mismo k con que se valida su búsqueda en el experimento (recall@100).
COMPLETITUD_K = 100
