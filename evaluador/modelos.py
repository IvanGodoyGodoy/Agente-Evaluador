"""Estructuras de datos que se pasan entre los módulos (las "tuberías")."""

from dataclasses import asdict, dataclass, field
from enum import Enum


@dataclass
class Referencia:
    """Una referencia tal como aparece en el trabajo evaluado."""

    texto_original: str
    titulo: str = ""
    autores: list[str] = field(default_factory=list)  # apellidos o nombres completos
    anio: int | None = None
    doi: str = ""


@dataclass
class RegistroBibliografico:
    """Un registro encontrado en CrossRef, OpenAlex o Semantic Scholar."""

    fuente: str
    titulo: str
    autores: list[str]
    anio: int | None
    doi: str = ""
    identificador: str = ""  # ID propio de la fuente (por ejemplo, W123 de OpenAlex)


class Estado(str, Enum):
    CORRECTA = "correcta"
    METADATOS_INCORRECTOS = "con metadatos incorrectos"
    NO_ENCONTRADA = "no encontrada"
    NO_VERIFICADA_ERROR = "no verificada por error"  # RNF-03
    DATOS_INSUFICIENTES = "datos insuficientes"  # sin titulo ni DOI: no se puede verificar


@dataclass
class ResultadoVerificacion:
    """Resultado de verificar una referencia, con su evidencia (RNF-08)."""

    referencia: Referencia
    estado: Estado
    registro: RegistroBibliografico | None = None
    campos_distintos: list[str] = field(default_factory=list)
    fuentes_consultadas: list[str] = field(default_factory=list)
    detalle: str = ""
    # Avisos para el reporte, por ejemplo "doi_de_otra_obra" o "doi_no_verificado".
    alertas: list[str] = field(default_factory=list)

    def a_dict(self) -> dict:
        datos = asdict(self)
        datos["estado"] = self.estado.value
        return datos
