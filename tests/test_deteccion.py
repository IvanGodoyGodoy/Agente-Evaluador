"""Desempeño de la detección (RF-17): precisión, recall y F1 contra una anotación manual."""

import csv
import dataclasses
import json
from pathlib import Path

import pytest
from test_extremo_a_extremo import CLAVE, CROSSREF, SOLO_OPENALEX
from trabajo_gamificacion import REFERENCIAS

from evaluador import config, deteccion_cli, evaluar_cli
from evaluador.metricas.deteccion import (FUERA, Anotacion, ErrorDeteccion, ReferenciaReportada,
                                          ReporteLeido, clasificar, clave_trabajo, comparar,
                                          describir, leer_anotacion, leer_reporte, leer_reportes)
from evaluador.modelos import Estado
from evaluador.servicios import crossref, datacite, openalex, semantic_scholar

ANOTACION_PRUEBA = Path(__file__).parent.parent / "ejemplos" / "anotacion_trabajo_prueba.csv"
DOCX = Path(__file__).parent / "datos" / "trabajo_prueba_gamificacion.docx"
CORRECTA = ("correcta", [], [])


def reporte_json(resultados, archivo="trabajo_prueba_gamificacion.docx",
                 generado="2026-12-17T21:40:02", textos=None) -> dict:
    """Un reporte con la estructura que guarda evaluar_cli, con lo que usa la detección."""
    textos = textos or [""] * len(resultados)
    return {"esquema": "reporte-evaluador/2", "generado": generado,
            "trabajo": {"archivo": archivo, "formato": "docx"},
            "referencias": [{"numero": n, "texto": texto, "estado": estado, "difiere": difiere,
                             "alertas": alertas}
                            for n, ((estado, difiere, alertas), texto)
                            in enumerate(zip(resultados, textos), start=1)]}


def guardar(ruta: Path, datos: dict) -> Path:
    ruta.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    return ruta


def anotar(*filas, trabajo="t.docx") -> list[Anotacion]:
    """Anotaciones numeradas desde 1: (anotacion, campos) por referencia."""
    return [Anotacion(trabajo, n, anotacion, list(campos))
            for n, (anotacion, campos) in enumerate(filas, start=1)]


def reportar(*resultados, archivo="t.docx", generado="2026-12-01T10:00:00",
             textos=None) -> ReporteLeido:
    """Un reporte ya leído: (estado, campos que difieren) por referencia."""
    textos = textos or [""] * len(resultados)
    referencias = [ReferenciaReportada(n, Estado(estado), list(difiere), texto)
                   for n, ((estado, difiere), texto) in enumerate(zip(resultados, textos), start=1)]
    return ReporteLeido(archivo, generado, referencias, "x.json")


@pytest.mark.parametrize("anotacion, resultado, inconclusas, clase", [
    ("inexistente", Estado.NO_ENCONTRADA, "excluir", "VP"),
    ("metadatos", Estado.NO_ENCONTRADA, "excluir", "VP"),     # señalada, aunque con otro tipo
    ("correcta", Estado.METADATOS_INCORRECTOS, "excluir", "FP"),
    ("inexistente", Estado.CORRECTA, "excluir", "FN"),
    ("correcta", Estado.CORRECTA, "excluir", "VN"),
    ("incompleta", Estado.NO_ENCONTRADA, "excluir", FUERA),
    ("inexistente", Estado.DATOS_INSUFICIENTES, "excluir", FUERA),
    ("inexistente", Estado.DATOS_INSUFICIENTES, "negativas", "FN"),
    ("correcta", Estado.NO_VERIFICADA_ERROR, "negativas", "VN"),
    ("incompleta", Estado.DATOS_INSUFICIENTES, "negativas", FUERA),
])
def test_clase_de_cada_referencia(anotacion, resultado, inconclusas, clase):
    assert clasificar(anotacion, resultado, inconclusas)[0] == clase


# Once referencias con todos los casos: la clase esperada va en el comentario.
ANOTADAS = anotar(("inexistente", ()), ("inexistente", ()), ("metadatos", ["anio"]),
                  ("metadatos", ["autores"]), ("correcta", ()), ("correcta", ()),
                  ("correcta", ()), ("inexistente", ()), ("correcta", ()),
                  ("incompleta", ()), ("inexistente", ()))
REPORTE = reportar((Estado.NO_ENCONTRADA.value, ()),               # 1  VP
                   (Estado.CORRECTA.value, ()),                    # 2  FN
                   (Estado.METADATOS_INCORRECTOS.value, ["anio"]), # 3  VP, campo indicado
                   (Estado.METADATOS_INCORRECTOS.value, ["doi"]),  # 4  VP, otro campo
                   (Estado.NO_ENCONTRADA.value, ()),               # 5  FP
                   (Estado.CORRECTA.value, ()),                    # 6  VN
                   (Estado.CORRECTA.value, ()),                    # 7  VN
                   (Estado.METADATOS_INCORRECTOS.value, ["titulo"]),  # 8  VP, no en su tipo
                   (Estado.DATOS_INSUFICIENTES.value, ()),         # 9  fuera
                   (Estado.DATOS_INSUFICIENTES.value, ()),         # 10 fuera (incompleta)
                   (Estado.NO_VERIFICADA_ERROR.value, ()))         # 11 fuera


def test_precision_recall_y_f1_en_total_y_por_tipo():
    d = comparar(ANOTADAS, [REPORTE])
    t = d.total
    assert (t.vp, t.fp, t.fn, t.vn) == (4, 1, 1, 2)
    assert t.precision == pytest.approx(4 / 5) and t.recall == pytest.approx(4 / 5)
    assert t.f1 == pytest.approx(0.8)
    inexistentes, metadatos = d.por_tipo["inexistente"], d.por_tipo["metadatos"]
    assert (inexistentes.vp, inexistentes.fp, inexistentes.fn) == (1, 1, 2)
    assert inexistentes.precision == pytest.approx(1 / 2)
    assert inexistentes.recall == pytest.approx(1 / 3)
    assert (metadatos.vp, metadatos.fp, metadatos.fn) == (2, 1, 0)
    assert metadatos.f1 == pytest.approx(0.8)
    assert d.campos == (1, 2)
    assert d.fuera == {"resultado no concluyente: datos insuficientes": 1,
                       "anotada como incompleta": 1,
                       "resultado no concluyente: no verificada por error": 1}
    assert d.matriz["inexistente"] == {"correcta": 1, "con metadatos incorrectos": 1,
                                       "no encontrada": 1, "datos insuficientes": 0,
                                       "no verificada por error": 1}
    assert sum(sum(fila.values()) for fila in d.matriz.values()) == 11


def test_las_inconclusas_pueden_contarse_como_no_senaladas():
    d = comparar(ANOTADAS, [REPORTE], inconclusas="negativas")
    t = d.total
    assert (t.vp, t.fp, t.fn, t.vn) == (4, 1, 2, 3)  # la 11 pasa a FN y la 9 a VN
    assert t.recall == pytest.approx(4 / 6)
    assert d.fuera == {"anotada como incompleta": 1}
    assert "  Los resultados no concluyentes se contaron como no señalados." in describir(d)
    with pytest.raises(ValueError):
        comparar(ANOTADAS, [REPORTE], inconclusas="positivas")


def test_sin_referencias_con_problema_no_hay_valores():
    d = comparar(anotar(("correcta", ()), ("correcta", ())),
                 [reportar((Estado.CORRECTA.value, ()), (Estado.CORRECTA.value, ()))])
    assert d.total.precision is None and d.total.recall is None and d.total.f1 is None
    lineas = describir(d)
    assert "  Precisión: sin valor: el evaluador no señaló ninguna referencia." in lineas
    assert "  Recall:    sin valor: ninguna referencia anotada tiene un problema." in lineas


def test_el_trabajo_de_prueba_con_su_anotacion_de_ejemplo(tmp_path):
    ruta = guardar(tmp_path / "reporte.json", reporte_json(CLAVE, textos=REFERENCIAS))
    anotaciones, avisos = leer_anotacion(ANOTACION_PRUEBA)
    d = comparar(anotaciones, [leer_reporte(ruta)])
    assert avisos == [] and d.avisos == []
    t = d.total
    assert (t.vp, t.fp, t.fn, t.vn) == (5, 0, 0, 12)
    assert t.precision == t.recall == t.f1 == 1
    assert d.campos == (3, 3)
    assert d.fuera == {"anotada como incompleta": 1}  # la 18, sin título
    lineas = describir(d)
    assert lineas[0] == ("Desempeño de la detección (RF-17): 1 trabajo, 18 referencias "
                         "anotadas, 17 en el cálculo.")
    assert "  Precisión: 1,00 (5 de 5 señaladas tienen un problema)." in lineas
    assert "  Campo que difiere: el evaluador indicó el anotado en 3 de 3." in lineas


def test_lee_la_anotacion_guardada_desde_excel(tmp_path):
    ruta = tmp_path / "anotacion.csv"
    ruta.write_bytes("Trabajo,Número,Anotación,Campo\n"
                     "T1.docx,5.0,Metadatos incorrectos,\"año, Título\"\n"
                     "t1,6,Inventada,\n"
                     "t1,7,CORRECTA,doi\n\n".encode("cp1252"))
    anotaciones, avisos = leer_anotacion(ruta)
    assert [(a.trabajo, a.numero, a.anotacion, a.campos) for a in anotaciones] == [
        ("T1.docx", 5, "metadatos", ["anio", "titulo"]), ("t1", 6, "inexistente", []),
        ("t1", 7, "correcta", [])]
    assert avisos == ["anotacion.csv, fila 4: el campo solo se usa en las referencias con "
                      "metadatos incorrectos; se ignora"]


def test_la_anotacion_informa_todos_sus_errores(tmp_path):
    ruta = tmp_path / "anotacion.csv"
    ruta.write_text("trabajo;numero;anotacion;campo\n"
                    ";1;correcta;\n"
                    "t1;cinco;correcta;\n"
                    "t1;2;dudosa;\n"
                    "t1;3;metadatos;editorial\n"
                    "t1;4;correcta;\n"
                    "t1.pdf;4;inexistente;\n", encoding="utf-8")
    with pytest.raises(ErrorDeteccion) as error:
        leer_anotacion(ruta)
    assert error.value.errores == [
        "anotacion.csv, fila 2: falta el trabajo",
        "anotacion.csv, fila 3: el número «cinco» no es un entero positivo",
        "anotacion.csv, fila 4: anotación «dudosa» desconocida (use correcta, inexistente, "
        "metadatos, incompleta)",
        "anotacion.csv, fila 5: campo «editorial» desconocido (use titulo, autores, anio, doi)",
        "anotacion.csv, fila 7: la referencia 4 de t1.pdf ya está anotada en la fila 6"]
    vacia = tmp_path / "vacia.csv"
    vacia.write_text("trabajo;numero;anotacion\n", encoding="utf-8")
    with pytest.raises(ErrorDeteccion, match="no tiene referencias anotadas"):
        leer_anotacion(vacia)


def test_clave_del_trabajo():
    assert clave_trabajo("C:\\Users\\ana\\Trabajos\\Trabajo_1.PDF") == "trabajo_1"
    assert clave_trabajo(" trabajo_1.docx ") == clave_trabajo("trabajo_1") == "trabajo_1"
    assert clave_trabajo("informe.v2.docx") == "informe.v2"


def test_usa_el_reporte_mas_reciente_de_cada_trabajo():
    viejo = reportar((Estado.CORRECTA.value, ()), archivo="t.pdf", generado="2026-12-01T10:00:00")
    nuevo = reportar((Estado.NO_ENCONTRADA.value, ()), archivo="t.docx",
                     generado="2026-12-02T09:00:00")
    d = comparar(anotar(("inexistente", ())), [nuevo, viejo])
    assert d.total.vp == 1
    assert d.avisos == ["t.docx tiene 2 reportes: se usa el más reciente (x.json)"]


def test_avisa_lo_que_no_entra_en_el_calculo():
    anotaciones = [Anotacion("t.docx", 1, "correcta", referencia="Buckley y Doyle (2016)"),
                   Anotacion("t.docx", 9, "correcta"), Anotacion("otro.docx", 1, "correcta")]
    reporte = reportar(("correcta", ()), ("correcta", ()), ("correcta", ()),
                       textos=["Hanus, M. D. y Fox, J. (2015). Assessing", "", ""])
    ajeno = reportar(archivo="ajeno.docx")
    d = comparar(anotaciones, [reporte, ajeno])
    assert len(d.casos) == 1
    assert d.avisos == [
        "t.docx, referencia 1: la anotación dice «Buckley y Doyle (2016)» y el reporte "
        "«Hanus, M. D. y Fox, J. (2015). Assessing»; revise la numeración",
        "t.docx: la referencia 9 no está en el reporte, que tiene 3; no entra en el cálculo",
        "t.docx: 2 referencias sin anotar (2, 3) no entran en el cálculo",
        "no hay un reporte de otro.docx: su referencia anotada no entra en el cálculo",
        "1 trabajo con reporte no tiene anotación y no entra en el cálculo"]


def test_lee_los_reportes_de_una_carpeta(tmp_path):
    guardar(tmp_path / "trabajo_20261217.json", reporte_json(CLAVE))
    guardar(tmp_path / "resultados_verificacion.json", {"archivo": "x", "resultados": []})
    (tmp_path / "roto.json").write_text("{", encoding="utf-8")
    reportes, avisos = leer_reportes([tmp_path])
    assert [r.archivo for r in reportes] == ["trabajo_prueba_gamificacion.docx"]
    assert len(reportes[0].referencias) == 18
    assert reportes[0].referencias[16].difiere == ["anio"]
    assert avisos[0] == "resultados_verificacion.json: no es un reporte de evaluar_cli; se omite"
    assert avisos[1].startswith("roto.json: no se pudo leer como JSON")
    with pytest.raises(ErrorDeteccion, match="No existe"):
        leer_reportes([tmp_path / "no_existe"])


@pytest.fixture
def fuentes_simuladas(monkeypatch):
    """Las fuentes de la verificación con los metadatos reales de cada obra, como en
    test_reporte.py, y un OpenAlex simulado para la diversidad."""
    por_doi = {r.doi: r for r in CROSSREF}
    en_openalex = [dataclasses.replace(r, fuente="openalex", anios_validos=[]) for r in CROSSREF]
    en_openalex += SOLO_OPENALEX
    obra = {"id": "https://openalex.org/W1", "language": "en",
            "open_access": {"is_oa": True, "oa_status": "gold"},
            "authorships": [{"author_position": "first", "countries": ["US"]}]}
    monkeypatch.setattr(crossref, "buscar_por_doi", lambda cliente, doi: por_doi.get(doi))
    monkeypatch.setattr(datacite, "buscar_por_doi", lambda cliente, doi: None)
    monkeypatch.setattr(openalex, "buscar_por_doi", lambda cliente, doi: None)
    monkeypatch.setattr(openalex, "buscar_por_titulo", lambda cliente, titulo, *a, **k: en_openalex)
    monkeypatch.setattr(semantic_scholar, "buscar_por_titulo", lambda cliente, titulo: [])
    monkeypatch.setattr(openalex, "obtener_obra", lambda cliente, doi="", identificador="": obra)


def test_deteccion_cli_con_el_reporte_de_evaluar_cli(tmp_path, monkeypatch, capsys,
                                                     fuentes_simuladas):
    monkeypatch.setattr(config, "CARPETA_REGISTROS", tmp_path / "registros")
    monkeypatch.setattr(evaluar_cli, "ClienteHTTP", lambda: object())
    assert evaluar_cli.main([str(DOCX)]) == 0
    capsys.readouterr()
    reportes = tmp_path / "registros" / "reportes"
    assert deteccion_cli.main([str(ANOTACION_PRUEBA), str(reportes)]) == 0
    salida = capsys.readouterr().out
    assert "Aviso" not in salida
    assert "  Precisión: 1,00 (5 de 5 señaladas tienen un problema)." in salida
    assert "  Recall:    1,00 (5 de 5 con un problema fueron señaladas)." in salida
    assert "  Fuera del cálculo: anotada como incompleta 1." in salida
    [carpeta] = (tmp_path / "registros" / "deteccion").iterdir()
    resumen = json.loads((carpeta / "resumen.json").read_text("utf-8"))
    assert resumen["anotacion"] == "anotacion_trabajo_prueba.csv"
    assert resumen["total"] == {"vp": 5, "fp": 0, "fn": 0, "vn": 12, "precision": 1.0,
                                "recall": 1.0, "f1": 1.0}
    assert resumen["reportes"][0].startswith("trabajo_prueba_gamificacion_")
    with open(carpeta / "por_referencia.csv", encoding="utf-8-sig", newline="") as f:
        filas = list(csv.DictReader(f, delimiter=";"))
    assert len(filas) == 18
    assert filas[16] == {"trabajo": "trabajo_prueba_gamificacion.docx", "numero": "17",
                              "anotacion": "metadatos",
                              "resultado_evaluador": "con metadatos incorrectos", "clase": "VP",
                              "motivo": "", "campos_anotados": "anio", "campos_evaluador": "anio",
                              "campo_identificado": "sí"}
    with open(carpeta / "por_trabajo.csv", encoding="utf-8-sig", newline="") as f:
        [trabajo] = list(csv.DictReader(f, delimiter=";"))
    assert (trabajo["anotadas"], trabajo["en_calculo"], trabajo["f1"]) == ("18", "17", "1,0000")


def test_deteccion_cli_informa_los_errores(tmp_path, capsys):
    assert deteccion_cli.main([str(tmp_path / "no_existe.csv"), str(tmp_path)]) == 1
    assert "No existe el archivo" in capsys.readouterr().out
    assert deteccion_cli.main([str(ANOTACION_PRUEBA), str(tmp_path)]) == 1
    salida = capsys.readouterr().out
    assert "la carpeta" in salida and "no tiene archivos JSON" in salida
    assert "No se encontró ningún reporte de evaluar_cli" in salida
    otro = guardar(tmp_path / "otro.json", reporte_json([CORRECTA], archivo="otro.docx"))
    assert deteccion_cli.main([str(ANOTACION_PRUEBA), str(otro)]) == 1
    assert "Ninguna referencia anotada corresponde a los reportes" in capsys.readouterr().out
