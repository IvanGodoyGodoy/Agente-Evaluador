"""Desempeño de la detección de referencias problemáticas (RF-17, PI2).

Compara el resultado de la verificación de cada referencia con una anotación manual y
calcula la precisión, el recall y el F1-score del evaluador como detector:

    precisión = VP / (VP + FP)   de las referencias señaladas, cuántas tienen un problema
    recall    = VP / (VP + FN)   de las referencias con un problema, cuántas se señalaron
    F1        = 2·VP / (2·VP + FP + FN), la media armónica de la precisión y el recall

Una referencia tiene un problema si la anotación la marca como inexistente o con metadatos
incorrectos (PI2), y el evaluador la señala si la informa como no encontrada o con
metadatos incorrectos. VP, FP, FN y VN son los verdaderos y falsos positivos y negativos.

- Las referencias anotadas como incompletas (sin datos para identificarlas) quedan fuera
  del cálculo: no son inexistentes ni tienen metadatos incorrectos.
- Los resultados no concluyentes de la verificación (datos insuficientes y no verificadas
  por error) quedan fuera por defecto, igual que en las tasas del RF-12. Con
  inconclusas="negativas" cuentan como no señaladas.

Además se calculan las mismas medidas por tipo de problema, la matriz de confusión con
todas las referencias comparadas y, en las de metadatos incorrectos detectadas, si el
evaluador indicó el campo anotado. Los totales suman las referencias de todos los
trabajos (micropromedio). No se usa un LLM.

La anotación se escribe en un CSV (ver ejemplos/anotacion_plantilla.csv):

    trabajo;numero;anotacion;campo;referencia;nota

  trabajo     nombre del archivo del trabajo (la extensión puede omitirse)
  numero      número de la referencia en el trabajo, como lo informan ingesta_cli y el reporte
  anotacion   correcta, inexistente, metadatos o incompleta
  campo       en las de metadatos, el campo que difiere: titulo, autores, anio o doi
              (varios, separados por coma)
  referencia  opcional: el comienzo de la referencia, para comprobar que el número
              corresponde a la misma referencia del reporte
  nota        opcional: no se usa
"""

import json
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

from evaluador.experimentacion.conjunto_referencia import leer_csv
from evaluador.metricas.citacion import CAMPOS
from evaluador.modelos import Estado
from evaluador.verificacion.comparador import normalizar

COLUMNAS = ("trabajo", "numero", "anotacion", "campo", "referencia", "nota")
OBLIGATORIAS = ("trabajo", "numero", "anotacion")

CORRECTA, INEXISTENTE, METADATOS, INCOMPLETA = "correcta", "inexistente", "metadatos", "incompleta"
ANOTACIONES = (CORRECTA, INEXISTENTE, METADATOS, INCOMPLETA)
CON_PROBLEMA = (INEXISTENTE, METADATOS)
# Lo que se acepta en la columna anotacion, ya normalizado (sin tildes ni mayúsculas).
_ANOTACION = {"correcta": CORRECTA, "inexistente": INEXISTENTE, "inventada": INEXISTENTE,
              "fabricada": INEXISTENTE, "no existe": INEXISTENTE, "metadatos": METADATOS,
              "metadatos incorrectos": METADATOS, "con metadatos incorrectos": METADATOS,
              "incompleta": INCOMPLETA}
_CAMPO = {"titulo": "titulo", "autores": "autores", "autor": "autores", "anio": "anio",
          "ano": "anio", "year": "anio", "doi": "doi"}

SENALADAS = (Estado.NO_ENCONTRADA, Estado.METADATOS_INCORRECTOS)
INCONCLUSAS = (Estado.DATOS_INSUFICIENTES, Estado.NO_VERIFICADA_ERROR)
MODOS_INCONCLUSAS = ("excluir", "negativas")
# Resultado del evaluador que corresponde a cada tipo de problema (medidas por tipo).
RESULTADO_DEL_TIPO = {INEXISTENTE: Estado.NO_ENCONTRADA, METADATOS: Estado.METADATOS_INCORRECTOS}
RESULTADOS = (Estado.CORRECTA, Estado.METADATOS_INCORRECTOS, Estado.NO_ENCONTRADA,
              Estado.DATOS_INSUFICIENTES, Estado.NO_VERIFICADA_ERROR)
FUERA = "fuera"
_EXTENSION = re.compile(r"\.(docx|pdf|txt|md)$")


class ErrorDeteccion(Exception):
    """La anotación o los reportes tienen errores; el mensaje los lista todos para
    corregirlos de una vez."""

    def __init__(self, errores: list[str]):
        self.errores = errores
        super().__init__("Se encontraron errores:\n  - " + "\n  - ".join(errores))


@dataclass
class Anotacion:
    """Lo que el revisor concluyó de una referencia al verificarla a mano."""

    trabajo: str
    numero: int
    anotacion: str        # correcta, inexistente, metadatos o incompleta
    campos: list[str] = field(default_factory=list)  # en las de metadatos: los que difieren
    referencia: str = ""  # comienzo de la referencia, para comprobar el número
    fila: int = 0         # fila del CSV, para los mensajes


@dataclass
class ReferenciaReportada:
    numero: int
    estado: Estado
    difiere: list[str] = field(default_factory=list)
    texto: str = ""


@dataclass
class ReporteLeido:
    """Lo que se usa de un reporte de evaluar_cli: el trabajo y el resultado de cada referencia."""

    archivo: str           # nombre del trabajo evaluado
    generado: str          # fecha del reporte, para usar el más reciente de cada trabajo
    referencias: list[ReferenciaReportada]
    ruta: str = ""         # nombre del JSON, para los mensajes


@dataclass
class Caso:
    """Una referencia anotada, comparada con el resultado del evaluador."""

    trabajo: str
    numero: int
    anotacion: str
    resultado: str         # lo que informó el evaluador (valor de Estado)
    clase: str             # VP, FP, FN, VN o "fuera"
    motivo: str = ""       # por qué quedó fuera del cálculo
    campos_anotados: list[str] = field(default_factory=list)
    campos_evaluador: list[str] = field(default_factory=list)

    @property
    def en_calculo(self) -> bool:
        return self.clase != FUERA

    @property
    def campo_identificado(self) -> bool | None:
        """En una referencia con metadatos incorrectos que el evaluador informó como tal y
        con el campo anotado: si el evaluador indicó ese campo (puede indicar otros más)."""
        if (not self.en_calculo or self.anotacion != METADATOS or not self.campos_anotados
                or self.resultado != Estado.METADATOS_INCORRECTOS.value):
            return None
        return set(self.campos_anotados) <= set(self.campos_evaluador)


@dataclass
class Medidas:
    vp: int = 0
    fp: int = 0
    fn: int = 0
    vn: int = 0

    def contar(self, real: bool, senalada: bool) -> None:
        if real and senalada:
            self.vp += 1
        elif senalada:
            self.fp += 1
        elif real:
            self.fn += 1
        else:
            self.vn += 1

    @property
    def precision(self) -> float | None:
        """None si el evaluador no señaló ninguna referencia."""
        return self.vp / (self.vp + self.fp) if self.vp + self.fp else None

    @property
    def recall(self) -> float | None:
        """None si ninguna referencia tiene un problema."""
        return self.vp / (self.vp + self.fn) if self.vp + self.fn else None

    @property
    def f1(self) -> float | None:
        denominador = 2 * self.vp + self.fp + self.fn
        return 2 * self.vp / denominador if denominador else None

    def a_dict(self) -> dict:
        return {"vp": self.vp, "fp": self.fp, "fn": self.fn, "vn": self.vn,
                "precision": self.precision, "recall": self.recall, "f1": self.f1}


@dataclass
class DesempenoDeteccion:
    casos: list[Caso]
    inconclusas: str = "excluir"
    avisos: list[str] = field(default_factory=list)
    reportes: list[str] = field(default_factory=list)  # nombres de los reportes usados

    @property
    def en_calculo(self) -> list[Caso]:
        return [c for c in self.casos if c.en_calculo]

    @property
    def trabajos(self) -> list[str]:
        return sorted({c.trabajo for c in self.casos})

    @property
    def total(self) -> Medidas:
        m = Medidas()
        for c in self.en_calculo:
            m.contar(c.anotacion in CON_PROBLEMA, c.clase in ("VP", "FP"))
        return m

    @property
    def por_tipo(self) -> dict[str, Medidas]:
        """Cada tipo contra el resto: un inexistente que el evaluador informa con metadatos
        incorrectos cuenta como detectado en el total, pero no en su tipo."""
        medidas = {}
        for tipo, resultado in RESULTADO_DEL_TIPO.items():
            m = Medidas()
            for c in self.en_calculo:
                m.contar(c.anotacion == tipo, c.resultado == resultado.value)
            medidas[tipo] = m
        return medidas

    @property
    def por_trabajo(self) -> dict[str, Medidas]:
        medidas = {t: Medidas() for t in self.trabajos}
        for c in self.en_calculo:
            medidas[c.trabajo].contar(c.anotacion in CON_PROBLEMA, c.clase in ("VP", "FP"))
        return medidas

    @property
    def matriz(self) -> dict[str, dict[str, int]]:
        """Filas: anotación; columnas: resultado del evaluador. Incluye las que quedan fuera."""
        tabla = {a: {r.value: 0 for r in RESULTADOS} for a in ANOTACIONES}
        for c in self.casos:
            tabla[c.anotacion][c.resultado] += 1
        return tabla

    @property
    def fuera(self) -> dict[str, int]:
        return dict(Counter(c.motivo for c in self.casos if not c.en_calculo))

    @property
    def campos(self) -> tuple[int, int]:
        """(identificados, evaluables): en cuántas referencias con metadatos incorrectos
        detectadas el evaluador indicó el campo anotado."""
        evaluables = [c.campo_identificado for c in self.casos if c.campo_identificado is not None]
        return sum(evaluables), len(evaluables)

    def a_dict(self) -> dict:
        identificados, evaluables = self.campos
        return {
            "inconclusas": self.inconclusas,
            "trabajos": len(self.trabajos), "referencias_anotadas": len(self.casos),
            "en_calculo": len(self.en_calculo),
            "total": self.total.a_dict(),
            "por_tipo": {t: m.a_dict() for t, m in self.por_tipo.items()},
            "campo_identificado": {"identificados": identificados, "evaluables": evaluables},
            "fuera_del_calculo": self.fuera,
            "matriz_confusion": self.matriz,
            "por_trabajo": {t: m.a_dict() for t, m in self.por_trabajo.items()},
            "reportes": self.reportes,
            "avisos": self.avisos,
            "casos": [{**asdict(c), "campo_identificado": c.campo_identificado}
                      for c in self.casos],
        }


# ---------------------------------------------------------------------- lectura
def clave_trabajo(nombre: str) -> str:
    """Nombre con que se emparejan la anotación y los reportes: sin carpeta, sin extensión y
    en minúsculas, de modo que el mismo trabajo evaluado en Word o en PDF coincide."""
    nombre = re.split(r"[\\/]", nombre.strip())[-1].lower()
    return _EXTENSION.sub("", nombre)


def leer_anotacion(ruta: str | Path) -> tuple[list[Anotacion], list[str]]:
    """Lee y valida el CSV de anotación. Devuelve (anotaciones, avisos).

    Lanza ErrorDeteccion con todos los errores encontrados, si los hay.
    """
    ruta = Path(ruta)
    errores: list[str] = []
    avisos: list[str] = []
    anotaciones: list[Anotacion] = []
    vistas: dict[tuple[str, int], int] = {}
    for linea, fila in leer_csv(ruta, COLUMNAS, OBLIGATORIAS, errores):
        donde = f"{ruta.name}, fila {linea}"
        trabajo = fila.get("trabajo", "")
        if not trabajo:
            errores.append(f"{donde}: falta el trabajo")
            continue
        numero = re.fullmatch(r"(\d+)(\.0+)?", fila.get("numero", ""))  # Excel guarda 5 como 5.0
        if not numero or int(numero[1]) < 1:
            errores.append(f"{donde}: el número «{fila.get('numero', '')}» no es un entero "
                           f"positivo")
            continue
        etiqueta = _ANOTACION.get(normalizar(fila.get("anotacion", "")))
        if etiqueta is None:
            errores.append(f"{donde}: anotación «{fila.get('anotacion', '')}» desconocida "
                           f"(use {', '.join(ANOTACIONES)})")
            continue
        campos: list[str] = []
        for parte in re.split(r"[,;/+]", fila.get("campo", "")):
            if not parte.strip():
                continue
            campo = _CAMPO.get(normalizar(parte))
            if campo is None:
                errores.append(f"{donde}: campo «{parte.strip()}» desconocido "
                               f"(use {', '.join(CAMPOS)})")
            elif campo not in campos:
                campos.append(campo)
        if campos and etiqueta != METADATOS:
            avisos.append(f"{donde}: el campo solo se usa en las referencias con metadatos "
                          f"incorrectos; se ignora")
            campos = []
        clave = (clave_trabajo(trabajo), int(numero[1]))
        if clave in vistas:
            errores.append(f"{donde}: la referencia {clave[1]} de {trabajo} ya está anotada "
                           f"en la fila {vistas[clave]}")
            continue
        vistas[clave] = linea
        anotaciones.append(Anotacion(trabajo, clave[1], etiqueta, campos,
                                     fila.get("referencia", ""), linea))
    if not anotaciones and not errores:
        errores.append(f"{ruta.name}: no tiene referencias anotadas")
    if errores:
        raise ErrorDeteccion(errores)
    return anotaciones, avisos


def leer_reporte(ruta: str | Path) -> ReporteLeido:
    """Lee un reporte JSON de evaluar_cli. Lanza ValueError si el archivo no lo es."""
    ruta = Path(ruta)
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"{ruta.name}: no se pudo leer como JSON ({e})")
    esquema = str(datos.get("esquema", "")) if isinstance(datos, dict) else ""
    if not esquema.startswith("reporte-evaluador/"):
        raise ValueError(f"{ruta.name}: no es un reporte de evaluar_cli")
    try:
        referencias = [ReferenciaReportada(int(r["numero"]), Estado(r["estado"]),
                                           list(r.get("difiere") or []), r.get("texto") or "")
                       for r in datos["referencias"]]
        archivo = str(datos["trabajo"]["archivo"])
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError(f"{ruta.name}: el reporte no tiene el formato esperado ({e})")
    return ReporteLeido(archivo, str(datos.get("generado", "")), referencias, ruta.name)


def leer_reportes(rutas: list[str | Path]) -> tuple[list[ReporteLeido], list[str]]:
    """Lee los reportes indicados, como archivos JSON o como carpetas (se leen sus .json).
    Devuelve (reportes, avisos); los JSON que no son reportes se omiten con un aviso."""
    reportes: list[ReporteLeido] = []
    avisos: list[str] = []
    errores: list[str] = []
    for ruta in map(Path, rutas):
        if ruta.is_dir():
            archivos = sorted(ruta.glob("*.json"))
            if not archivos:
                avisos.append(f"la carpeta {ruta} no tiene archivos JSON")
        elif ruta.is_file():
            archivos = [ruta]
        else:
            errores.append(f"No existe {ruta}")
            continue
        for archivo in archivos:
            try:
                reportes.append(leer_reporte(archivo))
            except ValueError as e:
                avisos.append(f"{e}; se omite")
    if errores:
        raise ErrorDeteccion(errores)
    return reportes, avisos


# ---------------------------------------------------------------------- comparación
def _cantidad(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


def clasificar(anotacion: str, resultado: Estado, inconclusas: str = "excluir") -> tuple[str, str]:
    """Clase de una referencia (VP, FP, FN o VN), o FUERA con el motivo."""
    if anotacion == INCOMPLETA:
        return FUERA, "anotada como incompleta"
    if resultado in INCONCLUSAS and inconclusas == "excluir":
        return FUERA, f"resultado no concluyente: {resultado.value}"
    senalada = resultado in SENALADAS
    if anotacion in CON_PROBLEMA:
        return ("VP" if senalada else "FN"), ""
    return ("FP" if senalada else "VN"), ""


def _coincide(fragmento: str, texto: str) -> bool:
    """True si la mayoría de las palabras del fragmento anotado están en la referencia del
    reporte. Sirve para notar una numeración desfasada entre la anotación y el reporte."""
    palabras = [p for p in normalizar(fragmento).split() if len(p) >= 3 or p.isdigit()]
    if not palabras or not texto:
        return True
    del_texto = set(normalizar(texto).split())
    return sum(p in del_texto for p in palabras) / len(palabras) >= 0.6


def comparar(anotaciones: list[Anotacion], reportes: list[ReporteLeido],
             inconclusas: str = "excluir") -> DesempenoDeteccion:
    """Compara la anotación con el reporte más reciente de cada trabajo anotado."""
    if inconclusas not in MODOS_INCONCLUSAS:
        raise ValueError(f"inconclusas debe ser {' o '.join(MODOS_INCONCLUSAS)}")
    avisos: list[str] = []
    por_trabajo: dict[str, ReporteLeido] = {}
    cantidad = Counter(clave_trabajo(r.archivo) for r in reportes)
    for r in reportes:
        clave = clave_trabajo(r.archivo)
        if clave not in por_trabajo or r.generado > por_trabajo[clave].generado:
            por_trabajo[clave] = r
    anotados: dict[str, list[Anotacion]] = {}
    for a in anotaciones:
        anotados.setdefault(clave_trabajo(a.trabajo), []).append(a)

    casos: list[Caso] = []
    usados: list[str] = []
    for clave, lista in anotados.items():
        reporte = por_trabajo.get(clave)
        if reporte is None:
            avisos.append(f"no hay un reporte de {lista[0].trabajo}: "
                          + ("su referencia anotada no entra" if len(lista) == 1 else
                             f"sus {len(lista)} referencias anotadas no entran")
                          + " en el cálculo")
            continue
        usados.append(reporte.ruta)
        if cantidad[clave] > 1:
            avisos.append(f"{reporte.archivo} tiene {cantidad[clave]} reportes: se usa el más "
                          f"reciente ({reporte.ruta})")
        referencias = {r.numero: r for r in reporte.referencias}
        for a in sorted(lista, key=lambda a: a.numero):
            ref = referencias.get(a.numero)
            if ref is None:
                avisos.append(f"{reporte.archivo}: la referencia {a.numero} no está en el "
                              f"reporte, que tiene {len(referencias)}; no entra en el cálculo")
                continue
            if a.referencia and not _coincide(a.referencia, ref.texto):
                avisos.append(f"{reporte.archivo}, referencia {a.numero}: la anotación dice "
                              f"«{a.referencia}» y el reporte «{ref.texto[:60]}»; revise la "
                              f"numeración")
            clase, motivo = clasificar(a.anotacion, ref.estado, inconclusas)
            casos.append(Caso(reporte.archivo, a.numero, a.anotacion, ref.estado.value, clase,
                              motivo, a.campos, ref.difiere))
        sin_anotar = sorted(set(referencias) - {a.numero for a in lista})
        if sin_anotar:
            avisos.append(f"{reporte.archivo}: "
                          + _cantidad(len(sin_anotar), "referencia sin anotar",
                                      "referencias sin anotar")
                          + f" ({', '.join(map(str, sin_anotar))}) no "
                          + ("entra" if len(sin_anotar) == 1 else "entran") + " en el cálculo")
    sin_anotacion = len(set(por_trabajo) - set(anotados))
    if sin_anotacion:
        avisos.append(("1 trabajo con reporte no tiene anotación y no entra" if sin_anotacion == 1
                       else f"{sin_anotacion} trabajos con reporte no tienen anotación y no entran")
                      + " en el cálculo")
    return DesempenoDeteccion(casos, inconclusas, avisos, usados)


# ---------------------------------------------------------------------- presentación
def decimal(valor: float | None, cifras: int = 2) -> str:
    """0.9333 -> '0,93' (coma decimal, como en la tesis); '' si no hay valor."""
    return "" if valor is None else f"{valor:.{cifras}f}".replace(".", ",")


def _medida(valor: float | None, parte: int, todo: int, de_que: str, sin_valor: str) -> str:
    if valor is None:
        return f"sin valor: {sin_valor}"
    return f"{decimal(valor)} ({parte} de {todo} {de_que})"


NOMBRE_TIPO = {INEXISTENTE: "Inexistentes", METADATOS: "Con metadatos incorrectos"}
ENCABEZADO_MATRIZ = {"correcta": "correcta", "con metadatos incorrectos": "metadatos",
                     "no encontrada": "no encontr.", "datos insuficientes": "insuficientes",
                     "no verificada por error": "error"}


def describir(d: DesempenoDeteccion) -> list[str]:
    """Resumen legible, para la consola."""
    t = d.total
    lineas = [f"Desempeño de la detección (RF-17): "
              f"{_cantidad(len(d.trabajos), 'trabajo', 'trabajos')}, "
              f"{_cantidad(len(d.casos), 'referencia anotada', 'referencias anotadas')}, "
              f"{len(d.en_calculo)} en el cálculo.",
              "  Precisión: " + _medida(t.precision, t.vp, t.vp + t.fp,
                                        "señaladas tienen un problema",
                                        "el evaluador no señaló ninguna referencia") + ".",
              "  Recall:    " + _medida(t.recall, t.vp, t.vp + t.fn,
                                        "con un problema fueron señaladas",
                                        "ninguna referencia anotada tiene un problema") + ".",
              f"  F1:        {decimal(t.f1) or 'sin valor'}.",
              "  Por tipo:"]
    for tipo, m in d.por_tipo.items():
        lineas.append(f"    {NOMBRE_TIPO[tipo]}: precisión {decimal(m.precision) or '-'}, "
                      f"recall {decimal(m.recall) or '-'}, F1 {decimal(m.f1) or '-'} "
                      f"({m.vp + m.fn} anotadas, {m.vp + m.fp} informadas así).")
    identificados, evaluables = d.campos
    if evaluables:
        lineas.append(f"  Campo que difiere: el evaluador indicó el anotado en {identificados} "
                      f"de {evaluables}.")
    if d.fuera:
        lineas.append("  Fuera del cálculo: "
                      + "; ".join(f"{motivo} {n}" for motivo, n in d.fuera.items()) + ".")
    if d.inconclusas == "negativas":
        lineas.append("  Los resultados no concluyentes se contaron como no señalados.")
    lineas.append("  Matriz de confusión (filas: anotación; columnas: resultado del evaluador):")
    columnas = [ENCABEZADO_MATRIZ[r.value] for r in RESULTADOS]
    lineas.append("    " + " " * 12 + "".join(f"{c:>15}" for c in columnas))
    for anotacion, fila in d.matriz.items():
        if any(fila.values()):
            lineas.append(f"    {anotacion:<12}" + "".join(f"{n:>15}" for n in fila.values()))
    return lineas
