import json

import pytest

from evaluador.busqueda.condiciones import (CondicionesBusqueda, aplicar_filtros,
                                            fusionar_por_turnos)
from evaluador.busqueda.palabras_clave import extraer_palabras_clave
from evaluador.busqueda.por_palabras_clave import buscar_por_palabras_clave
from evaluador.modelos import RegistroBibliografico

PREGUNTA = ("What is the effectiveness of mindfulness-based interventions on anxiety "
            "in university students?")


def reg(titulo, doi="", anio=2020, fecha="", fuente="openalex"):
    return RegistroBibliografico(fuente, titulo, ["Autor"], anio, doi=doi, fecha_publicacion=fecha)


# ------------------------------------------------------------- palabras clave
def test_extrae_palabras_clave_en_ingles():
    assert extraer_palabras_clave(PREGUNTA) == [
        "mindfulness", "based", "interventions", "anxiety", "university", "students"]


def test_extrae_palabras_clave_en_espanol_conservando_tildes():
    pregunta = "¿Cuál es el efecto de la gamificación en la motivación de estudiantes universitarios?"
    assert extraer_palabras_clave(pregunta) == [
        "gamificación", "motivación", "estudiantes", "universitarios"]


def test_no_repite_palabras_clave():
    assert extraer_palabras_clave("Anxiety and anxiety in students") == ["anxiety", "students"]


# ------------------------------------------------------------- condiciones comunes
def test_condiciones_rechazan_fecha_mal_escrita():
    with pytest.raises(ValueError):
        CondicionesBusqueda(fecha_limite="31-12-2020")


def test_filtra_por_fecha_limite_y_excluye_dois():
    condiciones = CondicionesBusqueda(fecha_limite="2020-06-30",
                                      excluir_dois=frozenset({"10.1/propia-revision"}))
    registros = [
        reg("A", doi="10.1/a", fecha="2020-05-01"),            # antes de la fecha: queda
        reg("B", doi="10.1/b", fecha="2020-08-01"),            # después: se quita
        reg("C", doi="10.1/c", anio=2021),                     # año posterior sin fecha: se quita
        reg("D", doi="10.1/d", anio=2020),                     # mismo año sin fecha: queda
        reg("E", doi="https://doi.org/10.1/PROPIA-REVISION"),  # la propia revisión: se quita
        reg("", doi="10.1/f"),                                 # sin título: se quita
    ]
    assert [r.titulo for r in aplicar_filtros(registros, condiciones)] == ["A", "D"]


def test_fusion_por_turnos_alterna_fuentes_y_quita_duplicados():
    openalex = [reg("Uno", doi="10.1/1"), reg("Dos", doi="10.1/2"), reg("Tres")]
    s2 = [reg("Dos", doi="10.1/2", fuente="s2"), reg("Cuatro", doi="10.1/4", fuente="s2"),
          reg("Tres", fuente="s2")]
    fusion = fusionar_por_turnos([openalex, s2], k=100)
    assert [r.titulo for r in fusion] == ["Uno", "Dos", "Cuatro", "Tres"]


def test_fusion_prefiere_la_version_con_doi():
    fusion = fusionar_por_turnos([[reg("Igual")], [reg("Igual", doi="10.1/x", fuente="s2")]], k=100)
    assert len(fusion) == 1 and fusion[0].doi == "10.1/x"


def test_fusion_corta_en_k():
    lista = [reg(f"Estudio {i}", doi=f"10.1/{i}") for i in range(50)]
    assert len(fusionar_por_turnos([lista], k=10)) == 10


# ------------------------------------------------------------- búsqueda C completa
OPENALEX_RESULTADOS = {"results": [
    {"id": "W1", "display_name": "Mindfulness for anxiety in students", "publication_year": 2019,
     "publication_date": "2019-04-01", "doi": "https://doi.org/10.1/m1",
     "authorships": [{"author": {"display_name": "Ana Soto"}}]},
]}
S2_RESULTADOS = {"data": [
    {"paperId": "P1", "title": "Mindfulness for anxiety in students", "year": 2019,
     "publicationDate": "2019-04-01", "externalIds": {"DOI": "10.1/m1"}, "authors": []},
    {"paperId": "P2", "title": "A mindfulness program in university", "year": 2018,
     "publicationDate": None, "externalIds": {}, "authors": [{"name": "Luis Rojas"}]},
]}


def test_busqueda_c_envia_la_misma_consulta_a_ambas_fuentes(crear_cliente):
    cliente, sesion = crear_cliente([("api.openalex.org/works ", 200, OPENALEX_RESULTADOS),
                                     ("semanticscholar.org/graph/v1/paper/search ", 200, S2_RESULTADOS)])
    r = buscar_por_palabras_clave(PREGUNTA, CondicionesBusqueda(k=100, fecha_limite="2020-12-31"),
                                  cliente)
    consulta = "mindfulness based interventions anxiety university students"
    llamada_openalex = next(c for c in sesion.llamadas if "openalex" in c)
    llamada_s2 = next(c for c in sesion.llamadas if "semanticscholar" in c)
    assert f'"search": "{consulta}"' in llamada_openalex
    assert '"filter": "to_publication_date:2020-12-31"' in llamada_openalex
    assert '"per_page": 100' in llamada_openalex
    assert f'"query": "{consulta}"' in llamada_s2
    assert '"year": "-2020"' in llamada_s2 and '"limit": 100' in llamada_s2
    assert r.consultas == [consulta]
    assert [x.titulo for x in r.registros] == ["Mindfulness for anxiety in students",
                                               "A mindfulness program in university"]
    assert r.por_fuente == {"openalex": 1, "semantic_scholar": 2}
    assert r.completa


def test_si_falla_una_fuente_continua_con_la_otra(crear_cliente):
    cliente, _ = crear_cliente([("api.openalex.org", 503, None),
                                ("semanticscholar.org/graph/v1/paper/search ", 200, S2_RESULTADOS)])
    r = buscar_por_palabras_clave(PREGUNTA, CondicionesBusqueda(), cliente)
    assert len(r.registros) == 2
    assert not r.completa  # el experimento no debe usar esta búsqueda


def test_pregunta_sin_palabras_clave_no_consulta_nada(crear_cliente):
    cliente, sesion = crear_cliente([])
    r = buscar_por_palabras_clave("¿Cuál es el efecto?", CondicionesBusqueda(), cliente)
    assert r.registros == [] and not r.completa and sesion.llamadas == []


def test_resultado_se_puede_guardar_como_json(crear_cliente):
    cliente, _ = crear_cliente([("api.openalex.org/works ", 200, OPENALEX_RESULTADOS),
                                ("semanticscholar.org/graph/v1/paper/search ", 200, S2_RESULTADOS)])
    r = buscar_por_palabras_clave(PREGUNTA, CondicionesBusqueda(), cliente)
    datos = json.loads(json.dumps(r.a_dict(), ensure_ascii=False))
    assert datos["metodo"] == "palabras_clave" and datos["completa"] is True


# ------------------------------------------------------------- avisos y versiones
JMIR = ("A Mindfulness-Based Intervention for Student Depression, Anxiety, and Stress: "
        "Randomized Controlled Trial")


def test_filtra_correcciones_y_retractaciones_pero_no_estudios_parecidos():
    registros = [
        reg("Correction: Effectiveness of an 8-Week Web-Based Mindfulness Intervention", doi="10.1/a"),
        reg("Erratum to: Mindfulness in students", doi="10.1/b"),
        reg("RETRACTED: A study of anxiety", doi="10.1/c"),
        RegistroBibliografico("openalex", "Algo", ["X"], 2020, doi="10.1/d", tipo="erratum"),
        reg("Correction of refractive errors in children", doi="10.1/e"),  # es un estudio
    ]
    assert [r.doi for r in aplicar_filtros(registros, CondicionesBusqueda())] == ["10.1/e"]


def test_une_preprint_y_articulo_publicado_y_conserva_el_publicado():
    publicado = reg(JMIR, doi="10.2196/23491", fuente="s2")
    preprint = reg(JMIR, doi="10.2196/preprints.23491", fuente="s2")
    for orden in ([publicado, preprint], [preprint, publicado]):
        fusion = fusionar_por_turnos([orden], k=100)
        assert [r.doi for r in fusion] == ["10.2196/23491"]


def test_une_titulos_casi_identicos_con_doi_distinto():
    a = reg(JMIR, doi="10.1/uno")
    b = reg(JMIR + ".", doi="10.1/dos")  # misma obra, diferencia de puntuación
    assert len(fusionar_por_turnos([[a], [b]], k=100)) == 1


def test_titulos_cortos_distintos_no_se_unen():
    assert len(fusionar_por_turnos([[reg("Estudio 1", doi="10.1/1"),
                                     reg("Estudio 10", doi="10.1/10")]], k=100)) == 2


# ------------------------------------------------------------- resúmenes (para el agente)
def test_reconstruye_el_resumen_desde_el_indice_invertido_de_openalex():
    from evaluador.servicios.openalex import reconstruir_resumen
    indice = {"stress": [2], "Mindfulness": [0], "reduces": [1], "anxiety.": [4], "and": [3]}
    assert reconstruir_resumen(indice) == "Mindfulness reduces stress and anxiety."
    assert reconstruir_resumen(None) == "" and reconstruir_resumen({}) == ""


def test_semantic_scholar_entrega_el_resumen(crear_cliente):
    from evaluador.servicios import semantic_scholar
    datos = {"data": [{"paperId": "P1", "title": "T", "year": 2019, "externalIds": {},
                       "authors": [], "abstract": "Un resumen."},
                      {"paperId": "P2", "title": "U", "year": 2019, "externalIds": {},
                       "authors": [], "abstract": None}]}
    cliente, sesion = crear_cliente([("semanticscholar.org/graph/v1/paper/search ", 200, datos)])
    registros = semantic_scholar.buscar_trabajos(cliente, "mindfulness", 10)
    assert "abstract" in sesion.llamadas[0]
    assert [r.resumen for r in registros] == ["Un resumen.", ""]


def test_al_unir_duplicados_se_conserva_el_resumen_de_la_otra_version():
    sin_resumen = reg(JMIR, doi="10.2196/23491", fuente="s2")
    con_resumen = RegistroBibliografico("openalex", JMIR, ["A"], 2020, doi="10.2196/23491",
                                        resumen="Background: ...")
    fusion = fusionar_por_turnos([[sin_resumen], [con_resumen]], k=100)
    assert len(fusion) == 1 and fusion[0].fuente == "s2" and fusion[0].resumen == "Background: ..."
