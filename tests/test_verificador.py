from evaluador.modelos import Estado, Referencia
from evaluador.verificacion.verificador import Verificador

CROSSREF_PRISMA = {"message": {
    "DOI": "10.1136/bmj.n71",
    "title": ["The PRISMA 2020 statement: an updated guideline for reporting systematic reviews"],
    "author": [{"family": "Page", "given": "Matthew J"}],
    "issued": {"date-parts": [[2021, 3, 29]]},
}}

OPENALEX_RAG = {"results": [{
    "id": "https://openalex.org/W3027879771",
    "display_name": "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks",
    "publication_year": 2020,
    "doi": None,
    "authorships": [{"author": {"display_name": "Patrick Lewis"}}],
}]}

RAG_TITULO = "Retrieval-augmented generation for knowledge-intensive NLP tasks"

PRISMA = Referencia("...", titulo="The PRISMA 2020 statement: an updated guideline for "
                    "reporting systematic reviews", autores=["PAGE, M. J."], anio=2021,
                    doi="10.1136/bmj.n71")


def test_referencia_correcta_por_doi(crear_cliente):
    cliente, _ = crear_cliente([("api.crossref.org/works/10.1136/bmj.n71", 200, CROSSREF_PRISMA)])
    r = Verificador(cliente).verificar(PRISMA)
    assert r.estado == Estado.CORRECTA
    assert r.registro.fuente == "crossref"


def test_anio_incorrecto(crear_cliente):
    cliente, _ = crear_cliente([("api.crossref.org", 200, CROSSREF_PRISMA)])
    ref = Referencia(**{**PRISMA.__dict__, "anio": 2018})
    r = Verificador(cliente).verificar(ref)
    assert r.estado == Estado.METADATOS_INCORRECTOS
    assert r.campos_distintos == ["anio"]


def test_correcta_por_titulo_sin_doi(crear_cliente):
    cliente, _ = crear_cliente([("api.openalex.org/works ", 200, OPENALEX_RAG)])
    ref = Referencia("...", titulo="Retrieval-augmented generation for knowledge-intensive NLP tasks",
                     autores=["LEWIS, P."], anio=2020)
    r = Verificador(cliente).verificar(ref)
    assert r.estado == Estado.CORRECTA
    assert r.registro.fuente == "openalex"


def test_referencia_inventada_no_encontrada(crear_cliente):
    cliente, _ = crear_cliente([("api.openalex.org", 200, {"results": []}),
                                ("semanticscholar", 404, None)])
    ref = Referencia("...", titulo="Agentes autonomos para la evaluacion de tesis en Chile",
                     autores=["MARTINEZ, L."], anio=2024)
    r = Verificador(cliente).verificar(ref)
    assert r.estado == Estado.NO_ENCONTRADA


def test_doi_inexistente_pero_titulo_real(crear_cliente):
    cliente, _ = crear_cliente([("api.crossref.org", 404, None),
                                ("api.openalex.org/works/https://doi.org", 404, None),
                                ("api.openalex.org/works ", 200, OPENALEX_RAG)])
    ref = Referencia("...", titulo="Retrieval-augmented generation for knowledge-intensive NLP tasks",
                     autores=["LEWIS, P."], anio=2020, doi="10.9999/inventado.123")
    r = Verificador(cliente).verificar(ref)
    assert r.estado == Estado.METADATOS_INCORRECTOS
    assert "doi" in r.campos_distintos


def test_error_persistente_no_detiene_y_se_marca(crear_cliente):
    cliente, sesion = crear_cliente([("api.", 503, None)])
    r = Verificador(cliente).verificar(PRISMA)
    assert r.estado == Estado.NO_VERIFICADA_ERROR
    assert len(sesion.llamadas) > 1  # hubo reintentos


def test_cache_evita_consultas_repetidas(crear_cliente):
    cliente, sesion = crear_cliente([("api.crossref.org", 200, CROSSREF_PRISMA)])
    v = Verificador(cliente)
    v.verificar(PRISMA)
    v.verificar(PRISMA)
    assert len(sesion.llamadas) == 1


def test_respeta_limite_de_tasa_de_semantic_scholar(crear_cliente, monkeypatch):
    import time
    esperas = []
    monkeypatch.setattr(time, "sleep", lambda s: esperas.append(s))
    cliente, _ = crear_cliente([("semanticscholar", 200, {"data": []})])
    cliente.get_json("semantic_scholar", "https://api.semanticscholar.org/a", {"query": "uno"})
    cliente.get_json("semantic_scholar", "https://api.semanticscholar.org/a", {"query": "dos"})
    assert esperas and esperas[0] > 0.9  # la segunda consulta esperó ~1 segundo


def test_error_de_conexion_en_doi_no_se_informa_como_doi_falso(crear_cliente):
    cliente, _ = crear_cliente([("api.crossref.org", 503, None),
                                ("api.openalex.org/works/https://doi.org", 503, None),
                                ("api.openalex.org/works ", 200, OPENALEX_RAG)])
    ref = Referencia("...", titulo=RAG_TITULO, autores=["LEWIS, P."], anio=2020,
                     doi="10.9999/no-se-pudo-comprobar")
    r = Verificador(cliente).verificar(ref)
    assert r.estado == Estado.CORRECTA
    assert "doi" not in r.campos_distintos
    assert "doi_no_verificado" in r.alertas


def test_doi_de_otra_obra_con_titulo_inventado(crear_cliente):
    cliente, _ = crear_cliente([("api.crossref.org", 200, CROSSREF_PRISMA),
                                ("api.openalex.org/works ", 200, {"results": []}),
                                ("semanticscholar", 404, None)])
    ref = Referencia("...", titulo="Agentes autonomos para evaluar revisiones sistematicas",
                     autores=["MARTINEZ, L."], anio=2021, doi="10.1136/bmj.n71")
    r = Verificador(cliente).verificar(ref)
    assert r.estado == Estado.NO_ENCONTRADA
    assert "doi_de_otra_obra" in r.alertas
    assert r.registro.fuente == "crossref"  # evidencia: la obra a la que apunta el DOI


def test_doi_de_otra_obra_pero_titulo_real(crear_cliente):
    cliente, _ = crear_cliente([("api.crossref.org", 200, CROSSREF_PRISMA),
                                ("api.openalex.org/works ", 200, OPENALEX_RAG)])
    ref = Referencia("...", titulo=RAG_TITULO, autores=["LEWIS, P."], anio=2020,
                     doi="10.1136/bmj.n71")
    r = Verificador(cliente).verificar(ref)
    assert r.estado == Estado.METADATOS_INCORRECTOS
    assert r.campos_distintos == ["doi"]
    assert r.registro.fuente == "openalex"


def test_doi_fuera_de_crossref_confirmado_por_el_registro(crear_cliente):
    rag_con_doi = {"results": [{**OPENALEX_RAG["results"][0],
                                "doi": "https://doi.org/10.48550/arxiv.2005.11401"}]}
    cliente, _ = crear_cliente([("api.crossref.org", 404, None),
                                ("api.openalex.org/works/https://doi.org", 404, None),
                                ("api.openalex.org/works ", 200, rag_con_doi)])
    ref = Referencia("...", titulo=RAG_TITULO, autores=["LEWIS, P."], anio=2020,
                     doi="10.48550/arXiv.2005.11401")
    r = Verificador(cliente).verificar(ref)
    assert r.estado == Estado.CORRECTA


def test_sin_titulo_ni_doi_son_datos_insuficientes(crear_cliente):
    cliente, sesion = crear_cliente([])
    r = Verificador(cliente).verificar(Referencia("Martinez (2024) senala que..."))
    assert r.estado == Estado.DATOS_INSUFICIENTES
    assert sesion.llamadas == []  # no se consulta ninguna API


DATACITE_RAG = {"data": {"id": "10.48550/arxiv.2005.11401", "type": "dois", "attributes": {
    "doi": "10.48550/arxiv.2005.11401",
    "titles": [{"title": "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks"}],
    "creators": [{"name": "Lewis, Patrick", "givenName": "Patrick", "familyName": "Lewis"}],
    "publicationYear": 2020,
}}}

OPENALEX_PRISMA = {"results": [{
    "id": "https://openalex.org/W3118615836",
    "display_name": "The PRISMA 2020 statement: an updated guideline for reporting "
                    "systematic reviews",
    "publication_year": 2021,
    "doi": "https://doi.org/10.1136/bmj.n71",
    "authorships": [{"author": {"display_name": "Matthew J. Page"}}],
}]}


def test_doi_de_repositorio_se_verifica_en_datacite(crear_cliente):
    cliente, _ = crear_cliente([("api.crossref.org", 404, None),
                                ("api.datacite.org", 200, DATACITE_RAG)])
    ref = Referencia("...", titulo=RAG_TITULO, autores=["LEWIS, P."], anio=2020,
                     doi="10.48550/arXiv.2005.11401")
    r = Verificador(cliente).verificar(ref)
    assert r.estado == Estado.CORRECTA
    assert r.registro.fuente == "datacite"


def test_titulo_sin_subtitulo_se_acepta_si_autor_y_anio_coinciden(crear_cliente):
    cliente, _ = crear_cliente([("api.openalex.org/works ", 200, OPENALEX_PRISMA)])
    ref = Referencia("...", titulo="The PRISMA 2020 statement", autores=["PAGE, M. J."],
                     anio=2021)
    r = Verificador(cliente).verificar(ref)
    assert r.estado == Estado.CORRECTA
    assert "titulo_parcial" in r.alertas


def test_titulo_sin_subtitulo_no_se_acepta_sin_autor_y_anio(crear_cliente):
    cliente, _ = crear_cliente([("api.openalex.org/works ", 200, OPENALEX_PRISMA),
                                ("semanticscholar", 404, None)])
    ref = Referencia("...", titulo="The PRISMA 2020 statement", autores=["MOHER, D."],
                     anio=2009)
    r = Verificador(cliente).verificar(ref)
    assert r.estado == Estado.NO_ENCONTRADA


def test_crossref_une_titulo_y_subtitulo():
    from evaluador.servicios.crossref import _a_registro
    registro = _a_registro({
        "DOI": "10.1136/bmj.j4008", "title": ["AMSTAR 2"],
        "subtitle": ["a critical appraisal tool for systematic reviews"],
        "author": [{"family": "Shea"}], "issued": {"date-parts": [[2017]]},
    })
    assert registro.titulo == "AMSTAR 2: a critical appraisal tool for systematic reviews"


def test_crossref_informa_anios_en_linea_e_impreso():
    from evaluador.servicios.crossref import _a_registro
    registro = _a_registro({
        "DOI": "10.1/x", "title": ["T"], "author": [{"family": "A"}],
        "issued": {"date-parts": [[2020, 12]]},
        "published-online": {"date-parts": [[2020, 12, 1]]},
        "published-print": {"date-parts": [[2021, 3]]},
    })
    assert registro.anios_validos == [2020, 2021]


def test_busqueda_por_titulo_pide_10_candidatos(crear_cliente):
    cliente, sesion = crear_cliente([("api.openalex.org/works ", 200, {"results": []}),
                                     ("semanticscholar", 404, None)])
    Verificador(cliente).verificar(Referencia("...", titulo="Un titulo cualquiera"))
    assert any('"per_page": 10' in llamada for llamada in sesion.llamadas)


# Caso real: OpenAlex registra el informe de la OMS de 2022 con el año 2026.
INFORME = Referencia("...", titulo="World mental health report: Transforming mental health for all",
                     autores=["World Health Organization"], anio=2022)


def informe_openalex(*anios):
    return {"results": [{"id": f"https://openalex.org/W{i}", "publication_year": anio,
                         "display_name": "World mental health report. Transforming mental "
                                         "health for all.", "doi": None, "authorships": []}
                        for i, anio in enumerate(anios)]}


def test_entre_registros_duplicados_se_elige_el_que_coincide(crear_cliente):
    cliente, _ = crear_cliente([("api.openalex.org/works ", 200, informe_openalex(2026, 2022))])
    r = Verificador(cliente).verificar(INFORME)
    assert r.estado == Estado.CORRECTA and r.registro.anio == 2022


def test_un_anio_distinto_se_confirma_con_otra_fuente(crear_cliente):
    s2 = {"data": [{"paperId": "abc", "title": "World mental health report: transforming mental "
                                               "health for all", "year": 2022, "authors": []}]}
    cliente, _ = crear_cliente([("api.openalex.org/works ", 200, informe_openalex(2026)),
                                ("semanticscholar", 200, s2)])
    r = Verificador(cliente).verificar(INFORME)
    assert r.estado == Estado.CORRECTA and r.registro.fuente == "semantic_scholar"
    assert "anio_segun_otra_fuente" in r.alertas
    assert r.detalle == "openalex informa el año 2026; semantic_scholar confirma el año citado (2022)."


def test_si_ninguna_otra_fuente_confirma_el_anio_se_mantiene_el_error(crear_cliente):
    cliente, _ = crear_cliente([("api.openalex.org/works ", 200, informe_openalex(2026)),
                                ("semanticscholar", 404, None)])
    r = Verificador(cliente).verificar(INFORME)
    assert r.estado == Estado.METADATOS_INCORRECTOS and r.campos_distintos == ["anio"]
    # La evidencia dice qué informó cada fuente, para la revisión humana (RNF-08).
    assert "semantic_scholar" in r.fuentes_consultadas
    assert r.detalle.startswith("openalex informa el año 2026 y Semantic Scholar no tiene la obra.")


def test_si_la_segunda_fuente_falla_el_detalle_lo_dice(crear_cliente):
    cliente, _ = crear_cliente([("api.openalex.org/works ", 200, informe_openalex(2026)),
                                ("semanticscholar", 503, None)])
    r = Verificador(cliente).verificar(INFORME)
    assert r.estado == Estado.METADATOS_INCORRECTOS and r.campos_distintos == ["anio"]
    assert "no se pudo consultar Semantic Scholar" in r.detalle
