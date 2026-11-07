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