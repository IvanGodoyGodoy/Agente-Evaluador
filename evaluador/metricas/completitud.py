"""Módulo 4: completitud de la búsqueda de un trabajo (RF-11).

El agente busca estudios con la pregunta del trabajo y un LLM juzga su pertinencia (RF-07).
Aquí, con reglas y sin LLM, todos los estudios que juzgó pertinentes se comparan con las
referencias del trabajo, con las mismas reglas del recall (mismo DOI o mismo título:
desempeno.coincidencia). No se cortan en los k primeros de su orden: con una pregunta amplia
el agente juzga pertinentes cientos de estudios, y entre los de un mismo puntaje el orden no
indica cuál es más pertinente. El resultado es una estimación:

- cobertura: la proporción de esos estudios pertinentes que el trabajo cita;
- estudios potencialmente omitidos: los pertinentes que no cita, con el puntaje y el motivo
  que dio el LLM, para que el docente los revise.

La estimación es tan buena como la búsqueda del agente, que se valida en el experimento
(PI1), y depende del juicio del LLM: un estudio señalado puede no ser pertinente. Por eso la
tesis revisa a mano una muestra de los omitidos.

Para no contar como omitidos estudios que el estudiante no podía encontrar o que excluyó
con sus propios criterios:
- el agente usa como fecha límite la fecha de búsqueda que informa el trabajo (la última
  fecha concreta que da al hablar de su búsqueda, como el ítem 13 de PRISMA-S) o la que se
  indique a mano;
- si el trabajo declara un período de publicación («entre 2013 y 2024»), los estudios
  pertinentes fuera de él no se cuentan: se listan aparte.
"""

import calendar
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import date

from evaluador.busqueda.agente import PARADA_CANDIDATOS
from evaluador.ingesta.busqueda_reportada import MESES
from evaluador.metricas.citacion import porcentaje
from evaluador.metricas.desempeno import POR_DOI, POR_TITULO, POR_TITULO_PARCIAL, coincidencia
from evaluador.metricas.prisma_s import CONTEXTO_BUSQUEDA, FECHA_CONCRETA, frase
from evaluador.modelos import (Estado, EstudioIncluido, InformacionBusqueda,
                               RegistroBibliografico, ResultadoBusqueda, ResultadoVerificacion)

NUMERO_MES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
              "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10,
              "noviembre": 11, "diciembre": 12, "january": 1, "february": 2, "march": 3,
              "april": 4, "may": 5, "june": 6, "july": 7, "august": 8, "september": 9,
              "october": 10, "november": 11, "december": 12}
NOMBRE_MES = ["", "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
              "septiembre", "octubre", "noviembre", "diciembre"]
# Si un estudio coincide con varias referencias o versiones, vale la coincidencia más segura.
PRIORIDAD = {POR_DOI: 0, POR_TITULO: 1, POR_TITULO_PARCIAL: 2}
NUMEROS = {"dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8,
           "nueve": 9, "diez": 10, "quince": 15, "veinte": 20, "two": 2, "three": 3, "four": 4,
           "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "fifteen": 15,
           "twenty": 20}


def _anio(nombre: str) -> str:
    """Un año, que puede venir precedido de «el», «el año», un mes o un día y un mes."""
    return (rf"(?:(?:el|los)\s+(?:años?\s+)?|años?\s+)?(?:(?:\d{{1,2}}\s+(?:de\s+)?)?{MESES}\s+"
            rf"(?:de\s+|del\s+)?)?(?P<{nombre}>(?:19|20)\d\d)\b")


# Período de publicación que el trabajo declara en sus criterios, en años.
RANGO = re.compile(
    rf"\b(?:entre|between)\s+{_anio('desde')}\s+(?:y|e|and)\s+{_anio('hasta')}"
    rf"|\b(?:desde|from|de)\s+{_anio('desde2')}\s+(?:hasta|a|al|to|until)\s+{_anio('hasta2')}"
    r"|\b(?P<desde3>(?:19|20)\d\d)\s*[-–—]\s*(?P<hasta3>(?:19|20)\d\d)\b", re.IGNORECASE)
DESDE = re.compile(rf"\b(?:desde|a\s+partir\s+del?|since)\s+{_anio('desde')}", re.IGNORECASE)
HASTA = re.compile(rf"\b(?:hasta|until|up\s+to)\s+{_anio('hasta')}", re.IGNORECASE)
ULTIMOS = re.compile(rf"\b(?:[uú]ltim[oa]s|last|past)\s+(?P<n>\d{{1,2}}|{'|'.join(NUMEROS)})\s+"
                     r"(?:años|years)\b", re.IGNORECASE)
# La frase debe hablar de publicaciones o de criterios, no de otra cosa con años.
CONTEXTO_PERIODO = re.compile(r"public|inclu|criteri|per[ií]odo|considera|años|years|fecha"
                              r"|date", re.IGNORECASE)


# ---------------------------------------------------------------------- fecha límite
def interpretar_fecha(texto: str) -> date | None:
    """«12 de agosto de 2024», «agosto de 2024», «August 12, 2024», «12/08/2024» o
    «2024-08-12» -> fecha. Un mes sin día se toma como su último día."""
    t = " ".join(texto.lower().split())
    if m := re.fullmatch(r"((?:19|20)\d\d)-(\d\d)-(\d\d)", t):
        anio, mes, dia = int(m[1]), int(m[2]), int(m[3])
    elif m := re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-]((?:19|20)\d\d)", t):
        dia, mes, anio = int(m[1]), int(m[2]), int(m[3])  # día/mes/año, salvo que no pueda serlo
        if mes > 12 >= dia:
            dia, mes = mes, dia
    else:
        mes = next((n for nombre, n in NUMERO_MES.items() if re.search(rf"\b{nombre}\b", t)), None)
        numeros = [int(n) for n in re.findall(r"\d+", t)]
        anio = next((n for n in numeros if n >= 1900), None)
        if mes is None or anio is None:
            return None
        dia = next((n for n in numeros if n < 100), calendar.monthrange(anio, mes)[1])
    try:
        return date(anio, mes, dia)
    except ValueError:
        return None


def fecha_en_palabras(iso: str) -> str:
    """'2024-08-12' -> '12 de agosto de 2024'."""
    d = date.fromisoformat(iso)
    return f"{d.day} de {NOMBRE_MES[d.month]} de {d.year}"


@dataclass
class FechaLimite:
    """Hasta qué fecha de publicación busca el agente: la fecha de la búsqueda del trabajo."""

    fecha: str | None = None  # "AAAA-MM-DD"; None si no se conoce
    origen: str = ""          # "informada" por el trabajo o "indicada" al evaluar
    evidencia: str = ""       # la frase del trabajo que la informa


def fecha_limite(busqueda: InformacionBusqueda, indicada: str | None = None) -> FechaLimite:
    """La fecha indicada al evaluar o, si no hay, la última fecha concreta que el trabajo da
    al hablar de su búsqueda: si la búsqueda se actualizó, vale la fecha de la actualización."""
    if indicada:
        return FechaLimite(date.fromisoformat(indicada).isoformat(), "indicada")
    texto = busqueda.texto_proceso or busqueda.texto
    mejor: tuple[date, str] | None = None
    for m in FECHA_CONCRETA.finditer(texto):
        f = frase(texto, m.start(), m.end())
        valor = interpretar_fecha(m.group(0)) if CONTEXTO_BUSQUEDA.search(f) else None
        if valor and (mejor is None or valor > mejor[0]):
            mejor = (valor, f)
    if mejor is None:
        return FechaLimite()
    return FechaLimite(mejor[0].isoformat(), "informada", mejor[1])


# ---------------------------------------------------------------------- período
@dataclass
class Periodo:
    """Período de publicación que el trabajo declara en sus criterios, en años."""

    desde: int | None = None
    hasta: int | None = None
    evidencia: str = ""

    def incluye(self, anio: int | None) -> bool:
        """Sin año conocido, el estudio se cuenta: no hay cómo saber que quedó fuera."""
        if anio is None:
            return True
        return ((self.desde is None or anio >= self.desde)
                and (self.hasta is None or anio <= self.hasta))

    def __str__(self) -> str:
        if self.desde and self.hasta:
            return f"{self.desde} a {self.hasta}"
        if self.desde:
            return f"desde {self.desde}"
        return f"hasta {self.hasta}" if self.hasta else ""


def _grupo(m: re.Match, *nombres: str) -> int | None:
    valor = next((m.group(n) for n in nombres if n in m.re.groupindex and m.group(n)), None)
    return int(valor) if valor else None


def periodo_declarado(busqueda: InformacionBusqueda, anio_busqueda: int | None = None) -> Periodo:
    """El primer período de publicación que declara la sección de método: «entre 2013 y
    2024», «desde 2015», «hasta diciembre de 2023», «2013-2024» o «los últimos cinco años»
    (este último se cuenta desde el año de la búsqueda, si se conoce)."""
    texto = busqueda.texto or busqueda.texto_proceso
    coincidencias = sorted(((m.start(), orden, m) for orden, patron in
                            enumerate((RANGO, DESDE, HASTA, ULTIMOS))
                            for m in patron.finditer(texto)), key=lambda c: (c[0], c[1]))
    for _, _, m in coincidencias:
        f = frase(texto, m.start(), m.end())
        if not CONTEXTO_PERIODO.search(f):
            continue
        if m.re is ULTIMOS:
            if anio_busqueda is None:
                continue
            n = m.group("n").lower()
            desde, hasta = anio_busqueda - (int(n) if n.isdigit() else NUMEROS[n]) + 1, None
        else:
            desde = _grupo(m, "desde", "desde2", "desde3")
            hasta = _grupo(m, "hasta", "hasta2", "hasta3")
        if desde and hasta and desde > hasta:
            continue
        return Periodo(desde, hasta, f)
    return Periodo()


# ---------------------------------------------------------------------- estimación
@dataclass
class EstudioPertinente:
    """Un estudio que el agente juzgó pertinente."""

    posicion: int            # en el orden completo del agente (1 = primero)
    titulo: str
    primer_autor: str
    anio: int | None
    doi: str
    fuente: str
    puntaje: int | None      # juicio del LLM, de 0 a 3
    motivo: str              # explicación breve del LLM
    referencia: int | None = None  # N.º de la referencia del trabajo que lo cita
    criterio: str = ""             # cómo coincide: "doi", "titulo" o "titulo_parcial"


@dataclass
class EstimacionCompletitud:
    pregunta: str
    fecha_limite: FechaLimite
    periodo: Periodo
    citados: list[EstudioPertinente] = field(default_factory=list)
    omitidos: list[EstudioPertinente] = field(default_factory=list)
    fuera_de_periodo: list[EstudioPertinente] = field(default_factory=list)
    busqueda_completa: bool = True
    avisos: list[str] = field(default_factory=list)
    busqueda: dict = field(default_factory=dict)  # resumen de la búsqueda del agente

    @property
    def considerados(self) -> int:
        """Pertinentes que se comparan: los citados y los omitidos dentro del período."""
        return len(self.citados) + len(self.omitidos)

    @property
    def cobertura(self) -> float | None:
        """None si el agente no encontró estudios pertinentes (no se puede estimar)."""
        return len(self.citados) / self.considerados if self.considerados else None

    @property
    def pertinentes(self) -> int:
        return self.considerados + len(self.fuera_de_periodo)

    def por_puntaje(self, estudios: list[EstudioPertinente] | None = None) -> dict[int, int]:
        """{3: n, 2: m}: cuántos estudios hay con cada puntaje (todos los pertinentes si no se
        indica una lista), de mayor a menor."""
        if estudios is None:
            estudios = self.citados + self.omitidos + self.fuera_de_periodo
        conteo = Counter(s.puntaje for s in estudios)
        return {p: conteo[p] for p in sorted(conteo, key=lambda p: -(p or 0))}

    def a_dict(self) -> dict:
        return {
            "cobertura": self.cobertura, "considerados": self.considerados,
            "citados": len(self.citados), "omitidos": len(self.omitidos),
            "fuera_de_periodo": len(self.fuera_de_periodo), "pertinentes": self.pertinentes,
            "pertinentes_por_puntaje": {str(p): n for p, n in self.por_puntaje().items()},
            "omitidos_por_puntaje": {str(p): n for p, n in self.por_puntaje(self.omitidos).items()},
            "pregunta": self.pregunta,
            "fecha_limite": asdict(self.fecha_limite), "periodo": asdict(self.periodo),
            "busqueda_completa": self.busqueda_completa, "avisos": self.avisos,
            "busqueda": self.busqueda,
            "estudios_omitidos": [asdict(s) for s in self.omitidos],
            "estudios_citados": [asdict(s) for s in self.citados],
            "estudios_fuera_de_periodo": [asdict(s) for s in self.fuera_de_periodo],
        }


def _versiones(numero: int, resultado: ResultadoVerificacion) -> list[tuple[int, EstudioIncluido]]:
    """Las formas en que una referencia puede coincidir con un estudio: tal como se citó y
    como se encontró al verificarla. Así cuenta como citado un estudio cuya referencia trae
    un error, como el año. El DOI citado no se usa si la verificación encontró la obra con
    otro DOI (por ejemplo, el DOI de otra obra)."""
    ref = resultado.referencia
    autor = ref.autores[0] if ref.autores else ""
    doi_citado = "" if "doi" in resultado.campos_distintos else ref.doi
    versiones = []
    if ref.titulo or doi_citado:
        versiones.append((numero, EstudioIncluido(titulo=ref.titulo, doi=doi_citado,
                                                  anio=ref.anio, primer_autor=autor)))
    r = resultado.registro
    if r is not None and resultado.estado in (Estado.CORRECTA, Estado.METADATOS_INCORRECTOS):
        versiones.append((numero, EstudioIncluido(titulo=r.titulo, doi=r.doi, anio=r.anio,
                                                  primer_autor=autor)))
    return versiones


def _registro(candidato: dict) -> RegistroBibliografico:
    """Un estudio del detalle del agente, con los datos que usa la coincidencia (como en
    experimentacion.recall, que también ubica estudios después del puesto k)."""
    return RegistroBibliografico(candidato.get("fuente", ""), candidato.get("titulo", ""),
                                 [candidato["primer_autor"]] if candidato.get("primer_autor") else [],
                                 candidato.get("anio"), doi=candidato.get("doi") or "")


def _resumen_busqueda(b: ResultadoBusqueda) -> dict:
    d = b.detalle
    return {
        "consultas": b.consultas, "ciclos": len(d.get("ciclos", [])),
        "criterio_parada": d.get("criterio_parada", ""),
        "estudios_encontrados": d.get("total_candidatos"),
        "estudios_juzgados": d.get("total_juzgados"),
        "estudios_pertinentes": d.get("total_pertinentes"),
        "umbral_pertinencia": d.get("parametros", {}).get("umbral_pertinencia"),
        "tope_candidatos": d.get("parametros", {}).get("max_candidatos"),
        "modelo": (d.get("llm") or {}).get("modelo", ""),
        "modelos_respuesta": d.get("modelos_respuesta", []), "semilla": d.get("semilla"),
        "uso_llm": d.get("uso_llm", {}), "duracion_segundos": d.get("duracion_seg"),
        "fecha_ejecucion": b.fecha_ejecucion, "errores": b.errores,
    }


def estimar_completitud(busqueda: ResultadoBusqueda, resultados: list[ResultadoVerificacion],
                        limite: FechaLimite, periodo: Periodo) -> EstimacionCompletitud:
    """Compara todos los estudios que el agente juzgó pertinentes con las referencias del
    trabajo. `resultados` es la verificación de sus referencias, en orden."""
    candidatos = busqueda.detalle.get("candidatos")
    if busqueda.metodo != "agente" or candidatos is None:
        raise ValueError("La completitud se estima con la búsqueda del agente, que juzga la "
                         "pertinencia de los estudios.")
    versiones = [v for n, r in enumerate(resultados, start=1) for v in _versiones(n, r)]
    c = EstimacionCompletitud(pregunta=busqueda.pregunta, fecha_limite=limite, periodo=periodo,
                              busqueda_completa=busqueda.completa,
                              busqueda=_resumen_busqueda(busqueda))
    # El detalle trae todos los estudios en el orden del agente: primero los de mayor puntaje.
    for candidato in candidatos:
        if not candidato.get("pertinente"):
            continue
        registro = _registro(candidato)
        estudio = EstudioPertinente(
            posicion=candidato["posicion"], titulo=registro.titulo,
            primer_autor=candidato.get("primer_autor") or "", anio=registro.anio,
            doi=registro.doi, fuente=registro.fuente, puntaje=candidato.get("puntaje"),
            motivo=candidato.get("motivo", ""))
        for numero, version in versiones:
            criterio = coincidencia(version, registro)
            if criterio and (not estudio.criterio or PRIORIDAD[criterio] < PRIORIDAD[estudio.criterio]):
                estudio.referencia, estudio.criterio = numero, criterio
                if criterio == POR_DOI:
                    break
        if estudio.referencia is not None:
            c.citados.append(estudio)
        elif periodo.incluye(registro.anio):
            c.omitidos.append(estudio)
        else:
            c.fuera_de_periodo.append(estudio)
    if not limite.fecha:
        c.avisos.append("El trabajo no informa la fecha de su búsqueda y no se indicó una al "
                        "evaluarlo: entre los omitidos puede haber estudios publicados después "
                        "del trabajo.")
    if busqueda.detalle.get("criterio_parada") == PARADA_CANDIDATOS:
        tope = c.busqueda.get("tope_candidatos")
        c.avisos.append(f"El agente se detuvo al llegar a su tope de {tope or 'estudios'} "
                        "estudios revisados: puede haber estudios pertinentes que no alcanzó a "
                        "juzgar, así que la cobertura real podría ser menor.")
    if not busqueda.completa:
        c.avisos.append("La búsqueda del agente quedó incompleta (" + "; ".join(busqueda.errores[:2])
                        + "): pueden faltar estudios pertinentes. Conviene volver a evaluar el "
                          "trabajo.")
    return c


# ---------------------------------------------------------------------- resumen
def estudios(n: int, adjetivo: str = "pertinente") -> str:
    """3 -> '3 estudios pertinentes'; 1 -> '1 estudio pertinente'."""
    return f"{n} estudio {adjetivo}" if n == 1 else f"{n} estudios {adjetivo}s"


def puntajes(conteo: dict[int, int]) -> str:
    """{3: 312, 2: 234} -> '312 con puntaje 3 y 234 con puntaje 2'."""
    partes = [f"{n} con puntaje {p}" for p, n in conteo.items()]
    return " y ".join(partes) if len(partes) < 3 else ", ".join(partes[:-1]) + " y " + partes[-1]


def costo(uso: dict) -> str:
    valor = (uso or {}).get("costo_usd")
    return "no calculado" if valor is None else f"US$ {valor:.4f}".replace(".", ",")


def describir(c: EstimacionCompletitud | None, mostrar: int = 5) -> list[str]:
    """Resumen para la consola."""
    if c is None:
        return ["Completitud de la búsqueda: no evaluada (se estima con --completitud)."]
    if c.cobertura is None:
        lineas = ["Completitud de la búsqueda: el agente no encontró estudios pertinentes; no se "
                  "puede estimar."]
    else:
        lineas = [f"Completitud de la búsqueda: el trabajo cita {len(c.citados)} de "
                  f"{estudios(c.considerados)} que encontró el agente "
                  f"({porcentaje(c.cobertura)}).",
                  "  Pertinentes según el LLM: " + puntajes(c.por_puntaje()) + ".",
                  f"  Potencialmente omitidos: {len(c.omitidos)}"
                  + (". Los de mayor puntaje:" if c.omitidos else ".")]
        for s in c.omitidos[:mostrar]:
            titulo = s.titulo if len(s.titulo) <= 90 else s.titulo[:87].rstrip() + "…"
            lineas.append(f"    [{s.posicion}] {titulo}" + (f" ({s.anio})" if s.anio else ""))
    limite = (f"{fecha_en_palabras(c.fecha_limite.fecha)} ({c.fecha_limite.origen})"
              if c.fecha_limite.fecha else "ninguna")
    periodo = (f"; período del trabajo: {c.periodo}" if str(c.periodo) else "")
    fuera = (f" ({estudios(len(c.fuera_de_periodo))} fuera de él, sin contar)"
             if c.fuera_de_periodo else "")
    lineas.append(f"  Fecha límite: {limite}{periodo}{fuera}.")
    b = c.busqueda
    consultas, ciclos = len(b.get("consultas", [])), b.get("ciclos", 0)
    lineas.append(f"  Búsqueda del agente: {consultas} consulta{'s' * (consultas != 1)} en "
                  f"{ciclos} ciclo{'s' * (ciclos != 1)}, {estudios(b.get('estudios_juzgados') or 0, 'juzgado')}; "
                  f"costo estimado {costo(b.get('uso_llm'))}.")
    lineas += [f"  Aviso: {a}" for a in c.avisos]
    return lineas
