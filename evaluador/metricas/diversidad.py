"""Módulo 5, tercera parte: diversidad de las fuentes citadas (RF-14).

Proporción de las referencias del trabajo según idioma, acceso abierto y país de la
institución del primer autor, con los metadatos de OpenAlex. Se calcula sobre las
referencias que la verificación encontró (correctas o con metadatos incorrectos), usando
la obra encontrada: si la referencia citaba el DOI de otra obra, cuenta la obra citada.

Cada proporción usa como denominador las referencias que tienen ese dato en OpenAlex;
las que no lo tienen se informan aparte. Los metadatos de OpenAlex tienen imprecisiones
conocidas en afiliaciones e idiomas (Forchino et al., 2026), por lo que estos indicadores
son descriptivos. En particular, el idioma es el del título y el resumen registrados, que
OpenAlex detecta automáticamente: un artículo en español con título en inglés puede quedar
como inglés. El detalle por referencia queda en el resultado para la revisión humana.
"""

from collections import Counter
from dataclasses import dataclass, field

from evaluador.metricas.citacion import porcentaje
from evaluador.modelos import Estado, ResultadoVerificacion
from evaluador.servicios import openalex
from evaluador.servicios.cliente_http import ClienteHTTP, ErrorServicio

IDIOMAS = {"en": "inglés", "es": "español", "pt": "portugués", "fr": "francés", "de": "alemán",
           "it": "italiano", "ca": "catalán", "nl": "neerlandés", "zh": "chino", "ja": "japonés",
           "ko": "coreano", "ru": "ruso", "tr": "turco", "pl": "polaco", "ar": "árabe",
           "fa": "persa", "id": "indonesio"}
PAISES = {
    "US": "Estados Unidos", "GB": "Reino Unido", "CA": "Canadá", "AU": "Australia",
    "NZ": "Nueva Zelanda", "IE": "Irlanda", "DE": "Alemania", "FR": "Francia", "ES": "España",
    "PT": "Portugal", "IT": "Italia", "NL": "Países Bajos", "BE": "Bélgica", "CH": "Suiza",
    "AT": "Austria", "SE": "Suecia", "NO": "Noruega", "DK": "Dinamarca", "FI": "Finlandia",
    "PL": "Polonia", "GR": "Grecia", "CN": "China", "JP": "Japón", "KR": "Corea del Sur",
    "IN": "India", "IR": "Irán", "TR": "Turquía", "SA": "Arabia Saudita", "IL": "Israel",
    "QA": "Catar", "AE": "Emiratos Árabes Unidos", "SG": "Singapur", "MY": "Malasia",
    "ID": "Indonesia", "TW": "Taiwán", "HK": "Hong Kong", "BR": "Brasil", "MX": "México",
    "AR": "Argentina", "CL": "Chile", "CO": "Colombia", "PE": "Perú", "EC": "Ecuador",
    "UY": "Uruguay", "VE": "Venezuela", "CU": "Cuba", "CR": "Costa Rica", "ZA": "Sudáfrica",
    "NG": "Nigeria", "EG": "Egipto",
}
MAXIMO_PAISES = 5  # en el resumen legible; el resto se agrupa en «otros»


@dataclass
class DatosObra:
    """Lo que OpenAlex informa de una obra citada."""

    numero: int                     # número de la referencia en el trabajo
    openalex: str = ""              # ID de la obra en OpenAlex
    idioma: str | None = None       # código ISO 639-1, como "en"
    acceso_abierto: bool | None = None
    estado_acceso: str | None = None  # gold, green, hybrid, bronze, diamond o closed
    pais: str | None = None         # código ISO 3166-1 del país de la institución del primer autor


@dataclass
class DiversidadFuentes:
    encontradas: int = 0            # referencias que la verificación encontró
    sin_registro: int = 0           # de ellas, sin registro en OpenAlex o con error al consultarlo
    obras: list[DatosObra] = field(default_factory=list)

    def _contar(self, campo: str) -> Counter:
        return Counter(getattr(o, campo) for o in self.obras if getattr(o, campo) is not None)

    @property
    def idiomas(self) -> dict[str, int]:
        return dict(self._contar("idioma").most_common())

    @property
    def paises(self) -> dict[str, int]:
        return dict(self._contar("pais").most_common())

    @property
    def con_acceso_conocido(self) -> int:
        return sum(o.acceso_abierto is not None for o in self.obras)

    @property
    def acceso_abierto(self) -> int:
        return sum(o.acceso_abierto is True for o in self.obras)

    @property
    def proporcion_acceso_abierto(self) -> float | None:
        conocidas = self.con_acceso_conocido
        return self.acceso_abierto / conocidas if conocidas else None

    @staticmethod
    def _proporciones(conteo: dict[str, int]) -> dict[str, float]:
        total = sum(conteo.values())
        return {clave: n / total for clave, n in conteo.items()} if total else {}

    def a_dict(self) -> dict:
        return {"encontradas": self.encontradas, "con_registro": len(self.obras),
                "sin_registro": self.sin_registro,
                "idiomas": self.idiomas, "proporcion_por_idioma": self._proporciones(self.idiomas),
                "sin_idioma": len(self.obras) - sum(self.idiomas.values()),
                "acceso_abierto": self.acceso_abierto,
                "con_acceso_conocido": self.con_acceso_conocido,
                "proporcion_acceso_abierto": self.proporcion_acceso_abierto,
                "estados_acceso": dict(self._contar("estado_acceso").most_common()),
                "paises": self.paises, "proporcion_por_pais": self._proporciones(self.paises),
                "sin_pais": len(self.obras) - sum(self.paises.values()),
                "por_referencia": [vars(o) for o in self.obras]}


def datos_de_la_obra(numero: int, obra: dict) -> DatosObra:
    acceso = obra.get("open_access") or {}
    autorias = obra.get("authorships") or []
    primera = next((a for a in autorias if a.get("author_position") == "first"),
                   autorias[0] if autorias else {})
    paises = primera.get("countries") or [i["country_code"] for i in primera.get("institutions") or []
                                          if i.get("country_code")]
    return DatosObra(numero=numero, openalex=(obra.get("id") or "").rsplit("/", 1)[-1],
                     idioma=obra.get("language") or None,
                     acceso_abierto=acceso.get("is_oa"), estado_acceso=acceso.get("oa_status"),
                     pais=(paises[0].upper() if paises else None))


def calcular_diversidad(resultados: list[ResultadoVerificacion],
                        cliente: ClienteHTTP) -> DiversidadFuentes:
    """Diversidad de las fuentes, consultando en OpenAlex cada obra que la verificación encontró."""
    d = DiversidadFuentes()
    for numero, r in enumerate(resultados, start=1):
        if r.estado not in (Estado.CORRECTA, Estado.METADATOS_INCORRECTOS) or r.registro is None:
            continue
        d.encontradas += 1
        identificador = r.registro.identificador if r.registro.fuente == "openalex" else ""
        obra = None
        if r.registro.doi or identificador:  # sin DOI ni ID de OpenAlex no hay qué consultar
            try:
                obra = openalex.obtener_obra(cliente, doi=r.registro.doi, identificador=identificador)
            except ErrorServicio:
                obra = None
        if obra:
            d.obras.append(datos_de_la_obra(numero, obra))
        else:
            d.sin_registro += 1
    return d


def _distribucion(conteo: dict[str, int], nombres: dict[str, str], maximo: int | None = None) -> str:
    total = sum(conteo.values())
    partes = list(conteo.items())
    if maximo and len(partes) > maximo:
        otros = sum(n for _, n in partes[maximo:])
        partes = [*partes[:maximo], ("otros", otros)]
    return ", ".join(f"{nombres.get(clave, clave)} {n} ({porcentaje(n / total)})"
                     for clave, n in partes)


def describir(d: DiversidadFuentes) -> list[str]:
    """Resumen legible, para la consola y el reporte."""
    lineas = [f"Diversidad de las fuentes (OpenAlex): {d.encontradas} referencias encontradas, "
              f"{len(d.obras)} con registro en OpenAlex."]
    if not d.obras:
        lineas.append("  Sin registros en OpenAlex: la diversidad no se puede calcular.")
        return lineas
    sin_idioma = len(d.obras) - sum(d.idiomas.values())
    sin_pais = len(d.obras) - sum(d.paises.values())
    if d.idiomas:
        lineas.append("  Idioma: " + _distribucion(d.idiomas, IDIOMAS)
                      + (f"; sin dato {sin_idioma}" if sin_idioma else "") + ".")
    if d.con_acceso_conocido:
        lineas.append(f"  Acceso abierto: {d.acceso_abierto} de {d.con_acceso_conocido} "
                      f"({porcentaje(d.proporcion_acceso_abierto)}).")
    if d.paises:
        lineas.append("  País de la institución del primer autor: "
                      + _distribucion(d.paises, PAISES, MAXIMO_PAISES)
                      + (f"; sin dato {sin_pais}" if sin_pais else "") + ".")
    return lineas
