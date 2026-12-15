"""Módulo 6. Reporte (RF-15): un JSON con todos los resultados y su evidencia, y una página
HTML legible para el docente, que resume cada dimensión y lista las referencias señaladas.

- contenido.py: arma el reporte (un diccionario) a partir de los resultados de los módulos.
- html.py: genera la página HTML a partir de ese diccionario.
"""

import json
from pathlib import Path

from evaluador.reporte.contenido import construir_reporte
from evaluador.reporte.html import a_html

__all__ = ["a_html", "construir_reporte", "guardar_reporte"]


def guardar_reporte(reporte: dict, carpeta: Path, nombre: str) -> tuple[Path, Path]:
    """Guarda <nombre>.json y <nombre>.html en la carpeta. Devuelve sus rutas."""
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta_json, ruta_html = carpeta / f"{nombre}.json", carpeta / f"{nombre}.html"
    ruta_json.write_text(json.dumps(reporte, ensure_ascii=False, indent=2), encoding="utf-8")
    ruta_html.write_text(a_html(reporte), encoding="utf-8")
    return ruta_json, ruta_html
