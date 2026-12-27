"""Versión legible del reporte (RF-15): una página HTML para el docente.

Se genera a partir del JSON del reporte, sin otros datos, así que se puede volver a generar
desde un reporte guardado. Es un archivo autocontenido (sin recursos externos), que se abre
en el navegador y se puede imprimir o guardar como PDF. Todo el texto que viene del trabajo
o de las fuentes se escapa antes de insertarlo.
"""

from html import escape

from evaluador.metricas.citacion import CAMPOS, porcentaje
from evaluador.metricas.completitud import costo, estudios, fecha_en_palabras, puntajes
from evaluador.metricas.diversidad import IDIOMAS, PAISES
from evaluador.metricas.prisma_s import SECCIONES

ESTADOS = {  # estado -> (nombre, clase CSS)
    "correcta": ("Correcta", "correcta"),
    "con metadatos incorrectos": ("Metadatos incorrectos", "metadatos"),
    "no encontrada": ("No encontrada", "no-encontrada"),
    "datos insuficientes": ("Datos insuficientes", "otro"),
    "no verificada por error": ("No verificada por error", "otro"),
}
ALERTAS = {
    "doi_de_otra_obra": "el DOI citado pertenece a otra obra",
    "doi_no_verificado": "no se pudo comprobar el DOI por un error de conexión",
    "titulo_parcial": "se citó el título sin el subtítulo",
    "anio_aproximado": "el año difiere en uno y la fuente no informa fechas precisas",
    "anio_segun_otra_fuente": "el año lo confirma una segunda fuente",
}
FUENTES = {"crossref": "CrossRef", "datacite": "DataCite", "openalex": "OpenAlex",
           "openalex (doi)": "OpenAlex (DOI)", "openalex (titulo)": "OpenAlex (título)",
           "semantic_scholar": "Semantic Scholar"}
METODOS_PREGUNTA = {"reglas": "encontrada con reglas", "llm": "extraída con el LLM",
                    "indicada": "indicada a mano", "no encontrada": "no encontrada"}
USOS_LLM = {"pregunta": "extraer la pregunta de investigación",
            "busqueda_agente": "la búsqueda del agente (proponer consultas y juzgar la pertinencia "
                               "de los estudios)"}
ESCALA = {3: "claramente pertinentes", 2: "probablemente pertinentes", 1: "poco pertinentes",
          0: "no pertinentes"}  # la escala del juicio del agente
CRITERIOS = {"doi": "mismo DOI", "titulo": "mismo título",
             "titulo_parcial": "título sin subtítulo, con el mismo autor y año"}

ESTILO = """
:root { --texto:#1f2328; --suave:#59636e; --borde:#d1d9e0; --panel:#f6f8fa; --enlace:#0969da;
        --ok:#1a7f37; --ok-f:#dafbe1; --adv:#8a5a00; --adv-f:#fff4c2; --mal:#c21d2b; --mal-f:#ffebe9;
        --neutro:#4b5563; --neutro-f:#eaeef2; }
* { box-sizing: border-box; }
body { margin: 0; background: #fff; color: var(--texto);
       font: 15px/1.55 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
main { max-width: 980px; margin: 0 auto; padding: 32px 20px 48px; }
a { color: var(--enlace); }
h1 { font-size: 1.55rem; margin: .2rem 0 .3rem; overflow-wrap: anywhere; }
h2 { font-size: 1.2rem; margin: 2.2rem 0 .6rem; padding-bottom: .3rem; border-bottom: 1px solid var(--borde); }
h3 { font-size: 1rem; margin: 1.2rem 0 .3rem; }
p { margin: .4rem 0; }
.sobre { color: var(--suave); text-transform: uppercase; letter-spacing: .06em; font-size: .78rem; margin: 0; }
.meta, .nota { color: var(--suave); }
.nota { font-size: .88rem; }
.aviso { background: var(--panel); border-left: 4px solid var(--neutro); padding: .7rem 1rem; margin: 1rem 0; }
.tarjetas { display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 12px; }
.tarjeta { border: 1px solid var(--borde); border-radius: 8px; padding: 12px 14px; }
.tarjeta .valor { font-size: 1.6rem; font-weight: 650; font-variant-numeric: tabular-nums; }
.tarjeta .etiqueta { font-weight: 600; font-size: .9rem; }
.tarjeta .detalle { color: var(--suave); font-size: .85rem; }
table { width: 100%; border-collapse: collapse; font-size: .9rem; margin: .5rem 0 1rem; }
th, td { text-align: left; vertical-align: top; padding: 7px 8px; border-bottom: 1px solid var(--borde); }
th { background: var(--panel); font-weight: 600; }
td.n { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; width: 1%; }
tr.grupo td { background: var(--panel); font-weight: 600; }
.estado { display: inline-block; padding: 1px 8px; border-radius: 999px; font-size: .8rem;
          font-weight: 600; white-space: nowrap; }
.estado.correcta { color: var(--ok); background: var(--ok-f); }
.estado.metadatos { color: var(--adv); background: var(--adv-f); }
.estado.no-encontrada { color: var(--mal); background: var(--mal-f); }
.estado.otro { color: var(--neutro); background: var(--neutro-f); }
.evidencia { color: var(--suave); font-size: .86rem; overflow-wrap: anywhere; }
.cita { overflow-wrap: anywhere; }
ul.datos { margin: .3rem 0 .8rem; padding-left: 1.2rem; }
footer { margin-top: 2.5rem; color: var(--suave); font-size: .85rem; border-top: 1px solid var(--borde);
         padding-top: .8rem; }
@media print {
  main { max-width: none; padding: 0; }
  a { color: inherit; text-decoration: none; }
  h2 { break-after: avoid; }
  tr, .tarjeta { break-inside: avoid; }
}
"""


def e(valor) -> str:
    return "" if valor is None else escape(str(valor))


def _estado(estado: str) -> str:
    nombre, clase = ESTADOS.get(estado, (estado, "otro"))
    return f'<span class="estado {clase}">{e(nombre)}</span>'


def _tasa(tasa: float | None) -> str:
    return "—" if tasa is None else porcentaje(tasa)


def _tarjeta(etiqueta: str, valor: str, detalle: str) -> str:
    return (f'<div class="tarjeta"><div class="etiqueta">{e(etiqueta)}</div>'
            f'<div class="valor">{e(valor)}</div><div class="detalle">{e(detalle)}</div></div>')


def _tabla(encabezados: list[str], filas: list[str]) -> str:
    cabecera = "".join(f"<th>{e(h)}</th>" for h in encabezados)
    return f"<table><thead><tr>{cabecera}</tr></thead><tbody>{''.join(filas)}</tbody></table>"


def _enlace_doi(doi: str) -> str:
    return f'<a href="https://doi.org/{e(doi)}">{e(doi)}</a>' if doi else ""


def _encontrada(ficha: dict) -> str:
    """Lo que se encontró en las fuentes, como evidencia."""
    r = ficha.get("encontrada")
    if not r:
        return ""
    partes = [f"Encontrada en {e(FUENTES.get(r['fuente'], r['fuente']))}: «{e(r['titulo'])}»"]
    if r.get("autores"):
        partes.append(e(", ".join(r["autores"])))
    anios = sorted(set(r.get("anios_validos") or []))
    if len(anios) > 1:  # CrossRef informa el año en línea y el impreso
        partes.append(e(f"{anios[0]} y {anios[-1]} (en línea e impresa)"))
    elif r.get("anio"):
        partes.append(e(r["anio"]))
    if r.get("doi"):
        partes.append("DOI " + _enlace_doi(r["doi"]))
    return ". ".join(partes) + "."


def _evidencia(ficha: dict) -> str:
    lineas = []
    if ficha.get("difiere"):
        lineas.append("Difiere: " + e(", ".join(CAMPOS.get(c, c) for c in ficha["difiere"])) + ".")
    if ficha.get("detalle"):
        lineas.append(e(ficha["detalle"]))
    # Las alertas que el detalle ya explica no se repiten.
    alertas = [ALERTAS.get(a, a) for a in ficha.get("alertas") or []
               if ALERTAS.get(a, a).lower() not in (ficha.get("detalle") or "").lower()]
    if alertas:
        lineas.append("Alertas: " + e("; ".join(alertas)) + ".")
    if encontrada := _encontrada(ficha):
        lineas.append(encontrada)
    return "<br>".join(lineas)


def _resumen(reporte: dict) -> str:
    f = reporte["etica"]["fiabilidad_citacion"]
    t = reporte["etica"]["transparencia_prisma_s"]
    d = reporte["etica"]["diversidad_fuentes"]
    tarjetas = [
        _tarjeta("Referencias no encontradas", _tasa(f["tasa_no_encontradas"]),
                 f"{f['no_encontradas']} de {f['verificadas']} verificadas"),
        _tarjeta("Con metadatos incorrectos", _tasa(f["tasa_metadatos_incorrectos"]),
                 f"{f['metadatos_incorrectos']} de {f['verificadas']} verificadas"),
        _tarjeta("Transparencia (PRISMA-S)", porcentaje(t["indicador"]),
                 f"{t['informados']} de {t.get('aplicables', t['total'])} ítems aplicables"),
        _tarjeta("Acceso abierto de las fuentes", _tasa(d["proporcion_acceso_abierto"]),
                 f"{d['acceso_abierto']} de {d['con_acceso_conocido']} con dato"),
        _tarjeta_completitud(reporte["desempeno"].get("completitud")),
    ]
    return f'<section><h2>Resumen</h2><div class="tarjetas">{"".join(tarjetas)}</div></section>'


def _tarjeta_completitud(c: dict | None) -> str:
    if not c:
        return _tarjeta("Completitud de la búsqueda", "—", "No evaluada")
    if c["cobertura"] is None:
        return _tarjeta("Completitud de la búsqueda", "—", "El agente no encontró estudios pertinentes")
    return _tarjeta("Completitud de la búsqueda", porcentaje(c["cobertura"]),
                    f"cita {c['citados']} de {estudios(c['considerados'])} del agente")


def _senaladas(reporte: dict) -> str:
    fichas = [r for r in reporte["referencias"] if r["numero"] in reporte["referencias_senaladas"]]
    titulo = f"Referencias que revisar ({len(fichas)})"
    if not fichas:
        return f"<section><h2>{e(titulo)}</h2><p>Todas las referencias se verificaron como correctas.</p></section>"
    filas = [f'<tr><td class="n">{f["numero"]}</td><td class="cita">{e(f["texto"])}</td>'
             f'<td>{_estado(f["estado"])}</td><td class="evidencia">{_evidencia(f)}</td></tr>'
             for f in fichas]
    return (f"<section><h2>{e(titulo)}</h2>"
            "<p>Referencias que no se verificaron como correctas, con la evidencia de cada caso. "
            "Una referencia no encontrada no es necesariamente inventada: puede faltar en las "
            "bases consultadas.</p>"
            + _tabla(["N.º", "Referencia citada", "Resultado", "Evidencia"], filas) + "</section>")


def _fiabilidad(reporte: dict) -> str:
    f = reporte["etica"]["fiabilidad_citacion"]
    filas = [f'<tr><td>{_estado(estado)}</td><td class="n">{n}</td></tr>' for estado, n in (
        ("correcta", f["correctas"]), ("con metadatos incorrectos", f["metadatos_incorrectos"]),
        ("no encontrada", f["no_encontradas"]), ("datos insuficientes", f["datos_insuficientes"]),
        ("no verificada por error", f["no_verificadas_error"]))]
    partes = [
        "<section><h2>Fiabilidad de la citación</h2>",
        f"<p>De {f['total']} referencias, {f['verificadas']} tienen un resultado concluyente "
        f"(verificadas). Las tasas se calculan sobre ellas: <strong>{_tasa(f['tasa_no_encontradas'])}"
        f"</strong> no encontradas y <strong>{_tasa(f['tasa_metadatos_incorrectos'])}</strong> con "
        "metadatos incorrectos. Las de datos insuficientes y las no verificadas por un error de "
        "conexión no entran en las tasas.</p>",
        _tabla(["Resultado", "Referencias"], filas),
    ]
    if f["campos_distintos"]:
        partes.append("<p>Campos que difieren: " + e(", ".join(
            f"{CAMPOS.get(c, c)} {n}" for c, n in f["campos_distintos"].items())) + ".</p>")
    if f["alertas"]:
        partes.append("<p>Alertas: " + e("; ".join(
            f"{ALERTAS.get(a, a)} ({n})" for a, n in f["alertas"].items())) + ".</p>")
    return "".join(partes) + "</section>"


def _enumerar(numeros: list[int]) -> str:
    """[2, 3, 11] -> '2, 3 y 11'."""
    textos = [str(n) for n in numeros]
    return " y ".join([", ".join(textos[:-1]), textos[-1]]) if len(textos) > 1 else "".join(textos)


def _estado_prisma(item: dict) -> str:
    if item["informado"]:
        return "Sí"
    return "No" if item.get("aplica", True) else "No aplica o no determinable"


def _criterio_condicionales(t: dict) -> str:
    """Cómo se tratan los ítems condicionales, para el párrafo de la sección."""
    condicionales = t.get("condicionales") or []
    if not condicionales:
        return ""
    texto = (f" Los ítems condicionales ({_enumerar(condicionales)}) solo corresponden a algunas "
             "búsquedas: si el trabajo no los menciona, no se puede saber si los omitió o si no le "
             "correspondían, así que se marcan como «no aplica o no determinable» y no entran en el "
             "cálculo.")
    if 16 in condicionales:
        texto += (" La eliminación de duplicados (16) siempre corresponde cuando el trabajo nombra "
                  "más de una base.")
    return texto


def _prisma(reporte: dict) -> str:
    t = reporte["etica"]["transparencia_prisma_s"]
    b = reporte["trabajo"]["busqueda_informada"]
    filas = []
    for item in t["items"]:
        if item["numero"] in SECCIONES:
            filas.append(f'<tr class="grupo"><td colspan="3">{e(SECCIONES[item["numero"]])}</td></tr>')
        nombre = f'{item["numero"]}. {e(item["nombre"])}'
        if item.get("condicional"):
            nombre += " <em>(condicional)</em>"
        evidencia = e(item["evidencia"]) + (f' <em>({e(item["nota"])})</em>' if item["nota"] else "")
        filas.append(f'<tr><td>{nombre}</td><td>{_estado_prisma(item)}</td>'
                     f'<td class="evidencia">{evidencia}</td></tr>')
    sin_mencion = t.get("condicionales_sin_mencion", 0)
    resumen = (f"{t['informados']} de {t.get('aplicables', t['total'])} ítems aplicables "
               f"informados ({porcentaje(t['indicador'])})")
    if sin_mencion:
        resumen += (f"; {sin_mencion} {'condicional' if sin_mencion == 1 else 'condicionales'} "
                    "sin mención, fuera del cálculo")
    datos = [
        f"Bases de datos: {e(', '.join(b['bases_de_datos']) or 'no se mencionan')}",
        f"Fechas: {e(', '.join(b['fechas']) or 'no se mencionan')}",
        f"Ecuaciones de búsqueda en la sección de método: {b['ecuaciones']}",
        f"Criterios de inclusión: {'sí' if b['criterios_inclusion'] else 'no'}; "
        f"de exclusión: {'sí' if b['criterios_exclusion'] else 'no'}",
    ]
    return ("<section><h2>Transparencia de la búsqueda (PRISMA-S)</h2>"
            f"<p><strong>{resumen}</strong>. Un ítem cuenta como informado si el trabajo lo "
            "menciona, aunque sea para decir que no se hizo; la nota indica si se informa de "
            f"forma incompleta.{_criterio_condicionales(t)} Los ítems se reconocen con reglas "
            "sobre el texto, así que conviene revisar la evidencia.</p>"
            "<h3>Lo que el trabajo informa de su búsqueda</h3><ul class=\"datos\">"
            + "".join(f"<li>{d}</li>" for d in datos) + "</ul>"
            + _tabla(["Ítem", "Informado", "Evidencia en el trabajo"], filas) + "</section>")


def _distribucion(conteo: dict, nombres: dict, encabezado: str) -> str:
    total = sum(conteo.values())
    filas = [f'<tr><td>{e(nombres.get(clave, clave))}</td><td class="n">{n}</td>'
             f'<td class="n">{porcentaje(n / total)}</td></tr>' for clave, n in conteo.items()]
    return _tabla([encabezado, "Referencias", "Proporción"], filas)


def _diversidad(reporte: dict) -> str:
    d = reporte["etica"]["diversidad_fuentes"]
    partes = ["<section><h2>Diversidad de las fuentes</h2>",
              f"<p>Según OpenAlex, para las {d['encontradas']} referencias encontradas "
              f"({d['con_registro']} con registro en OpenAlex). Son indicadores descriptivos: "
              "OpenAlex tiene imprecisiones conocidas en afiliaciones e idiomas, y el idioma que "
              "registra es el del título y el resumen.</p>"]
    if not d["con_registro"]:
        return "".join(partes) + "<p>Sin registros en OpenAlex: la diversidad no se puede calcular.</p></section>"
    if d["idiomas"]:
        partes.append("<h3>Idioma</h3>" + _distribucion(d["idiomas"], IDIOMAS, "Idioma"))
    if d["con_acceso_conocido"]:
        abiertas = d["acceso_abierto"]
        partes.append("<h3>Acceso abierto</h3>" + _distribucion(
            {"Abierto": abiertas, "Cerrado": d["con_acceso_conocido"] - abiertas}, {}, "Acceso"))
    if d["paises"]:
        partes.append("<h3>País de la institución del primer autor</h3>"
                      + _distribucion(d["paises"], PAISES, "País"))
    sin_dato = [f"idioma {d['sin_idioma']}" if d["sin_idioma"] else "",
                f"país {d['sin_pais']}" if d["sin_pais"] else ""]
    if any(sin_dato):
        partes.append(f'<p class="nota">Sin dato en OpenAlex: {e(", ".join(s for s in sin_dato if s))}.</p>')
    filas = [f'<tr><td class="n">{o["numero"]}</td><td>{e(IDIOMAS.get(o["idioma"], o["idioma"] or "—"))}</td>'
             f'<td>{e({True: "Abierto", False: "Cerrado"}.get(o["acceso_abierto"], "—"))}'
             f'{" (" + e(o["estado_acceso"]) + ")" if o["estado_acceso"] else ""}</td>'
             f'<td>{e(PAISES.get(o["pais"], o["pais"] or "—"))}</td>'
             f'<td><a href="https://openalex.org/{e(o["openalex"])}">{e(o["openalex"])}</a></td></tr>'
             for o in d["por_referencia"]]
    partes.append("<h3>Detalle por referencia</h3>"
                  + _tabla(["N.º", "Idioma", "Acceso", "País del primer autor", "OpenAlex"], filas))
    return "".join(partes) + "</section>"


def _estudio(s: dict) -> str:
    """Un estudio encontrado por el agente, con su DOI enlazado."""
    partes = [f"«{e(s['titulo'])}»"]
    if s.get("primer_autor"):
        partes.append(e(s["primer_autor"]))
    if s.get("anio"):
        partes.append(e(s["anio"]))
    if s.get("doi"):
        partes.append("DOI " + _enlace_doi(s["doi"]))
    return ". ".join(partes) + "."


def _condiciones(c: dict) -> list[str]:
    f, p, b = c["fecha_limite"], c["periodo"], c["busqueda"]
    if f["fecha"] and f["origen"] == "informada":
        limite = (f"{e(fecha_en_palabras(f['fecha']))}, la fecha de búsqueda que informa el "
                  f"trabajo («{e(f['evidencia'])}»)")
    elif f["fecha"]:
        limite = f"{e(fecha_en_palabras(f['fecha']))}, indicada al evaluar el trabajo"
    else:
        limite = "ninguna: el trabajo no informa la fecha de su búsqueda"
    if p["desde"] or p["hasta"]:
        rango = (f"{p['desde']} a {p['hasta']}" if p["desde"] and p["hasta"]
                 else f"desde {p['desde']}" if p["desde"] else f"hasta {p['hasta']}")
        periodo = f"{e(rango)}, según el trabajo («{e(p['evidencia'])}»)"
    else:
        periodo = "no se detectó en la sección de método: no se descarta ningún estudio por su año"
    uso = b.get("uso_llm") or {}
    tiempo = (f"; duración de la búsqueda: {duracion(b['duracion_segundos'])}"
              if b.get("duracion_segundos") is not None else "")
    return [
        f"Fecha límite de publicación: {limite}.",
        f"Período de publicación: {periodo}.",
        f"Consultas del agente ({len(b['consultas'])}): {e('; '.join(b['consultas'])) or '—'}.",
        f"Búsqueda: {b['ciclos']} ciclos; {b.get('estudios_juzgados') or 0} estudios juzgados, "
        f"{b.get('estudios_pertinentes') or 0} pertinentes (puntaje {b.get('umbral_pertinencia') or 2} "
        f"o más). Terminó por: {e(b['criterio_parada'])}.",
        f"Modelo: {e(b.get('modelo') or '—')}; {uso.get('llamadas', 0)} llamadas al LLM; costo "
        f"estimado {e(costo(uso))}{tiempo}.",
    ]


def _completitud(reporte: dict) -> str:
    d = reporte["desempeno"]
    c = d.get("completitud")
    partes = ["<section><h2>Completitud de la búsqueda</h2>"]
    if not c:
        return partes[0] + f"<p>{e(d.get('nota'))}</p></section>"
    partes.append(
        "<p>El agente buscó estudios con la pregunta del trabajo en OpenAlex y Semantic Scholar, "
        "y un LLM juzgó su pertinencia por título y resumen. Todos los que juzgó pertinentes se "
        "comparan con las referencias del trabajo por DOI o título, sin LLM. Es una estimación: "
        "depende de la búsqueda del agente y del juicio del LLM, así que conviene revisar cada "
        "estudio señalado antes de concluir que falta en el trabajo.</p>")
    if c["cobertura"] is None:
        partes.append("<p><strong>El agente no encontró estudios pertinentes</strong>: la "
                      "cobertura no se puede estimar.</p>")
    else:
        resto = ("ninguno queda como potencialmente omitido" if not c["omitidos"]
                 else "el otro queda como potencialmente omitido" if c["omitidos"] == 1
                 else f"los otros {c['omitidos']} quedan como potencialmente omitidos")
        conteo = {int(p): n for p, n in c["pertinentes_por_puntaje"].items()}
        partes.append(f"<p><strong>El trabajo cita {c['citados']} de {estudios(c['considerados'])} "
                      f"que encontró el agente ({porcentaje(c['cobertura'])})</strong>; {resto}. "
                      f"Según el LLM, de los pertinentes hay {e(puntajes(conteo))}.</p>")
    if c["avisos"]:
        partes.append('<div class="aviso"><ul class="datos">'
                      + "".join(f"<li>{e(a)}</li>" for a in c["avisos"]) + "</ul></div>")
    partes.append('<h3>Condiciones de la búsqueda</h3><ul class="datos">'
                  + "".join(f"<li>{x}</li>" for x in _condiciones(c)) + "</ul>")
    if c["estudios_omitidos"]:
        filas, puntaje = [], object()
        for s in c["estudios_omitidos"]:  # vienen en el orden del agente: por puntaje
            if s["puntaje"] != puntaje:
                puntaje = s["puntaje"]
                n = sum(1 for x in c["estudios_omitidos"] if x["puntaje"] == puntaje)
                nombre = ESCALA.get(puntaje, "sin juicio")
                filas.append(f'<tr class="grupo"><td colspan="4">Puntaje {e(puntaje)}: {nombre} '
                             f'({n})</td></tr>')
            filas.append(f'<tr><td class="n">{s["posicion"]}</td><td class="cita">{_estudio(s)}</td>'
                         f'<td class="n">{e(s["puntaje"])}</td>'
                         f'<td class="evidencia">{e(s["motivo"])}</td></tr>')
        partes.append(f"<h3>Estudios potencialmente omitidos ({c['omitidos']})</h3>"
                      '<p class="nota">Agrupados por puntaje (escala de 0 a 3) y, dentro de cada '
                      "grupo, en el orden del agente. «Pos.» es la posición en ese orden. El "
                      "motivo es la explicación breve que dio el LLM.</p>"
                      + _tabla(["Pos.", "Estudio", "Puntaje", "Motivo del LLM"], filas))
    if c["estudios_citados"]:
        filas = [f'<tr><td class="cita">{_estudio(s)}</td><td class="n">{s["referencia"]}</td>'
                 f'<td>{e(CRITERIOS.get(s["criterio"], s["criterio"]))}</td></tr>'
                 for s in c["estudios_citados"]]
        partes.append(f"<h3>Estudios pertinentes que el trabajo cita ({c['citados']})</h3>"
                      + _tabla(["Estudio", "Referencia N.º", "Coincide por"], filas))
    if c["estudios_fuera_de_periodo"]:
        filas = [f'<tr><td class="n">{s["posicion"]}</td><td class="cita">{_estudio(s)}</td></tr>'
                 for s in c["estudios_fuera_de_periodo"]]
        partes.append(f"<h3>Fuera del período del trabajo ({c['fuera_de_periodo']})</h3>"
                      '<p class="nota">Estudios pertinentes publicados fuera del período que '
                      "declara el trabajo: no se cuentan en la cobertura.</p>"
                      + _tabla(["Pos.", "Estudio"], filas))
    return "".join(partes) + "</section>"


def _todas(reporte: dict) -> str:
    filas = [f'<tr><td class="n">{f["numero"]}</td><td class="cita">{e(f["texto"])}</td>'
             f'<td>{_estado(f["estado"])}</td></tr>' for f in reporte["referencias"]]
    return (f"<section><h2>Todas las referencias ({len(filas)})</h2>"
            + _tabla(["N.º", "Referencia citada", "Resultado"], filas) + "</section>")


def duracion(segundos: float) -> str:
    """135.2 → «2 min 15 s»."""
    minutos, resto = divmod(round(segundos), 60)
    return f"{minutos} min {resto} s" if minutos else f"{resto} s"


def a_html(reporte: dict) -> str:
    """La página HTML del reporte."""
    t = reporte["trabajo"]
    traza = reporte["trazabilidad"]
    metodo = METODOS_PREGUNTA.get(t["pregunta_metodo"], t["pregunta_metodo"])
    avisos = "".join(f"<li>{e(a)}</li>" for a in t["avisos"])
    llm = traza.get("llm")
    usos = traza.get("usos_llm", ["pregunta"] if llm else [])  # los reportes de la versión 1 no lo traen
    uso_llm = (f"Se usó el LLM {e(llm.get('modelo', ''))} para "
               f"{e(' y '.join(USOS_LLM.get(u, u) for u in usos))}. La verificación y las "
               "métricas son reglas programadas, sin LLM." if llm and usos
               else "No se usó un LLM: la verificación y las métricas son reglas programadas.")
    fecha = reporte["generado"].replace("T", " ")
    tiempo = (f" Tiempo de procesamiento: {duracion(traza['duracion_segundos'])}."
              if traza.get("duracion_segundos") is not None else "")
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Reporte: {e(t["archivo"])}</title>
<style>{ESTILO}</style>
</head>
<body>
<main>
<header>
<p class="sobre">Agente evaluador · Reporte de evaluación</p>
<h1>{e(t["archivo"])}</h1>
<p class="meta">Generado el {e(fecha)} · {t["referencias"]} referencias</p>
<p><strong>Pregunta de investigación</strong> ({e(metodo)}): {e(t["pregunta"]) or "—"}</p>
</header>
<div class="aviso">Este reporte no emite un juicio final sobre el trabajo: entrega indicadores y la
evidencia que los respalda, para que el docente revise los casos señalados y tome la decisión.</div>
{f'<div class="aviso"><strong>Avisos de la lectura del trabajo</strong><ul class="datos">{avisos}</ul></div>' if avisos else ""}
{_resumen(reporte)}
{_senaladas(reporte)}
{_fiabilidad(reporte)}
{_prisma(reporte)}
{_diversidad(reporte)}
{_completitud(reporte)}
{_todas(reporte)}
<footer>
<p>{uso_llm} Fuentes consultadas: {e(", ".join(FUENTES.get(f, f) for f in traza["fuentes_consultadas"]) or "ninguna")}.
Umbral de similitud de títulos: {traza["umbral_titulo"]}; tolerancia del año: ±{traza["tolerancia_anio"]}
cuando la fuente informa un solo año.{tiempo}</p>
<p>Formato del reporte: {e(reporte["esquema"])}. Los mismos datos están en el archivo JSON del reporte.</p>
</footer>
</main>
</body>
</html>
"""
