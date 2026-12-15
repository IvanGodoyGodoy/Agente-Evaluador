"""Diversidad de las fuentes (RF-14): idioma, acceso abierto y país del primer autor según OpenAlex."""

import json

import pytest

from evaluador import config, verificar_cli
from evaluador.metricas.diversidad import (DatosObra, calcular_diversidad, datos_de_la_obra,
                                           describir)
from evaluador.modelos import Estado, Referencia, RegistroBibliografico, ResultadoVerificacion
from evaluador.servicios import openalex
from evaluador.servicios.cliente_http import ErrorServicio


def obra(id_, idioma, abierta, pais, estado="gold", por_institucion=False):
    """Una obra como la entrega OpenAlex (solo los campos que se usan)."""
    autoria = {"author_position": "first"}
    if por_institucion:
        autoria["institutions"] = [{"country_code": pais}]
    else:
        autoria["countries"] = [pais] if pais else []
    return {"id": f"https://openalex.org/{id_}", "language": idioma,
            "open_access": {"is_oa": abierta, "oa_status": estado if abierta else "closed"},
            "authorships": [autoria]}


def test_lee_idioma_acceso_y_pais_del_primer_autor():
    datos = datos_de_la_obra(3, obra("W1", "es", True, "cl", "diamond"))
    assert datos == DatosObra(3, "W1", "es", True, "diamond", "CL")
    # Sin la lista de países de la autoría, se usa el de su institución.
    assert datos_de_la_obra(1, obra("W2", "en", False, "US", por_institucion=True)).pais == "US"
    # El primer autor es el que OpenAlex marca como «first», aunque no venga primero.
    desordenada = {"authorships": [{"author_position": "middle", "countries": ["DE"]},
                                   {"author_position": "first", "countries": ["ES"]}]}
    assert datos_de_la_obra(1, desordenada).pais == "ES"
    vacia = datos_de_la_obra(1, {})
    assert (vacia.idioma, vacia.acceso_abierto, vacia.pais) == (None, None, None)


def encontrada(fuente, doi="", identificador="", estado=Estado.CORRECTA):
    registro = RegistroBibliografico(fuente, "Título", ["Autor"], 2020, doi, identificador)
    return ResultadoVerificacion(Referencia("..."), estado, registro=registro)


OBRAS = {"10.1/a": obra("W1", "en", True, "US"), "10.1/b": obra("W2", "en", False, "US"),
         "10.1/c": obra("W3", "es", True, "ES"), "W4": obra("W4", "en", None, None)}


@pytest.fixture
def openalex_simulado(monkeypatch):
    consultas = []

    def obtener_obra(cliente, doi="", identificador=""):
        consultas.append(doi or identificador)
        if doi == "10.1/error":
            raise ErrorServicio("openalex: HTTP 503")
        return OBRAS.get(doi or identificador.rsplit("/", 1)[-1])

    monkeypatch.setattr(openalex, "obtener_obra", obtener_obra)
    return consultas


TRABAJO = [
    encontrada("crossref", "10.1/a"),
    encontrada("crossref", "10.1/b", estado=Estado.METADATOS_INCORRECTOS),
    encontrada("crossref", "10.1/c"),
    encontrada("openalex", identificador="https://openalex.org/W4"),  # un libro sin DOI
    encontrada("semantic_scholar"),          # sin DOI ni ID de OpenAlex: sin registro
    encontrada("crossref", "10.1/error"),    # OpenAlex no responde: sin registro
    ResultadoVerificacion(Referencia("..."), Estado.NO_ENCONTRADA),
    ResultadoVerificacion(Referencia("..."), Estado.DATOS_INSUFICIENTES),
]


def test_proporciones_sobre_las_referencias_encontradas(openalex_simulado):
    d = calcular_diversidad(TRABAJO, cliente=None)
    assert (d.encontradas, len(d.obras), d.sin_registro) == (6, 4, 2)
    assert openalex_simulado == ["10.1/a", "10.1/b", "10.1/c", "https://openalex.org/W4", "10.1/error"]
    assert d.idiomas == {"en": 3, "es": 1}
    assert (d.acceso_abierto, d.con_acceso_conocido) == (2, 3)  # W4 no informa el acceso
    assert d.proporcion_acceso_abierto == pytest.approx(2 / 3)
    assert d.paises == {"US": 2, "ES": 1}
    resumen = d.a_dict()
    assert resumen["proporcion_por_idioma"] == {"en": 0.75, "es": 0.25}
    assert resumen["sin_pais"] == 1 and resumen["sin_idioma"] == 0
    assert [o["numero"] for o in resumen["por_referencia"]] == [1, 2, 3, 4]


def test_resumen_legible(openalex_simulado):
    assert describir(calcular_diversidad(TRABAJO, cliente=None)) == [
        "Diversidad de las fuentes (OpenAlex): 6 referencias encontradas, 4 con registro en OpenAlex.",
        "  Idioma: inglés 3 (75,0 %), español 1 (25,0 %).",
        "  Acceso abierto: 2 de 3 (66,7 %).",
        "  País de la institución del primer autor: Estados Unidos 2 (66,7 %), España 1 (33,3 %); "
        "sin dato 1.",
    ]


def test_agrupa_los_paises_que_no_caben_en_el_resumen(monkeypatch):
    paises = ["US", "US", "GB", "ES", "CL", "BR", "MX", "AR"]
    obras = {f"10.1/{i}": obra(f"W{i}", "en", False, p) for i, p in enumerate(paises)}
    monkeypatch.setattr(openalex, "obtener_obra", lambda cliente, doi="", identificador="": obras[doi])
    d = calcular_diversidad([encontrada("crossref", doi) for doi in obras], cliente=None)
    linea = describir(d)[-1]
    assert linea.startswith("  País de la institución del primer autor: Estados Unidos 2 (25,0 %),")
    assert linea.endswith("otros 2 (25,0 %).")


def test_sin_registros_no_hay_diversidad(openalex_simulado):
    d = calcular_diversidad([TRABAJO[4]], cliente=None)
    assert describir(d)[1] == "  Sin registros en OpenAlex: la diversidad no se puede calcular."
    assert d.proporcion_acceso_abierto is None


def test_obtener_obra_por_doi_o_por_id(crear_cliente):
    cliente, sesion = crear_cliente([("doi.org/10.1/a", 200, {"id": "W1"}),
                                     ("works/W9", 200, {"id": "W9"})])
    assert openalex.obtener_obra(cliente, doi="10.1/a") == {"id": "W1"}
    assert openalex.obtener_obra(cliente, identificador="https://openalex.org/W9") == {"id": "W9"}
    assert openalex.obtener_obra(cliente) is None
    assert sesion.llamadas[1].startswith("https://api.openalex.org/works/W9 ")


def test_verificar_cli_muestra_y_guarda_la_diversidad(tmp_path, monkeypatch, capsys,
                                                       openalex_simulado):
    class VerificadorSimulado:
        def __init__(self, cliente=None):
            self.pendientes = list(TRABAJO)

        def verificar(self, ref):
            return self.pendientes.pop(0)

    monkeypatch.setattr(config, "CARPETA_REGISTROS", tmp_path / "registros")
    monkeypatch.setattr(verificar_cli, "Verificador", VerificadorSimulado)
    monkeypatch.setattr(verificar_cli, "ClienteHTTP", lambda: None)
    archivo = tmp_path / "referencias.json"
    archivo.write_text(json.dumps([{"texto_original": f"Ref {i}"} for i in range(1, 9)]),
                       encoding="utf-8")
    assert verificar_cli.main([str(archivo)]) == 0
    assert "  Acceso abierto: 2 de 3 (66,7 %)." in capsys.readouterr().out
    datos = json.loads((tmp_path / "registros" / "resultados_verificacion.json").read_text("utf-8"))
    assert datos["diversidad_fuentes"]["paises"] == {"US": 2, "ES": 1}
