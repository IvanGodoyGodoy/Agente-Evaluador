"""Medición del recall@k sobre revisiones publicadas y el comando recall_cli."""

import csv
import json

import pytest

from evaluador import config, diagnostico_cli, recall_cli
from evaluador.experimentacion import recall
from evaluador.experimentacion.recall import (mediana_recall, medir_revision, recall_por_revision,
                                              ubicar_faltantes)
from evaluador.modelos import (EstudioIncluido, RegistroBibliografico, ResultadoBusqueda,
                               RevisionPublicada)
from evaluador.servicios.llm import ErrorConfiguracionLLM, UsoLLM

REVISION = RevisionPublicada(
    id="R01", pregunta="Mindfulness and anxiety in students", fecha_limite="2020-12-31",
    doi_revision="10.1000/rev1",
    incluidos=[EstudioIncluido("Mindfulness training reduces anxiety", "10.1000/a", 2019),
               EstudioIncluido("Yoga and test anxiety", "10.1000/b", 2018)])


def busqueda_falsa(registros, errores=()):
    usadas = []

    def buscar(pregunta, condiciones, cliente=None):
        usadas.append(condiciones)
        return ResultadoBusqueda(metodo="palabras_clave", pregunta=pregunta, consultas=["q"],
                                 registros=list(registros), k=condiciones.k,
                                 errores=list(errores))
    return buscar, usadas


def reg(titulo, doi=""):
    return RegistroBibliografico("openalex", titulo, ["Smith"], 2019, doi=doi)


def test_la_busqueda_usa_la_fecha_limite_k_y_excluye_la_propia_revision():
    buscar, usadas = busqueda_falsa([reg("Otro estudio"), reg("x", doi="10.1000/a")])
    m = medir_revision(REVISION, k=50, buscar=buscar)
    condiciones = usadas[0]
    assert condiciones.k == 50 and condiciones.fecha_limite == "2020-12-31"
    assert condiciones.excluir_dois == frozenset({"10.1000/rev1"})
    assert m.recall.recall == 0.5 and m.recall.encontrados[0].posicion == 2


def test_la_mediana_ignora_las_busquedas_incompletas():
    completa, _ = busqueda_falsa([reg("x", doi="10.1000/a"), reg("y", doi="10.1000/b")])
    vacia, _ = busqueda_falsa([])
    fallida, _ = busqueda_falsa([], errores=["semantic_scholar: HTTP 429"])
    mediciones = [medir_revision(REVISION, buscar=completa),   # recall 1.0
                  medir_revision(REVISION, buscar=vacia),      # recall 0.0
                  medir_revision(REVISION, buscar=fallida)]    # incompleta: no cuenta
    assert mediana_recall(mediciones) == 0.5
    assert mediana_recall([]) is None


def test_cada_revision_vale_la_mediana_de_sus_repeticiones():
    otra = RevisionPublicada(id="R02", pregunta="P", fecha_limite="2020-12-31",
                             incluidos=[EstudioIncluido("Yoga and test anxiety", "10.1000/b")])
    uno, _ = busqueda_falsa([reg("x", doi="10.1000/a"), reg("y", doi="10.1000/b")])
    medio, _ = busqueda_falsa([reg("x", doi="10.1000/a")])
    nada, _ = busqueda_falsa([])
    fallida, _ = busqueda_falsa([], errores=["llm: HTTP 503"])
    mediciones = ([medir_revision(REVISION, buscar=b, repeticion=i)
                   for i, b in enumerate((uno, medio, nada), start=1)]
                  + [medir_revision(otra, buscar=fallida)])
    assert recall_por_revision(mediciones) == {"R01": 0.5, "R02": None}
    assert mediana_recall(mediciones) == 0.5  # R02 no tiene ejecuciones completas


# ------------------------------------------------------------- comando recall_cli
@pytest.fixture
def conjunto(tmp_path, monkeypatch):
    (tmp_path / "revisiones.csv").write_text(
        "id,pregunta,fecha_limite,doi_revision,titulo_revision\n"
        "R01,Mindfulness and anxiety in students,2020-12-31,10.1000/rev1,Revisión\n", "utf-8")
    (tmp_path / "incluidos.csv").write_text(
        "revision,titulo,doi,anio,primer_autor\n"
        "R01,Mindfulness training reduces anxiety,10.1000/a,2019,Smith\n"
        "R01,Yoga and test anxiety,10.1000/b,2018,Lee\n", "utf-8")
    monkeypatch.setattr(config, "CARPETA_REGISTROS", tmp_path / "registros")
    monkeypatch.setattr(recall_cli, "ClienteHTTP", lambda: None)
    return [str(tmp_path / "revisiones.csv"), str(tmp_path / "incluidos.csv")]


def leer_csv(ruta):
    with open(ruta, encoding="utf-8-sig") as f:
        return list(csv.reader(f, delimiter=";"))


def carpeta_resultados(tmp_path):
    return next((tmp_path / "registros" / "experimentos").iterdir())


def test_recall_cli_guarda_un_json_por_ejecucion_y_los_resumenes(conjunto, tmp_path, monkeypatch,
                                                                  capsys):
    buscar, _ = busqueda_falsa([reg("x", doi="10.1000/a")])
    monkeypatch.setitem(recall.METODOS, "palabras_clave", buscar)

    codigo = recall_cli.main(conjunto + ["--k", "10", "--mostrar-faltantes",
                                         "--repeticiones", "3"])

    assert codigo == 0
    salida = capsys.readouterr().out
    assert "se ejecuta una vez por revisión" in salida  # C no se repite
    assert "Mediana del recall@10 (solo búsquedas completas): 0.50" in salida
    assert "no encontrado: Yoga and test anxiety" in salida
    carpeta = carpeta_resultados(tmp_path)
    assert carpeta.name.startswith("palabras_clave_k10_")
    datos = json.loads((carpeta / "R01_rep1.json").read_text("utf-8"))
    assert datos["recall"]["recall"] == 0.5 and datos["busqueda"]["completa"] is True
    assert leer_csv(carpeta / "resumen.csv") == [
        ["revision", "repeticion", "incluidos", "encontrados", "recall_at_10", "busqueda_completa"],
        ["R01", "1", "2", "1", "0,5000", "si"]]
    assert leer_csv(carpeta / "por_revision.csv") == [
        ["revision", "ejecuciones", "completas", "recall_at_10"], ["R01", "1", "1", "0,5000"]]


class LLMFalso:
    def __init__(self):
        self.uso_total = UsoLLM(llamadas=6, tokens_entrada=600, tokens_salida=60, costo_usd=0.006)

    def descripcion(self):
        return {"base_url": "https://api.deepseek.com", "modelo": "deepseek-flash"}


YOGA_EN_LA_POSICION_150 = {"posicion": 150, "titulo": "Yoga and test anxiety", "doi": "10.1000/b",
                           "anio": 2018, "primer_autor": "Lee", "fuente": "openalex", "puntaje": 2}


@pytest.fixture
def agente_falso(monkeypatch):
    """Tres repeticiones simuladas: recall 1.0, 0.5 (el otro incluido quedó en la posición
    150) y 0.0 (ninguna consulta trajo los incluidos)."""
    resultados = {1: [reg("x", doi="10.1000/a"), reg("y", doi="10.1000/b")],
                  2: [reg("x", doi="10.1000/a")],
                  3: []}
    candidatos = {1: [], 2: [YOGA_EN_LA_POSICION_150], 3: []}
    usadas = []

    def agente_falso(pregunta, condiciones, cliente=None, *, llm, semilla, progreso):
        usadas.append(semilla)
        progreso("  ciclo 1: avance simulado")
        return ResultadoBusqueda(
            metodo="agente", pregunta=pregunta, consultas=["q1", "q2"],
            registros=resultados[semilla - 4], k=condiciones.k,
            detalle={"semilla": semilla, "total_candidatos": 30, "total_pertinentes": 5,
                     "candidatos": candidatos[semilla - 4],
                     "criterio_parada": "el agente decidió terminar", "duracion_seg": 12.5,
                     "modelos_respuesta": ["deepseek-flash"],
                     "uso_llm": {"llamadas": 2, "tokens_entrada": 200, "tokens_salida": 20,
                                 "costo_usd": 0.002}})
    monkeypatch.setitem(recall.METODOS, "agente", agente_falso)
    monkeypatch.setattr(recall_cli, "ClienteLLM", LLMFalso)
    return usadas


def test_recall_cli_repite_el_agente_con_semillas_distintas(conjunto, tmp_path, agente_falso,
                                                            capsys):
    codigo = recall_cli.main(conjunto + ["--metodo", "agente", "--repeticiones", "3",
                                         "--semilla", "5", "--mostrar-faltantes"])

    assert codigo == 0 and agente_falso == [5, 6, 7]
    salida = capsys.readouterr().out
    assert "Modelo: deepseek-flash (https://api.deepseek.com)" in salida
    assert "ciclo 1: avance simulado" in salida
    assert "Mediana del recall@100 (solo búsquedas completas): 0.50" in salida
    assert "costo estimado: US$ 0.0060" in salida
    # Los incluidos que faltan: si alguna consulta los trajo y dónde quedaron.
    assert "recall@100 = 0.50 (1 de 2 incluidos; 1 más quedó después del puesto 100)" in salida
    assert ("no encontrado: Yoga and test anxiety (2018): lo encontró, pero quedó en la "
            "posición 150 (puntaje 2)") in salida
    assert "no encontrado: Mindfulness training reduces anxiety (2019): no lo trajo ninguna consulta" in salida
    carpeta = carpeta_resultados(tmp_path)
    assert sorted(p.name for p in carpeta.glob("*.json")) == [
        "R01_rep1.json", "R01_rep2.json", "R01_rep3.json"]
    filas = leer_csv(carpeta / "resumen.csv")
    assert filas[0][:8] == ["revision", "repeticion", "incluidos", "encontrados",
                            "recall_at_100", "busqueda_completa", "recall_candidatos", "semilla"]
    assert filas[1] == ["R01", "1", "2", "2", "1,0000", "si", "1,0000", "5", "2", "30", "5",
                        "el agente decidió terminar", "2", "200", "20", "0,002000", "12,5"]
    assert [f[6] for f in filas[1:]] == ["1,0000", "1,0000", "0,0000"]
    assert leer_csv(carpeta / "por_revision.csv")[1] == ["R01", "3", "3", "0,5000"]


def test_diagnostico_de_un_experimento_guardado(conjunto, tmp_path, agente_falso, capsys):
    recall_cli.main(conjunto + ["--metodo", "agente", "--repeticiones", "3", "--semilla", "5"])
    capsys.readouterr()
    assert diagnostico_cli.main([str(carpeta_resultados(tmp_path))]) == 0
    salida = capsys.readouterr().out
    assert "R01_rep2: recall@100 = 0.50 (1 de 2); en alguna consulta: 2 de 2" in salida
    assert "Lee (2018): lo encontró, pero quedó en la posición 150 (puntaje 2)" in salida
    assert "R01_rep3: recall@100 = 0.00 (0 de 2); en alguna consulta: 0 de 2" in salida


def test_diagnostico_sin_resultados(tmp_path, capsys):
    assert diagnostico_cli.main([str(tmp_path)]) == 1
    assert "No hay resultados" in capsys.readouterr().out


def test_ubica_un_faltante_citado_sin_subtitulo_gracias_al_primer_autor():
    citado = EstudioIncluido("Yoga and test anxiety", anio=2018, primer_autor="Lee")
    candidato = {"posicion": 120, "titulo": "Yoga and test anxiety: a pilot study", "doi": "",
                 "anio": 2018, "primer_autor": "Min-Ji Lee", "fuente": "openalex", "puntaje": 3}
    [ubicacion] = ubicar_faltantes([candidato], [citado])
    assert (ubicacion.posicion, ubicacion.puntaje) == (120, 3)
    sin_autor = candidato | {"primer_autor": ""}
    assert ubicar_faltantes([sin_autor], [citado])[0].posicion is None


def test_recall_cli_avisa_si_falta_configurar_el_llm(conjunto, monkeypatch, capsys):
    def sin_configurar():
        raise ErrorConfiguracionLLM("Revisa el archivo .env: falta LLM_BASE_URL.")
    monkeypatch.setattr(recall_cli, "ClienteLLM", sin_configurar)
    assert recall_cli.main(conjunto + ["--metodo", "agente"]) == 1
    salida = capsys.readouterr().out
    assert "falta LLM_BASE_URL" in salida and "probar_llm" in salida


def test_recall_cli_muestra_los_errores_del_csv(tmp_path, capsys):
    (tmp_path / "revisiones.csv").write_text("id,pregunta,fecha_limite\nR01,P,mañana\n", "utf-8")
    (tmp_path / "incluidos.csv").write_text("revision,titulo,doi,anio,primer_autor\n", "utf-8")
    codigo = recall_cli.main([str(tmp_path / "revisiones.csv"), str(tmp_path / "incluidos.csv")])
    assert codigo == 1
    salida = capsys.readouterr().out
    assert "fecha_limite no válida" in salida and "R01 no tiene estudios" in salida
