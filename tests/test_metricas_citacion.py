"""Fiabilidad de la citación (RF-12): tasas de referencias no encontradas y con metadatos incorrectos."""

import json

import pytest

from evaluador import config, verificar_cli
from evaluador.metricas.citacion import calcular_fiabilidad, describir, porcentaje
from evaluador.modelos import Estado, Referencia, ResultadoVerificacion
from evaluador.servicios import openalex


def resultado(estado, campos=(), alertas=()):
    return ResultadoVerificacion(Referencia("..."), estado, campos_distintos=list(campos),
                                 alertas=list(alertas))


# Un trabajo con las cinco clases de resultado.
TRABAJO = [
    resultado(Estado.CORRECTA),
    resultado(Estado.CORRECTA, alertas=["titulo_parcial"]),
    resultado(Estado.METADATOS_INCORRECTOS, campos=["anio"]),
    resultado(Estado.METADATOS_INCORRECTOS, campos=["doi"], alertas=["doi_de_otra_obra"]),
    resultado(Estado.NO_ENCONTRADA),
    resultado(Estado.DATOS_INSUFICIENTES),
    resultado(Estado.NO_VERIFICADA_ERROR),
]


def test_las_tasas_se_calculan_sobre_las_referencias_verificadas():
    m = calcular_fiabilidad(TRABAJO)
    assert (m.total, m.verificadas) == (7, 5)
    assert (m.correctas, m.metadatos_incorrectos, m.no_encontradas) == (2, 2, 1)
    assert (m.datos_insuficientes, m.no_verificadas_error) == (1, 1)
    assert m.tasa_no_encontradas == pytest.approx(1 / 5)
    assert m.tasa_metadatos_incorrectos == pytest.approx(2 / 5)
    assert m.campos_distintos == {"anio": 1, "doi": 1}
    assert m.alertas == {"doi_de_otra_obra": 1, "titulo_parcial": 1}
    assert m.por_revisar == [3, 4, 5, 6, 7]


def test_un_error_de_conexion_no_cambia_las_tasas():
    sin_errores = calcular_fiabilidad(TRABAJO[:6])
    con_mas_errores = calcular_fiabilidad(TRABAJO + [resultado(Estado.NO_VERIFICADA_ERROR)] * 3)
    assert sin_errores.tasa_no_encontradas == con_mas_errores.tasa_no_encontradas
    assert sin_errores.tasa_metadatos_incorrectos == con_mas_errores.tasa_metadatos_incorrectos


def test_sin_referencias_verificadas_no_hay_tasas():
    m = calcular_fiabilidad([resultado(Estado.DATOS_INSUFICIENTES)] * 2)
    assert m.verificadas == 0 and m.tasa_no_encontradas is None
    assert m.tasa_metadatos_incorrectos is None
    assert "las tasas no se pueden calcular" in describir(m)[1]
    assert calcular_fiabilidad([]).a_dict()["tasa_no_encontradas"] is None


def test_admite_los_resultados_guardados_en_json():
    guardados = json.loads(json.dumps([r.a_dict() for r in TRABAJO]))
    assert calcular_fiabilidad(guardados) == calcular_fiabilidad(TRABAJO)


def test_resumen_legible():
    lineas = describir(calcular_fiabilidad(TRABAJO))
    assert lineas == [
        "Fiabilidad de la citación: 7 referencias, 5 verificadas.",
        "  No encontradas: 1 de 5 (20,0 %).",
        "  Con metadatos incorrectos: 2 de 5 (40,0 %); difiere: año 1, DOI 1.",
        "  Correctas: 2 de 5.",
        "  Aparte, sin entrar en las tasas: datos insuficientes 1, no verificadas por error 1.",
        "  Alertas: doi_de_otra_obra 1, titulo_parcial 1.",
        "  Referencias que revisar: 03, 04, 05, 06, 07.",
    ]
    assert porcentaje(2 / 17) == "11,8 %"


# ------------------------------------------------------------- comando verificar_cli
class VerificadorSimulado:
    """Devuelve los resultados de TRABAJO en orden, sin consultar ninguna API."""

    def __init__(self, cliente=None):
        self.pendientes = list(TRABAJO)

    def verificar(self, ref):
        return self.pendientes.pop(0)


def test_verificar_cli_muestra_y_guarda_la_fiabilidad(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "CARPETA_REGISTROS", tmp_path / "registros")
    monkeypatch.setattr(verificar_cli, "Verificador", VerificadorSimulado)
    monkeypatch.setattr(verificar_cli, "ClienteHTTP", lambda: None)
    monkeypatch.setattr(openalex, "obtener_obra", lambda cliente, doi="", identificador="": None)
    archivo = tmp_path / "referencias.json"
    archivo.write_text(json.dumps([{"_numero": i, "texto_original": f"Ref {i}"}
                                   for i in range(1, 8)]), encoding="utf-8")
    assert verificar_cli.main([str(archivo)]) == 0
    salida = capsys.readouterr().out
    assert "[07] NO VERIFICADA POR ERROR" in salida
    assert "  No encontradas: 1 de 5 (20,0 %)." in salida
    datos = json.loads((tmp_path / "registros" / "resultados_verificacion.json").read_text("utf-8"))
    assert datos["archivo"] == str(archivo) and len(datos["resultados"]) == 7
    assert datos["fiabilidad_citacion"]["tasa_no_encontradas"] == pytest.approx(0.2)
    assert datos["fiabilidad_citacion"]["por_revisar"] == [3, 4, 5, 6, 7]


def test_verificar_cli_avisa_si_el_archivo_no_sirve(tmp_path, capsys):
    assert verificar_cli.main([str(tmp_path / "no_existe.json")]) == 1
    assert "No existe el archivo" in capsys.readouterr().out
    roto = tmp_path / "roto.json"
    roto.write_text('{"no": "es una lista"}', encoding="utf-8")
    assert verificar_cli.main([str(roto)]) == 1
    assert "no tiene el formato de una lista de referencias" in capsys.readouterr().out
