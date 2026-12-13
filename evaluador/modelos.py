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
    """Un registro encontrado en CrossRef, DataCite, OpenAlex o Semantic Scholar."""

    fuente: str
    titulo: str
    autores: list[str]
    anio: int | None
    doi: str = ""
    identificador: str = ""  # ID propio de la fuente (por ejemplo, W123 de OpenAlex)
    # Años de publicación en línea e impresa, cuando la fuente informa ambos (CrossRef).
    # Si está vacío, el año se compara con una tolerancia de ±1.
    anios_validos: list[int] = field(default_factory=list)
    fecha_publicacion: str = ""  # "AAAA-MM-DD", si la fuente la informa
    tipo: str = ""  # tipo de documento según la fuente (p. ej., "article", "erratum" en OpenAlex)
    resumen: str = ""  # abstract, si la fuente lo entrega (lo usa el juicio de pertinencia del agente)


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


@dataclass
class ResultadoBusqueda:
    """Resultado de una búsqueda de estudios: la del agente (X) o la de palabras clave (C)."""

    metodo: str                          # "palabras_clave" (C) o "agente" (X)
    pregunta: str
    consultas: list[str]                 # consultas enviadas a las fuentes
    registros: list[RegistroBibliografico]  # estudios encontrados, en orden, como máximo k
    k: int
    fecha_limite: str = ""
    palabras_clave: list[str] = field(default_factory=list)
    por_fuente: dict[str, int] = field(default_factory=dict)  # resultados recibidos de cada fuente
    errores: list[str] = field(default_factory=list)
    fecha_ejecucion: str = ""
    # Evidencia propia del método (RNF-02, RNF-08). En el agente: ciclos, razonamiento,
    # juicios de pertinencia, modelo, semilla, criterio de parada, tokens y costo.
    detalle: dict = field(default_factory=dict)

    @property
    def completa(self) -> bool:
        """False si alguna fuente falló: la búsqueda no debe usarse en el experimento."""
        return not self.errores

    def a_dict(self) -> dict:
        datos = asdict(self)
        datos["completa"] = self.completa
        return datos


@dataclass
class EstudioIncluido:
    """Un estudio incluido en una revisión sistemática publicada (conjunto de referencia)."""

    titulo: str = ""
    doi: str = ""
    anio: int | None = None
    primer_autor: str = ""  # apellido del primer autor
    fila: int = 0           # fila del CSV, para los mensajes de error


@dataclass
class RevisionPublicada:
    """Una revisión sistemática publicada del conjunto de evaluación (D)."""

    id: str
    pregunta: str
    fecha_limite: str       # "AAAA-MM-DD": fecha de la búsqueda informada por la revisión
    doi_revision: str = ""
    titulo_revision: str = ""
    incluidos: list[EstudioIncluido] = field(default_factory=list)


@dataclass
class InformacionBusqueda:
    """Lo que un trabajo informa sobre su proceso de búsqueda (RF-02). Es la base de la
    lista de verificación PRISMA-S (RF-13)."""

    texto: str = ""                   # párrafos de la sección de método o de búsqueda
    # Desde el método hasta el final, con resultados y anexos y sin la lista de referencias:
    # allí se informan también los registros obtenidos y, a veces, las estrategias completas.
    texto_proceso: str = ""
    seccion_encontrada: bool = False  # False si no hubo un título de método reconocible
    bases_de_datos: list[str] = field(default_factory=list)
    fechas: list[str] = field(default_factory=list)       # fechas o períodos mencionados
    ecuaciones: list[str] = field(default_factory=list)   # frases con operadores booleanos
    criterios_inclusion: bool = False
    criterios_exclusion: bool = False
    menciona_prisma: bool = False


@dataclass
class TrabajoIngresado:
    """Resultado de la ingesta de un trabajo (RF-01 a RF-03)."""

    archivo: str
    formato: str                    # "docx", "pdf" o "texto"
    pregunta: str = ""
    pregunta_metodo: str = ""       # "reglas", "llm", "indicada" o "no encontrada"
    pregunta_explicita: bool | None = None
    pregunta_fragmento: str = ""
    referencias: list[Referencia] = field(default_factory=list)
    estilos: list[str] = field(default_factory=list)  # estilo reconocido de cada referencia
    seccion_referencias: bool = False  # False si no hubo un título «Referencias»
    busqueda: InformacionBusqueda = field(default_factory=InformacionBusqueda)
    advertencias: list[str] = field(default_factory=list)
    fecha_ingesta: str = ""

    def a_dict(self) -> dict:
        return asdict(self)
