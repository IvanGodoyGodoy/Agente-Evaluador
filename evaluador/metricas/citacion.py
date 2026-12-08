"""Módulo 5, primera parte: fiabilidad de la citación del trabajo evaluado (RF-12).

A partir de los resultados de la verificación se calculan dos tasas:

    tasa de referencias no encontradas            = no encontradas / verificadas
    tasa de referencias con metadatos incorrectos = con metadatos incorrectos / verificadas

"Verificadas" son las referencias con un resultado concluyente: correctas, con metadatos
incorrectos o no encontradas. Las que tienen datos insuficientes (sin título ni DOI) y
las que no se pudieron verificar por un error de conexión se informan aparte y no entran
en las tasas, porque de ellas no se puede afirmar si existen (RF-12). Así, un error de
conexión no cambia la tasa de un trabajo.

También se cuentan los campos que difieren (título, autores, año, DOI) y las alertas de
la verificación: por ejemplo, "doi_de_otra_obra" suele acompañar a las referencias
fabricadas. La tasa de referencias no encontradas de cada trabajo es la que compara la
PI3 entre las herramientas de IA y los estudiantes.
"""

from collections import Counter
from dataclasses import dataclass, field

from evaluador.modelos import Estado, ResultadoVerificacion

# Orden y nombre con que se informan los campos que difieren.
CAMPOS = {"titulo": "título", "autores": "autores", "anio": "año", "doi": "DOI"}


@dataclass
class FiabilidadCitacion:
    total: int = 0
    correctas: int = 0
    metadatos_incorrectos: int = 0
    no_encontradas: int = 0
    datos_insuficientes: int = 0
    no_verificadas_error: int = 0
    campos_distintos: dict[str, int] = field(default_factory=dict)  # en las de metadatos incorrectos
    alertas: dict[str, int] = field(default_factory=dict)
    por_revisar: list[int] = field(default_factory=list)  # número de cada referencia no correcta

    @property
    def verificadas(self) -> int:
        return self.correctas + self.metadatos_incorrectos + self.no_encontradas

    def _tasa(self, cantidad: int) -> float | None:
        return cantidad / self.verificadas if self.verificadas else None

    @property
    def tasa_no_encontradas(self) -> float | None:
        return self._tasa(self.no_encontradas)

    @property
    def tasa_metadatos_incorrectos(self) -> float | None:
        return self._tasa(self.metadatos_incorrectos)

    def a_dict(self) -> dict:
        return {"total": self.total, "verificadas": self.verificadas,
                "correctas": self.correctas, "metadatos_incorrectos": self.metadatos_incorrectos,
                "no_encontradas": self.no_encontradas,
                "datos_insuficientes": self.datos_insuficientes,
                "no_verificadas_error": self.no_verificadas_error,
                "tasa_no_encontradas": self.tasa_no_encontradas,
                "tasa_metadatos_incorrectos": self.tasa_metadatos_incorrectos,
                "campos_distintos": self.campos_distintos, "alertas": self.alertas,
                "por_revisar": self.por_revisar}


def _leer(resultado: ResultadoVerificacion | dict) -> tuple[Estado, list[str], list[str]]:
    """Admite un ResultadoVerificacion o su a_dict(), por ejemplo leído de un JSON."""
    if isinstance(resultado, dict):
        return (Estado(resultado["estado"]), resultado.get("campos_distintos") or [],
                resultado.get("alertas") or [])
    return resultado.estado, resultado.campos_distintos, resultado.alertas


def calcular_fiabilidad(resultados: list[ResultadoVerificacion | dict]) -> FiabilidadCitacion:
    """Fiabilidad de la citación de un trabajo, a partir de la verificación de sus referencias,
    en el orden del trabajo (la referencia 1 es la primera)."""
    m = FiabilidadCitacion(total=len(resultados))
    campos, alertas = Counter(), Counter()
    for numero, resultado in enumerate(resultados, start=1):
        estado, distintos, avisos = _leer(resultado)
        if estado is Estado.CORRECTA:
            m.correctas += 1
        elif estado is Estado.METADATOS_INCORRECTOS:
            m.metadatos_incorrectos += 1
            campos.update(distintos)
        elif estado is Estado.NO_ENCONTRADA:
            m.no_encontradas += 1
        elif estado is Estado.DATOS_INSUFICIENTES:
            m.datos_insuficientes += 1
        else:
            m.no_verificadas_error += 1
        alertas.update(avisos)
        if estado is not Estado.CORRECTA:
            m.por_revisar.append(numero)
    m.campos_distintos = {c: campos[c] for c in [*CAMPOS, *sorted(set(campos) - set(CAMPOS))]
                          if campos[c]}
    m.alertas = dict(sorted(alertas.items(), key=lambda a: (-a[1], a[0])))
    return m


def porcentaje(tasa: float) -> str:
    """0.1176 -> '11,8 %' (coma decimal, como en la tesis)."""
    return f"{100 * tasa:.1f} %".replace(".", ",")


def describir(m: FiabilidadCitacion) -> list[str]:
    """Resumen legible, para la consola y el reporte."""
    lineas = [f"Fiabilidad de la citación: {m.total} referencias, {m.verificadas} verificadas."]
    if not m.verificadas:
        lineas.append("  No hay referencias verificadas: las tasas no se pueden calcular.")
    else:
        lineas.append(f"  No encontradas: {m.no_encontradas} de {m.verificadas} "
                      f"({porcentaje(m.tasa_no_encontradas)}).")
        linea = (f"  Con metadatos incorrectos: {m.metadatos_incorrectos} de {m.verificadas} "
                 f"({porcentaje(m.tasa_metadatos_incorrectos)})")
        if m.campos_distintos:
            linea += "; difiere: " + ", ".join(f"{CAMPOS.get(c, c)} {n}"
                                               for c, n in m.campos_distintos.items())
        lineas.append(linea + ".")
        lineas.append(f"  Correctas: {m.correctas} de {m.verificadas}.")
    if m.datos_insuficientes or m.no_verificadas_error:
        lineas.append(f"  Aparte, sin entrar en las tasas: datos insuficientes "
                      f"{m.datos_insuficientes}, no verificadas por error {m.no_verificadas_error}.")
    if m.alertas:
        lineas.append("  Alertas: " + ", ".join(f"{a} {n}" for a, n in m.alertas.items()) + ".")
    if m.por_revisar:
        lineas.append("  Referencias que revisar: "
                      + ", ".join(f"{n:02d}" for n in m.por_revisar) + ".")
    return lineas
