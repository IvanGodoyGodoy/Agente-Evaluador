"""Búsqueda del agente (X): ciclo ReAct con un LLM simulado y fuentes simuladas (RF-07)."""

import json
import re

import pytest

from evaluador import config
from evaluador.busqueda import agente
from evaluador.busqueda.agente import (PARADA_CANDIDATOS, PARADA_DECISION, PARADA_ERROR,
                                       PARADA_MAXIMO, PARADA_SATURACION, PARADA_SIN_CONSULTAS,
                                       IndiceEstudios, ParametrosAgente, buscar_con_agente,
                                       limpiar_consulta, validar_juicios, validar_plan)
from evaluador.busqueda.condiciones import CondicionesBusqueda, mismo_estudio
from evaluador.modelos import RegistroBibliografico
from evaluador.servicios.cliente_http import ErrorServicio
from evaluador.servicios.llm import ErrorFormatoLLM
from llm_simulado import LLMSimulado, falla, plan

PREGUNTA = "What is the effectiveness of mobile mindfulness meditation on university students?"
TEMAS = ["anxiety", "depression", "stress", "sleep", "burnout", "wellbeing", "resilience",
         "attention", "rumination", "loneliness", "fatigue", "worry", "mood", "insomnia", "empathy"]


def reg(titulo, doi="", anio=2019, fecha="", fuente="openalex", resumen="", tipo=""):
    return RegistroBibliografico(fuente, titulo, ["Autor"], anio, doi=doi, fecha_publicacion=fecha,
                                 resumen=resumen, tipo=tipo)


def mindfulness(tema, **datos):
    return reg(f"Effects of mindfulness training on {tema} in nursing students", **datos)


def otro(tema, **datos):
    return reg(f"Physical exercise and {tema} among older adults in rural areas", **datos)


class Secuencia:
    """Respuestas sucesivas de una fuente a la misma consulta (por ejemplo, falla y luego responde)."""

    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)

    def siguiente(self):
        return self.respuestas.pop(0)


class FuentesSimuladas:
    """Respuestas fijas por consulta para OpenAlex y Semantic Scholar."""

    def __init__(self, openalex=None, semantic_scholar=None):
        self.tablas = {"openalex": openalex or {}, "semantic_scholar": semantic_scholar or {}}
        self.llamadas: list[tuple] = []

    def fuentes(self):
        return tuple((nombre, self._buscar(nombre)) for nombre in self.tablas)

    def _buscar(self, nombre):
        def buscar(cliente, consulta, cantidad, fecha_limite):
            self.llamadas.append((nombre, consulta, cantidad, fecha_limite))
            valor = self.tablas[nombre].get(consulta, [])
            if isinstance(valor, Secuencia):
                valor = valor.siguiente()
            if isinstance(valor, Exception):
                raise valor
            return list(valor)[:cantidad]
        return buscar

    def consultas(self, nombre="openalex"):
        return [c for n, c, *_ in self.llamadas if n == nombre]


@pytest.fixture
def fuentes(monkeypatch):
    def _crear(openalex=None, semantic_scholar=None):
        simuladas = FuentesSimuladas(openalex, semantic_scholar)
        monkeypatch.setattr(agente, "FUENTES", simuladas.fuentes())
        return simuladas
    return _crear


def ejecutar(llm, condiciones=None, **opciones):
    # Salvo que la prueba indique otros parámetros, el agente puede terminar desde el segundo
    # ciclo: así cada prueba programa solo las rondas que necesita.
    opciones.setdefault("parametros", ParametrosAgente(min_ciclos=1))
    return buscar_con_agente(PREGUNTA, condiciones or CondicionesBusqueda(), cliente=object(),
                             llm=llm, **opciones)


# ------------------------------------------------------------- ciclo completo
def test_ciclo_completo_con_las_apis_simuladas(crear_cliente):
    openalex = {"results": [
        {"id": "W1", "display_name": "Exercise and sleep in older adults", "publication_year": 2019,
         "doi": "https://doi.org/10.1/x1", "authorships": []},
        {"id": "W2", "display_name": "Mindfulness app for university students", "publication_year": 2020,
         "publication_date": "2020-03-01", "doi": "https://doi.org/10.1/m1", "authorships": [],
         "abstract_inverted_index": {"Mindfulness": [0], "reduces": [1], "stress": [2]}},
    ]}
    s2 = {"data": [{"paperId": "P1", "title": "Mindfulness app for university students", "year": 2020,
                    "externalIds": {"DOI": "10.1/M1"}, "authors": [], "abstract": None},
                   {"paperId": "P2", "title": "Smartphone mindfulness meditation and student stress",
                    "year": 2019, "externalIds": {}, "authors": [], "abstract": "A randomized trial."}]}
    cliente, sesion = crear_cliente([('"search": "mindfulness app students"', 200, openalex),
                                     ('"query": "mindfulness app students"', 200, s2)])
    llm = LLMSimulado([plan("mindfulness app students"), plan(terminar=True)])

    r = buscar_con_agente(PREGUNTA, CondicionesBusqueda(k=100, fecha_limite="2021-07-16"),
                          cliente, llm=llm, parametros=ParametrosAgente(min_ciclos=1))

    assert r.metodo == "agente" and r.completa
    assert r.consultas == ["mindfulness app students"]
    llamada_openalex = next(c for c in sesion.llamadas if "openalex" in c)
    llamada_s2 = next(c for c in sesion.llamadas if "semanticscholar" in c)
    profundidad = config.AGENTE_RESULTADOS_POR_CONSULTA  # la misma que la búsqueda C
    assert f'"per_page": {profundidad}' in llamada_openalex
    assert '"filter": "to_publication_date:2021-07-16"' in llamada_openalex
    assert f'"limit": {profundidad}' in llamada_s2 and '"year": "-2021"' in llamada_s2
    # El resumen de OpenAlex se reconstruye y se entrega al LLM para juzgar.
    assert "Resumen: Mindfulness reduces stress" in llm.juicios()[0]
    # Primero los pertinentes; el duplicado (mismo DOI en ambas fuentes) aparece una vez.
    assert [x.titulo for x in r.registros] == ["Mindfulness app for university students",
                                               "Smartphone mindfulness meditation and student stress",
                                               "Exercise and sleep in older adults"]
    d = r.detalle
    assert d["criterio_parada"] == PARADA_DECISION and d["semilla"] == 1
    assert len(d["ciclos"]) == 2 and d["ciclos"][0]["razonamiento"] == "análisis simulado"
    assert d["ciclos"][0]["consultas"][0] == {
        "consulta": "mindfulness app students", "por_fuente": {"openalex": 2, "semantic_scholar": 2},
        "encontrados": 3, "nuevos": 3, "pertinentes": 2}
    assert d["total_candidatos"] == 3 and d["total_pertinentes"] == 2
    assert d["uso_llm"]["llamadas"] == 3 and d["uso_llm"]["costo_usd"] == pytest.approx(0.003)
    assert d["modelos_respuesta"] == ["simulado-1"] and d["huellas_sistema"] == ["fp_1"]
    assert r.por_fuente == {"openalex": 2, "semantic_scholar": 2}


def test_aplica_las_mismas_condiciones_que_la_busqueda_c(fuentes):
    fuentes(openalex={"q1": [
        mindfulness("anxiety", fecha="2020-05-01"),
        mindfulness("stress", fecha="2021-02-01"),                 # posterior a la fecha límite
        mindfulness("sleep", doi="10.1/propia-revision"),          # la propia revisión
        reg("Correction: Effects of mindfulness on mood", doi="10.1/c"),  # aviso editorial
        mindfulness("burnout"), mindfulness("fatigue"),
    ]})
    llm = LLMSimulado([plan("q1"), plan(terminar=True)])
    condiciones = CondicionesBusqueda(k=2, fecha_limite="2020-12-31",
                                      excluir_dois=frozenset({"10.1/PROPIA-REVISION"}))
    r = ejecutar(llm, condiciones)
    assert r.detalle["total_candidatos"] == 3                      # anxiety, burnout, fatigue
    assert len(r.registros) == 2                                   # k = 2
    assert all("stress" not in x.titulo and "sleep" not in x.titulo for x in r.registros)


# ------------------------------------------------------------- consultas
def test_limpia_la_sintaxis_de_las_consultas():
    assert limpiar_consulta('mindfulness AND "university students" (app)*') == \
        "mindfulness university students app"
    assert limpiar_consulta("  yoga OR meditation, ") == "yoga meditation"


def test_no_repite_consultas_con_las_mismas_palabras(fuentes):
    simuladas = fuentes(openalex={"mindfulness students": [mindfulness("anxiety")]})
    llm = LLMSimulado([plan('mindfulness AND "students"', "students mindfulness"),
                       plan("Students, Mindfulness")])
    r = ejecutar(llm)
    assert simuladas.consultas() == ["mindfulness students"]
    assert r.detalle["criterio_parada"] == PARADA_SIN_CONSULTAS


def test_descarta_las_consultas_con_demasiadas_palabras(fuentes):
    larga = "mobile mindfulness university students mental health"
    simuladas = fuentes(openalex={"mindfulness students": [mindfulness("anxiety")]})
    llm = LLMSimulado([plan("mindfulness students", larga), plan(terminar=True)])
    r = ejecutar(llm)
    assert simuladas.consultas() == ["mindfulness students"]
    assert r.detalle["ciclos"][0]["consultas_descartadas"] == [larga]
    # Las instrucciones usan el mismo máximo que la validación (config.py).
    sistema = llm.llamadas[0][1][0]["content"]
    assert "Usa de 2 a 4 palabras clave" in sistema and "de más de 4 palabras se descartan" in sistema


def test_si_todas_las_consultas_son_largas_se_vuelven_a_pedir():
    largas = {"consultas": ["one two three four five", "uno dos tres cuatro cinco seis"]}
    with pytest.raises(ErrorFormatoLLM, match="más de 4 palabras"):
        validar_plan(largas, exigir_consultas=False, max_palabras=4)
    with pytest.raises(ErrorFormatoLLM, match="más de 4 palabras"):
        validar_plan(largas, exigir_consultas=True, max_palabras=4)
    # Si el agente decide terminar, las consultas sobrantes no importan.
    assert validar_plan(largas | {"terminar": True}, False, 4)["terminar"] is True
    assert validar_plan(largas, False, max_palabras=6)["consultas"] == largas["consultas"]


def test_el_agente_reformula_al_menos_una_vez_antes_de_poder_terminar(fuentes):
    # Con los parámetros por defecto (mínimo 2 ciclos), la decisión de terminar del segundo
    # ciclo no se acepta ni se ofrece: X se define por reformular sus consultas.
    simuladas = fuentes(openalex={"q1": [mindfulness("anxiety")], "q2": [mindfulness("mood")]})
    llm = LLMSimulado([plan("q1"), plan("q2", terminar=True), plan(terminar=True)])
    r = buscar_con_agente(PREGUNTA, CondicionesBusqueda(), cliente=object(), llm=llm)
    assert ParametrosAgente().min_ciclos == 2
    assert simuladas.consultas() == ["q1", "q2"]
    assert r.detalle["criterio_parada"] == PARADA_DECISION
    segunda, tercera = [m[-1]["content"] for etapa, m, _ in llm.llamadas if etapa == "consultas"][1:]
    assert "todavía no se puede terminar" in segunda and '"terminar": true' not in segunda
    assert '"terminar": true' in tercera


def test_antes_del_minimo_de_ciclos_se_exigen_consultas():
    with pytest.raises(ErrorFormatoLLM, match="todavía no se puede terminar"):
        validar_plan({"consultas": [], "terminar": True}, exigir_consultas=True, max_palabras=4)
    assert validar_plan({"consultas": [], "terminar": True}, False, 4)["terminar"] is True


def test_el_primer_ciclo_siempre_busca_aunque_el_llm_quiera_terminar(fuentes):
    simuladas = fuentes(openalex={"q1": [mindfulness("anxiety")]})
    ejecutar(LLMSimulado([plan("q1", terminar=True), plan(terminar=True)]))
    assert simuladas.consultas() == ["q1"]


def test_la_segunda_ronda_informa_lo_observado(fuentes):
    fuentes(openalex={"q1": [mindfulness("anxiety"), otro("sleep")], "q2": [mindfulness("mood")]})
    llm = LLMSimulado([plan("q1"), plan("q2"), plan(terminar=True)])
    ejecutar(llm)
    segunda = [m[-1]["content"] for etapa, m, _ in llm.llamadas if etapa == "consultas"][1]
    assert '- "q1": 2 encontrados, 2 nuevos, 1 pertinentes' in segunda
    assert "Effects of mindfulness training on anxiety in nursing students (2019)" in segunda
    assert "Physical exercise and sleep among older adults in rural areas (2019)" in segunda


# ------------------------------------------------------------- criterios de parada
def test_para_al_llegar_al_maximo_de_ciclos(fuentes):
    fuentes(openalex={"q1": [mindfulness("anxiety")], "q2": [mindfulness("mood")]})
    llm = LLMSimulado([plan("q1"), plan("q2")])
    r = ejecutar(llm, parametros=ParametrosAgente(max_ciclos=2))
    assert r.detalle["criterio_parada"] == PARADA_MAXIMO
    assert len(r.detalle["ciclos"]) == 2 and llm.planes == []


def test_para_si_un_ciclo_no_trae_pertinentes_nuevos(fuentes):
    fuentes(openalex={"q1": [mindfulness("anxiety")], "q2": [otro("sleep"), otro("mood")]})
    llm = LLMSimulado([plan("q1"), plan("q2"), plan("q3")])
    r = ejecutar(llm)
    assert r.detalle["criterio_parada"] == PARADA_SATURACION
    assert llm.planes == [plan("q3")]  # no se pidió una tercera ronda


def test_para_al_llegar_al_tope_de_candidatos(fuentes):
    fuentes(openalex={"q1": [mindfulness(t) for t in TEMAS[:5]]})
    llm = LLMSimulado([plan("q1"), plan("q2")])
    r = ejecutar(llm, parametros=ParametrosAgente(max_candidatos=3))
    assert r.detalle["criterio_parada"] == PARADA_CANDIDATOS
    assert r.detalle["total_candidatos"] == 3


# ------------------------------------------------------------- juicio de pertinencia
def orden_presentado(llm):
    return re.findall(r"^\[\d+\] (.+)$", "\n".join(llm.juicios()), re.MULTILINE)


def test_orden_aleatorio_reproducible_con_la_semilla(fuentes):
    fuentes(openalex={"q1": [mindfulness(t) for t in TEMAS]})
    ordenes = {}
    for nombre, semilla in (("a", 1), ("b", 1), ("c", 2)):
        llm = LLMSimulado([plan("q1"), plan(terminar=True)])
        r = ejecutar(llm, semilla=semilla)
        ordenes[nombre] = orden_presentado(llm)
        assert r.detalle["total_pertinentes"] == 15  # cada juicio vuelve a su estudio
    assert ordenes["a"] == ordenes["b"] != ordenes["c"]
    assert ordenes["a"] != [mindfulness(t).titulo for t in TEMAS]  # no es el orden de llegada


def test_juzga_por_lotes(fuentes):
    fuentes(openalex={"q1": [mindfulness(t) for t in TEMAS]})
    llm = LLMSimulado([plan("q1"), plan(terminar=True)])
    ejecutar(llm, parametros=ParametrosAgente(lote_juicio=6, min_ciclos=1))
    assert [len(re.findall(r"^\[\d+\]", m, re.MULTILINE)) for m in llm.juicios()] == [6, 6, 3]


def test_vuelve_a_pedir_los_estudios_que_quedaron_sin_juicio(fuentes):
    fuentes(openalex={"q1": [mindfulness("anxiety"), mindfulness("stress"), otro("sleep")]})
    llm = LLMSimulado([plan("q1"), plan(terminar=True)], omitir_en_primer_juicio={2})
    r = ejecutar(llm)
    assert len(llm.juicios()) == 2
    assert len(re.findall(r"^\[\d+\]", llm.juicios()[1], re.MULTILINE)) == 1
    assert r.completa and r.detalle["total_juzgados"] == 3


def test_validar_juicios_descarta_ids_y_puntajes_que_no_corresponden():
    datos = {"juicios": [{"id": 1, "puntaje": 3, "motivo": "  población   y resultado "},
                         {"id": "2", "puntaje": "2"},
                         {"id": 2, "puntaje": 0},             # repetido: vale el primero
                         {"id": 3, "puntaje": 5},             # fuera de la escala
                         {"id": 9, "puntaje": 1},             # id que no se pidió
                         "texto suelto"]}
    assert validar_juicios(datos, frozenset({1, 2, 3})) == {1: (3, "población y resultado"),
                                                            2: (2, "")}
    with pytest.raises(ErrorFormatoLLM):
        validar_juicios({"juicios": [{"id": 9, "puntaje": 1}]}, frozenset({1}))
    with pytest.raises(ErrorFormatoLLM):
        validar_juicios({"otra_cosa": []}, frozenset({1}))


def test_a_igual_puntaje_gana_el_estudio_que_encontraron_mas_consultas(fuentes):
    a, b, c = mindfulness("anxiety"), mindfulness("stress"), mindfulness("mood")
    fuentes(openalex={"q1": [a, b, otro("sleep")], "q2": [b, c]})
    llm = LLMSimulado([plan("q1"), plan("q2"), plan(terminar=True)])
    r = ejecutar(llm)
    assert [x.titulo for x in r.registros] == [b.titulo, a.titulo, c.titulo, otro("sleep").titulo]
    assert r.detalle["candidatos"][0]["consultas"] == ["q1", "q2"]


# ------------------------------------------------------------- fallas
def test_si_falla_una_fuente_continua_pero_queda_incompleta(fuentes):
    fuentes(openalex={"q1": ErrorServicio("openalex: HTTP 503")},
            semantic_scholar={"q1": [mindfulness("anxiety", fuente="semantic_scholar")]})
    r = ejecutar(LLMSimulado([plan("q1"), plan(terminar=True)]))
    assert r.errores == ["openalex: HTTP 503 (consulta: q1)"] and not r.completa
    assert len(r.registros) == 1


def test_reintenta_al_final_del_ciclo_la_fuente_que_fallo(fuentes):
    s2 = Secuencia(ErrorServicio("semantic_scholar: HTTP 429"),
                   [mindfulness("stress", fuente="semantic_scholar")])
    simuladas = fuentes(openalex={"q1": [mindfulness("anxiety")]}, semantic_scholar={"q1": s2})
    avance = []
    r = ejecutar(LLMSimulado([plan("q1"), plan(terminar=True)]), progreso=avance.append)
    assert r.completa and r.errores == []
    assert simuladas.consultas("semantic_scholar") == ["q1", "q1"]
    resumen = r.detalle["ciclos"][0]["consultas"][0]
    assert resumen["por_fuente"] == {"openalex": 1, "semantic_scholar": 1}
    assert resumen["fuentes_reintentadas"] == ["semantic_scholar"]
    assert (resumen["encontrados"], resumen["nuevos"], resumen["pertinentes"]) == (2, 2, 2)
    assert r.detalle["total_juzgados"] == 2  # lo que trajo el reintento también se juzgó
    assert any("respondió al reintentar «q1»" in mensaje for mensaje in avance)


def test_si_el_llm_falla_antes_del_reintento_quedan_ambos_errores(fuentes):
    fuentes(openalex={"q1": [mindfulness("anxiety")]},
            semantic_scholar={"q1": ErrorServicio("semantic_scholar: HTTP 429")})
    r = ejecutar(LLMSimulado([plan("q1")], juez=falla()))
    assert r.errores[0].startswith("llm: ")
    assert r.errores[1] == "semantic_scholar: HTTP 429 (consulta: q1)"


def test_si_falla_el_llm_al_juzgar_se_detiene_y_queda_incompleta(fuentes):
    fuentes(openalex={"q1": [mindfulness("anxiety"), otro("sleep")]})
    r = ejecutar(LLMSimulado([plan("q1"), plan("q2")], juez=falla()))
    assert r.detalle["criterio_parada"] == PARADA_ERROR and not r.completa
    assert r.errores[0].startswith("llm: HTTP 503")
    assert len(r.registros) == 2 and all(c["puntaje"] is None for c in r.detalle["candidatos"])


def test_si_falla_el_llm_al_comenzar_no_consulta_las_fuentes(fuentes):
    simuladas = fuentes(openalex={"q1": [mindfulness("anxiety")]})
    r = ejecutar(LLMSimulado([falla("HTTP 401: la clave LLM_API_KEY no es válida")]))
    assert simuladas.llamadas == [] and r.registros == [] and not r.completa
    assert r.detalle["criterio_parada"] == PARADA_ERROR


# ------------------------------------------------------------- duplicados y registro
@pytest.mark.parametrize("a, b", [
    (reg("Uno", doi="10.1/X"), reg("Otro título", doi="https://doi.org/10.1/x")),
    (reg("A mindfulness-based intervention for student anxiety: randomized trial", doi="10.2196/1"),
     reg("A Mindfulness-Based Intervention for Student Anxiety: Randomized Trial.",
         doi="10.2196/preprints.1")),
    (reg("Estudio 1", doi="10.1/1"), reg("Estudio 10", doi="10.1/10")),
    (mindfulness("anxiety"), mindfulness("stress")),
    (reg("Yoga"), reg("yoga")),
])
def test_el_indice_reconoce_los_mismos_duplicados_que_la_busqueda_c(a, b):
    indice = IndiceEstudios()
    indice.agregar(a, 0)
    assert (indice.buscar(b) == 0) == mismo_estudio(a, b)


def test_el_resultado_se_puede_guardar_en_json(fuentes):
    fuentes(openalex={"q1": [mindfulness("anxiety", resumen="Texto del resumen.")]})
    r = ejecutar(LLMSimulado([plan("q1"), plan(terminar=True)]))
    datos = json.loads(json.dumps(r.a_dict(), ensure_ascii=False))
    assert datos["metodo"] == "agente" and datos["completa"] is True
    assert datos["detalle"]["candidatos"][0]["motivo"] == "simulado"
    assert datos["registros"][0]["resumen"] == "Texto del resumen."
