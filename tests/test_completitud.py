"""Completitud de la búsqueda (RF-11): fecha límite, período y comparación con el trabajo."""

from datetime import date

import pytest

from evaluador.metricas import completitud
from evaluador.metricas.completitud import (EstimacionCompletitud, FechaLimite, Periodo,
                                            estimar_completitud, fecha_limite,
                                            interpretar_fecha, periodo_declarado)
from evaluador.modelos import (Estado, InformacionBusqueda, Referencia, RegistroBibliografico,
                               ResultadoBusqueda, ResultadoVerificacion)


def busqueda_informada(texto: str) -> InformacionBusqueda:
    return InformacionBusqueda(texto=texto, texto_proceso=texto)


# ---------------------------------------------------------------------- fecha límite
@pytest.mark.parametrize("texto, fecha", [
    ("12 de agosto de 2024", date(2024, 8, 12)),
    ("12 de agosto del 2024", date(2024, 8, 12)),
    ("agosto de 2024", date(2024, 8, 31)),       # sin día: el último del mes
    ("febrero 2024", date(2024, 2, 29)),
    ("August 12, 2024", date(2024, 8, 12)),
    ("12 August 2024", date(2024, 8, 12)),
    ("May 2023", date(2023, 5, 31)),
    ("12/08/2024", date(2024, 8, 12)),           # día/mes/año
    ("08/25/2024", date(2024, 8, 25)),           # mes/día/año, cuando no puede ser lo otro
    ("2024-08-12", date(2024, 8, 12)),
    ("31/02/2024", None),
])
def test_interpreta_las_fechas_que_reconoce_prisma_s(texto, fecha):
    assert interpretar_fecha(texto) == fecha


def test_la_fecha_limite_es_la_ultima_fecha_de_la_busqueda():
    texto = ("La búsqueda se realizó el 12 de agosto de 2024 en Scopus y ERIC. La búsqueda se "
             "actualizó el 3 de octubre de 2024. Se usó la guía publicada en enero de 2021.")
    limite = fecha_limite(busqueda_informada(texto))
    assert limite == FechaLimite("2024-10-03", "informada",
                                 "La búsqueda se actualizó el 3 de octubre de 2024.")


def test_una_fecha_que_no_es_de_la_busqueda_no_cuenta():
    texto = "Se incluyeron estudios publicados hasta diciembre de 2023."
    assert fecha_limite(busqueda_informada(texto)) == FechaLimite()


def test_la_fecha_indicada_al_evaluar_tiene_prioridad():
    texto = "La búsqueda se realizó el 12 de agosto de 2024."
    assert fecha_limite(busqueda_informada(texto), "2024-09-01") == FechaLimite("2024-09-01", "indicada")


# ---------------------------------------------------------------------- período
@pytest.mark.parametrize("texto, desde, hasta", [
    ("Se consideraron estudios publicados entre 2013 y 2024, en inglés o español.", 2013, 2024),
    ("Inclusion criteria: studies published between January 2010 and December 2020.", 2010, 2020),
    ("Se incluyeron estudios de 2016 a 2022 en idioma inglés.", 2016, 2022),
    ("Período de publicación: 2013–2024.", 2013, 2024),
    ("Se incluyeron artículos publicados desde el año 2015.", 2015, None),
    ("Criterios de inclusión: estudios publicados a partir del año 2010.", 2010, None),
    ("Se incluyeron estudios publicados hasta diciembre de 2023.", None, 2023),
    ("Se incluyeron estudios publicados hasta el 2020.", None, 2020),
    ("Se incluyeron estudios publicados en los últimos cinco años.", 2020, None),  # búsqueda: 2024
    ("We included studies published in the last 10 years.", 2015, None),
    # Frases con años que no declaran un período de publicación:
    ("La revisión siguió la declaración PRISMA 2020 (Page et al., 2021).", None, None),
    ("Los registros se exportaron entre 2019 y 2020.", None, None),
    ("Se incluyeron estudios publicados entre 2024 y 2013.", None, None),
])
def test_reconoce_el_periodo_de_publicacion_que_declara_el_trabajo(texto, desde, hasta):
    periodo = periodo_declarado(busqueda_informada(texto), anio_busqueda=2024)
    assert (periodo.desde, periodo.hasta) == (desde, hasta)
    assert periodo.evidencia == (texto if desde or hasta else "")


def test_los_ultimos_anios_requieren_la_fecha_de_la_busqueda():
    texto = "Se incluyeron estudios publicados en los últimos cinco años."
    assert periodo_declarado(busqueda_informada(texto), anio_busqueda=None) == Periodo()


def test_un_estudio_sin_anio_se_considera_dentro_del_periodo():
    periodo = Periodo(2013, 2024)
    assert periodo.incluye(None) and periodo.incluye(2013) and periodo.incluye(2024)
    assert not periodo.incluye(2012) and not periodo.incluye(2025)


# ---------------------------------------------------------------------- estimación
def reg(titulo, doi="", anio=2019, autor="Autor"):
    return RegistroBibliografico("openalex", titulo, [autor], anio, doi=doi)


def verificada(titulo, doi, anio, estado=Estado.CORRECTA, encontrada=None, difiere=()):
    referencia = Referencia(texto_original=titulo, titulo=titulo, autores=["Pérez, J."],
                            anio=anio, doi=doi)
    return ResultadoVerificacion(referencia, estado, registro=encontrada,
                                 campos_distintos=list(difiere))


A = reg("Gamified quizzes and exam performance in a statistics course", "10.1/a", 2019)
B = reg("Badges and leaderboards in a programming course", "10.1/b", 2020)
OTRA = reg("Points, levels and motivation in online learning", "10.1/otra", 2018)
C = reg("Kahoot and intrinsic motivation in teacher education", "", 2018)
ANTIGUA = reg("Early experiences with gamification in higher education", "10.1/antigua", 2010)
SIN_ANIO = reg("Gamification and engagement in nursing education", "10.1/e", None)
NO_PERTINENTE = reg("Physical exercise and stress among older adults", "10.1/f", 2018)
DESPUES_DE_K = reg("Serious games for medical students", "10.1/g", 2019)

REFERENCIAS = [
    verificada(A.titulo, "10.1/a", 2019, encontrada=A),                    # 1: por DOI
    # 2: cita el DOI de otra obra; la verificación encontró la obra por su título.
    verificada(B.titulo, "10.1/otra", 2020, Estado.METADATOS_INCORRECTOS, encontrada=B,
               difiere=["doi"]),
    verificada(C.titulo, "", 2018, Estado.NO_ENCONTRADA),                  # 3: por título
    ResultadoVerificacion(Referencia(texto_original="Werbach (2012)."), Estado.DATOS_INSUFICIENTES),
]


def busqueda_agente(registros, puntajes, k=None, errores=(), parada="máximo de ciclos"):
    """Resultado del agente con su detalle, como lo entrega busqueda/agente.py: todos los
    estudios juzgados, en su orden (primero los de mayor puntaje), y los k primeros completos."""
    k = k or len(registros)
    candidatos = [{"posicion": i, "titulo": r.titulo, "doi": r.doi, "anio": r.anio,
                   "primer_autor": r.autores[0], "fuente": r.fuente, "puntaje": p,
                   "pertinente": p >= 2, "motivo": f"motivo {i}"}
                  for i, (r, p) in enumerate(zip(registros, puntajes), start=1)]
    detalle = {"candidatos": candidatos, "ciclos": [{}, {}], "criterio_parada": parada,
               "total_candidatos": len(registros), "total_juzgados": len(registros),
               "total_pertinentes": sum(p >= 2 for p in puntajes),
               "parametros": {"umbral_pertinencia": 2, "max_candidatos": 1000},
               "llm": {"modelo": "simulado"}, "semilla": 1,
               "uso_llm": {"llamadas": 4, "costo_usd": 0.0123}, "duracion_seg": 300.0}
    return ResultadoBusqueda(metodo="agente", pregunta="¿Pregunta?", consultas=["gamification"],
                             registros=registros[:k], k=k, errores=list(errores), detalle=detalle)


def estimar(busqueda, limite=FechaLimite("2024-08-12", "informada"), periodo=Periodo(2013, 2024)):
    return estimar_completitud(busqueda, REFERENCIAS, limite, periodo)


def test_compara_los_estudios_pertinentes_con_las_referencias_del_trabajo():
    registros = [A, OTRA, B, C, ANTIGUA, SIN_ANIO, DESPUES_DE_K, NO_PERTINENTE]
    c = estimar(busqueda_agente(registros, [3, 3, 3, 3, 3, 2, 2, 0], k=5))

    assert [(s.titulo, s.referencia, s.criterio) for s in c.citados] == [
        (A.titulo, 1, "doi"), (B.titulo, 2, "doi"), (C.titulo, 3, "titulo")]
    # La obra cuyo DOI se citó por error no cuenta como citada. Los pertinentes que quedaron
    # después del puesto k también se comparan, y los de puntaje 2 cuentan igual que los de 3.
    assert [(s.titulo, s.puntaje) for s in c.omitidos] == [
        (OTRA.titulo, 3), (SIN_ANIO.titulo, 2), (DESPUES_DE_K.titulo, 2)]
    assert [s.titulo for s in c.fuera_de_periodo] == [ANTIGUA.titulo]  # 2010, fuera de 2013-2024
    assert c.considerados == 6 and c.cobertura == pytest.approx(3 / 6)
    assert c.pertinentes == 7 and c.por_puntaje() == {3: 5, 2: 2}
    omitido = c.omitidos[0]
    assert (omitido.posicion, omitido.primer_autor, omitido.motivo) == (2, "Autor", "motivo 2")
    assert c.avisos == []
    datos = c.a_dict()
    assert (datos["citados"], datos["omitidos"], datos["fuera_de_periodo"]) == (3, 3, 1)
    assert datos["pertinentes_por_puntaje"] == {"3": 5, "2": 2}
    assert datos["omitidos_por_puntaje"] == {"3": 1, "2": 2}
    assert datos["busqueda"]["consultas"] == ["gamification"]
    assert datos["busqueda"]["uso_llm"]["costo_usd"] == 0.0123


def test_un_estudio_citado_cuenta_aunque_sea_de_fuera_del_periodo():
    antes = verificada(ANTIGUA.titulo, "10.1/antigua", 2010, encontrada=ANTIGUA)
    c = estimar_completitud(busqueda_agente([ANTIGUA], [3]), [antes],
                            FechaLimite("2024-08-12", "informada"), Periodo(2013, 2024))
    assert len(c.citados) == 1 and c.fuera_de_periodo == [] and c.cobertura == 1


def test_sin_estudios_pertinentes_la_cobertura_no_se_define():
    c = estimar(busqueda_agente([NO_PERTINENTE], [1]))
    assert c.considerados == 0 and c.cobertura is None
    assert completitud.describir(c)[0].endswith("no se puede estimar.")


def test_avisa_si_falta_la_fecha_o_si_la_busqueda_quedo_incompleta():
    c = estimar(busqueda_agente([A], [3], errores=["semantic_scholar: HTTP 503"]),
                limite=FechaLimite())
    assert len(c.avisos) == 2
    assert "no informa la fecha de su búsqueda" in c.avisos[0]
    assert "incompleta (semantic_scholar: HTTP 503)" in c.avisos[1]
    assert not c.busqueda_completa


def test_avisa_si_el_agente_llego_a_su_tope_de_estudios():
    c = estimar(busqueda_agente([A, OTRA], [3, 3], parada="tope de candidatos"))
    assert c.avisos == ["El agente se detuvo al llegar a su tope de 1000 estudios revisados: puede "
                        "haber estudios pertinentes que no alcanzó a juzgar, así que la cobertura "
                        "real podría ser menor."]


def test_requiere_la_busqueda_del_agente():
    busqueda = ResultadoBusqueda(metodo="palabras_clave", pregunta="¿?", consultas=[],
                                 registros=[A], k=100)
    with pytest.raises(ValueError, match="búsqueda del agente"):
        estimar(busqueda)


def test_resumen_para_la_consola():
    registros = [A, OTRA, B, C, ANTIGUA, SIN_ANIO]
    lineas = completitud.describir(estimar(busqueda_agente(registros, [3, 3, 3, 3, 3, 2])))
    assert lineas == [
        "Completitud de la búsqueda: el trabajo cita 3 de 5 estudios pertinentes que encontró "
        "el agente (60,0 %).",
        "  Pertinentes según el LLM: 5 con puntaje 3 y 1 con puntaje 2.",
        "  Potencialmente omitidos: 2. Los de mayor puntaje:",
        f"    [2] {OTRA.titulo} (2018)",
        f"    [6] {SIN_ANIO.titulo}",
        "  Fecha límite: 12 de agosto de 2024 (informada); período del trabajo: 2013 a 2024 "
        "(1 estudio pertinente fuera de él, sin contar).",
        "  Búsqueda del agente: 1 consulta en 2 ciclos, 6 estudios juzgados; costo estimado "
        "US$ 0,0123.",
    ]
    assert completitud.describir(None) == [
        "Completitud de la búsqueda: no evaluada (se estima con --completitud)."]


def test_el_resultado_se_puede_guardar_en_json():
    import json
    c = estimar(busqueda_agente([A, OTRA], [3, 2]))
    assert isinstance(c, EstimacionCompletitud)
    json.dumps(c.a_dict())
