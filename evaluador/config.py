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
# Ante un error 429 (demasiadas consultas) se espera más: 5, 10, 20 segundos, o lo que
# indique el servicio en el encabezado Retry-After. Ninguna espera supera el máximo.
ESPERA_429_SEG = 5.0
ESPERA_MAXIMA_SEG = 60.0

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
