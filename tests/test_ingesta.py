"""Ingesta completa (RF-01 a RF-03): Word, PDF y texto, pregunta, búsqueda y comando."""

import json
from pathlib import Path

import pytest

from documentos import PREGUNTA, REFERENCIAS, crear_trabajo_docx
from evaluador import config, ingesta_cli
from evaluador.ingesta import ErrorLectura, ingresar_trabajo
from evaluador.ingesta.busqueda_reportada import extraer_busqueda
from evaluador.ingesta.lectura import Parrafo, leer_documento
from evaluador.ingesta.pregunta import anonimizar, candidatos, extraer_pregunta
from evaluador.modelos import Referencia
from evaluador.servicios.llm import ErrorLLM, RespuestaLLM, UsoLLM

PDF = Path(__file__).parent / "datos" / "trabajo_ejemplo.pdf"
TITULOS = ["A mobile-based mindfulness intervention for reducing academic stress in medical students",
           "The efficacy of a brief app-based mindfulness intervention on psychosocial outcomes in "
           "healthy adults: A pilot randomised controlled trial"]


@pytest.fixture
def docx(tmp_path):
    ruta = tmp_path / "trabajo.docx"
    crear_trabajo_docx(ruta)
    return ruta


# ------------------------------------------------------------- Word y PDF
@pytest.mark.parametrize("formato", ["docx", "pdf"])
def test_extrae_lo_mismo_del_word_y_de_su_pdf(formato, docx):
    trabajo = ingresar_trabajo(docx if formato == "docx" else PDF)
    assert trabajo.formato == formato
    assert trabajo.pregunta == PREGUNTA and trabajo.pregunta_metodo == "reglas"
    assert len(trabajo.referencias) == len(REFERENCIAS) and set(trabajo.estilos) == {"apa"}
    assert [r.titulo for r in trabajo.referencias[:2]] == TITULOS
    # El DOI cortado al final de una línea del PDF se recupera entero.
    assert trabajo.referencias[1].doi == "10.1371/journal.pone.0209482"
    assert trabajo.referencias[4].doi == "" and trabajo.referencias[4].anio == 2022
    assert all(r.texto_original for r in trabajo.referencias)
    b = trabajo.busqueda
    assert b.bases_de_datos == ["PubMed", "Scopus", "Web of Science", "SciELO"]
    assert "15 de marzo de 2024" in b.fechas and "entre 2015 y 2023" in b.fechas
    assert len(b.ecuaciones) == 1 and "AND" in b.ecuaciones[0]
    assert b.criterios_inclusion and b.criterios_exclusion and b.menciona_prisma
    assert trabajo.advertencias == []


def test_el_word_incluye_las_tablas_y_omite_el_indice_y_los_anexos(docx):
    documento = leer_documento(docx)
    assert any(p.en_tabla and "AND" in p.texto for p in documento.parrafos)
    assert any(p.titulo and p.texto == "Referencias" for p in documento.parrafos)
    trabajo = ingresar_trabajo(docx)
    assert not any("Anexo" in r.texto_original for r in trabajo.referencias)


def test_respuesta_de_una_herramienta_de_ia_en_markdown(tmp_path):
    ruta = tmp_path / "respuesta.md"
    ruta.write_text("Claro, aquí tienes una síntesis.\n\n## Referencias\n\n"
                    "1. Smith, A. B., & Johnson, C. (2021). Mindfulness apps and academic "
                    "performance. *Journal of Digital Wellbeing*, 12(3), 45-67. "
                    "https://doi.org/10.1234/jdw.2021.0457\n"
                    "2. García, L. (2020). Meditación digital y ansiedad en estudiantes chilenos. "
                    "*Revista de Psicología*, 8(2), 112-130.\n", encoding="utf-8")
    trabajo = ingresar_trabajo(ruta, pregunta="¿Efecto del mindfulness?")
    assert trabajo.formato == "texto" and trabajo.pregunta_metodo == "indicada"
    assert [r.titulo for r in trabajo.referencias] == [
        "Mindfulness apps and academic performance",
        "Meditación digital y ansiedad en estudiantes chilenos"]


def test_errores_de_lectura(tmp_path):
    with pytest.raises(ErrorLectura, match="formato no admitido"):
        ingresar_trabajo(tmp_path / "trabajo.odt")
    vacio = tmp_path / "vacio.txt"
    vacio.write_text("   \n", encoding="utf-8")
    with pytest.raises(ErrorLectura, match="no tiene texto"):
        ingresar_trabajo(vacio)
    with pytest.raises(ErrorLectura, match="no existe"):
        ingresar_trabajo(tmp_path / "no_existe.pdf")


# ------------------------------------------------------------- pregunta de investigación
class LLMPregunta:
    """LLM simulado para la etapa de la pregunta: guarda lo que recibe."""

    def __init__(self, respuesta=None, error=None):
        self.respuesta, self.error, self.mensajes = respuesta, error, []

    def descripcion(self):
        return {"modelo": "simulado"}

    def completar_json(self, mensajes, validar=None, etiqueta=None):
        self.mensajes.append(mensajes)
        if self.error:
            raise self.error
        datos = validar(self.respuesta) if validar else self.respuesta
        return datos, RespuestaLLM(texto=json.dumps(self.respuesta), uso=UsoLLM(llamadas=1))


PARRAFOS_SIN_PREGUNTA = [
    Parrafo("Autores: Juan Pérez Soto. Correo: juan.perez@ejemplo.cl, RUT 12.345.678-9"),
    Parrafo("Introducción", titulo=True),
    Parrafo("El objetivo general de esta revisión es evaluar el efecto del mindfulness móvil en el "
            "estrés de estudiantes universitarios. Contacto: juan.perez@ejemplo.cl"),
    Parrafo("Los resultados se discuten más adelante."),
]


def test_sin_llm_no_se_envia_nada_y_se_avisa():
    resultado = extraer_pregunta(PARRAFOS_SIN_PREGUNTA, llm=None)
    assert resultado.metodo == "no encontrada" and "autorizar el uso del LLM" in resultado.advertencia


def test_al_llm_solo_van_los_fragmentos_candidatos_anonimizados():
    llm = LLMPregunta({"pregunta": "¿Cuál es el efecto del mindfulness móvil en el estrés de "
                                   "estudiantes universitarios?", "explicita": False, "fragmento": 1})
    resultado = extraer_pregunta(PARRAFOS_SIN_PREGUNTA, llm=llm)
    assert resultado.metodo == "llm" and resultado.explicita is False
    assert "conviene revisarla" in resultado.advertencia
    enviado = llm.mensajes[0][1]["content"]
    assert "El objetivo general" in enviado and "[CORREO]" in enviado
    assert "juan.perez" not in enviado and "Juan Pérez" not in enviado
    assert "Los resultados se discuten" not in enviado  # no es candidato: no se envía


def test_si_el_llm_dice_que_la_copio_pero_no_esta_en_el_texto_se_corrige():
    llm = LLMPregunta({"pregunta": "¿Mejora el yoga el sueño de los adultos mayores?",
                       "explicita": True, "fragmento": 1})
    resultado = extraer_pregunta(PARRAFOS_SIN_PREGUNTA, llm=llm)
    assert resultado.explicita is False and "no se encontró textual" in resultado.advertencia


def test_si_el_llm_falla_la_pregunta_queda_pendiente():
    resultado = extraer_pregunta(PARRAFOS_SIN_PREGUNTA, llm=LLMPregunta(error=ErrorLLM("HTTP 503")))
    assert resultado.metodo == "no encontrada" and "HTTP 503" in resultado.advertencia


def test_las_reglas_encuentran_la_pregunta_sin_llamar_al_llm():
    parrafos = [Parrafo("La pregunta de investigación que guía esta revisión es la siguiente: "
                        "¿Qué efecto tiene la gamificación en la motivación escolar?")]
    llm = LLMPregunta({"pregunta": "no debería usarse"})
    resultado = extraer_pregunta(parrafos, llm=llm)
    assert resultado.pregunta == "¿Qué efecto tiene la gamificación en la motivación escolar?"
    assert resultado.metodo == "reglas" and llm.mensajes == []


def test_anonimiza_correos_rut_telefonos_y_nombres():
    texto = anonimizar("Estudiante: Ana Rojas. Correo ana.rojas@uni.cl, RUT 9.876.543-K, "
                       "fono +56 9 8765 4321.")
    assert texto == "Estudiante: [NOMBRE]. Correo [CORREO], RUT [RUT], fono [TELÉFONO]."


def test_candidatos_prefiere_los_parrafos_que_anuncian_la_pregunta():
    parrafos = [Parrafo(f"Párrafo de relleno número {i}.") for i in range(10)]
    parrafos[7] = Parrafo("Nuestra pregunta de investigación busca saber si el yoga reduce el estrés.")
    assert candidatos(parrafos) == [parrafos[7].texto]


# ------------------------------------------------------------- información de búsqueda
def test_busqueda_sin_titulo_de_metodo_usa_los_parrafos_que_hablan_de_la_busqueda():
    parrafos = [Parrafo("Introducción", titulo=True),
                Parrafo("Se buscó en ERIC y en Dialnet durante los últimos 10 años."),
                Parrafo("Eric Smith fue el autor del estudio original.")]
    b = extraer_busqueda(parrafos)
    assert not b.seccion_encontrada
    assert b.bases_de_datos == ["ERIC", "Dialnet"]  # «Eric» con minúsculas no es la base ERIC
    assert b.fechas == ["últimos 10 años"]


def test_el_encabezado_en_negrita_de_una_tabla_no_cierra_el_metodo():
    # En un PDF, la fila de encabezado de una tabla en negrita se lee como un título.
    parrafos = [Parrafo("2. Metodología", titulo=True),
                Parrafo("Se buscó en Scopus el 3 de mayo de 2024."),
                Parrafo("Fuente Ecuación utilizada", titulo=True),
                Parrafo('Scopus ("gamification" OR "gamified") AND students'),
                Parrafo("Participantes", titulo=True),
                Parrafo("Se incluyeron estudiantes de pregrado."),
                Parrafo("3. Resultados", titulo=True),
                Parrafo('Otra tabla con "a" OR "b" que ya no es del método.')]
    b = extraer_busqueda(parrafos)
    assert b.seccion_encontrada and b.bases_de_datos == ["Scopus"]
    assert len(b.ecuaciones) == 1 and "gamified" in b.ecuaciones[0]
    assert b.criterios_inclusion  # «se incluyeron», bajo el subtítulo «Participantes»


# ------------------------------------------------------------- comando ingesta_cli
def test_ingesta_cli_guarda_el_resultado_y_las_referencias_para_verificar(docx, tmp_path,
                                                                          monkeypatch, capsys):
    monkeypatch.setattr(config, "CARPETA_REGISTROS", tmp_path / "registros")
    assert ingesta_cli.main([str(docx)]) == 0
    salida = capsys.readouterr().out
    assert "Pregunta de investigación (encontrada con reglas)" in salida
    assert "Referencias: 6 (con DOI: 4, con título: 6, con año: 6). Estilos: APA 6" in salida
    assert "python -m evaluador.verificar_cli" in salida
    assert "Transparencia de la búsqueda (PRISMA-S): 5 de 9 ítems aplicables informados (55,6 %); 7 condicionales sin mención, fuera del cálculo." in salida
    carpeta = tmp_path / "registros" / "ingesta"
    [referencias] = carpeta.glob("*_referencias.json")
    datos = json.loads(referencias.read_text("utf-8"))
    # El mismo formato que lee verificar_cli: los campos con "_" son notas.
    leidas = [Referencia(**{k: v for k, v in r.items() if not k.startswith("_")}) for r in datos]
    assert leidas[0].titulo == TITULOS[0] and datos[0]["_estilo"] == "apa"
    [resultado] = [p for p in carpeta.glob("*.json") if not p.name.endswith("_referencias.json")]
    guardado = json.loads(resultado.read_text("utf-8"))
    assert guardado["pregunta"] == PREGUNTA
    assert guardado["transparencia_prisma_s"]["informados"] == 5
    assert guardado["transparencia_prisma_s"]["aplicables"] == 9
    assert len(guardado["transparencia_prisma_s"]["items"]) == 16


def test_ingesta_cli_informa_si_no_puede_leer_el_archivo(tmp_path, capsys):
    assert ingesta_cli.main([str(tmp_path / "trabajo.odt")]) == 1
    assert "formato no admitido" in capsys.readouterr().out
