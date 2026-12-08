"""Módulo 2: verificación de referencias (RF-04, RF-05, RF-06).

Estrategia:
  0. Si la referencia no trae título ni DOI, no se puede verificar: datos insuficientes.
  1. Si trae DOI, se consulta en CrossRef; si no está, en DataCite (DOI de repositorios
     y preprints) y, por último, en OpenAlex.
     Si el DOI lleva a otra obra (no coinciden ni el título ni el primer autor),
     se busca además el título citado.
  2. Si no trae DOI, o el DOI no lleva a la obra citada, se busca por título en
     OpenAlex y Semantic Scholar.
  3. Se elige el registro con el título más parecido y se comparan los metadatos. Si varios
     registros tienen el título citado (duplicados), se prefiere el que menos difiere de la
     referencia. Si el título citado omite el subtítulo, se acepta solo si el primer autor y
     el año coinciden. Si en la búsqueda por título solo difiere el año, se consulta una
     segunda fuente antes de marcarlo como error, porque a veces el error es de la fuente.
  4. Resultado: correcta / con metadatos incorrectos / no encontrada /
     no verificada por error / datos insuficientes.
"""

from evaluador import config
from evaluador.modelos import Estado, Referencia, RegistroBibliografico, ResultadoVerificacion
from evaluador.servicios import crossref, datacite, openalex, semantic_scholar
from evaluador.servicios.cliente_http import ClienteHTTP, ErrorServicio
from evaluador.verificacion.comparador import (campos_distintos, coincidencia_titulo, comparar,
                                               corroboran_autor_y_anio, normalizar_doi,
                                               parece_otra_obra, similitud_titulo,
                                               titulo_principal)

# Alertas que acompañan al resultado, para que el módulo de reporte las destaque.
DOI_DE_OTRA_OBRA = "doi_de_otra_obra"    # el DOI citado existe, pero es de otra obra
DOI_NO_VERIFICADO = "doi_no_verificado"  # no se pudo comprobar el DOI por un error de conexión
ANIO_SEGUN_OTRA_FUENTE = "anio_segun_otra_fuente"  # una fuente informa otro año; otra confirma el citado


class Verificador:
    def __init__(self, cliente: ClienteHTTP | None = None):
        self.cliente = cliente or ClienteHTTP()

    def verificar(self, ref: Referencia) -> ResultadoVerificacion:
        # 0. Sin título ni DOI no hay con qué buscar.
        if not ref.doi and not ref.titulo:
            return ResultadoVerificacion(
                ref, Estado.DATOS_INSUFICIENTES,
                detalle="La referencia no tiene título ni DOI. Revisar si está incompleta "
                        "o si la ingesta la separó mal.")

        consultadas: list[str] = []
        errores: list[str] = []
        alertas: list[str] = []

        def consultar(nombre, funcion, *args):
            consultadas.append(nombre)
            try:
                return funcion(self.cliente, *args)
            except ErrorServicio as e:
                errores.append(str(e))
                return None

        # 1. Búsqueda por DOI.
        registro_doi = None
        error_en_doi = False
        if ref.doi:
            doi = normalizar_doi(ref.doi)
            errores_previos = len(errores)
            registro_doi = (consultar("crossref", crossref.buscar_por_doi, doi)
                            or consultar("datacite", datacite.buscar_por_doi, doi)
                            or consultar("openalex (doi)", openalex.buscar_por_doi, doi))
            error_en_doi = len(errores) > errores_previos
            if registro_doi and not parece_otra_obra(ref, registro_doi):
                return self._clasificar(ref, registro_doi, consultadas)
            if registro_doi:
                # El DOI existe, pero es de otra obra: se busca el título citado.
                alertas.append(DOI_DE_OTRA_OBRA)

        # 2. Búsqueda por título.
        error_en_titulo = False
        if ref.titulo:
            errores_previos = len(errores)
            candidatos: list[RegistroBibliografico] = []
            candidatos += consultar("openalex (titulo)", openalex.buscar_por_titulo, ref.titulo) or []
            mejor = self._mejor_candidato(ref, candidatos)
            if not mejor:  # Semantic Scholar solo si OpenAlex no encontró nada
                candidatos += consultar("semantic_scholar", semantic_scholar.buscar_por_titulo,
                                        ref.titulo) or []
                mejor = self._mejor_candidato(ref, candidatos)
            error_en_titulo = len(errores) > errores_previos
            if mejor:
                resultado = self._clasificar(ref, mejor, consultadas)
                if resultado.campos_distintos == ["anio"] and "semantic_scholar" not in consultadas:
                    # Solo difiere el año: puede ser un error de la fuente (OpenAlex registra
                    # algunos informes con el año en que se cargaron a un repositorio). Si una
                    # segunda fuente coincide en todo con la referencia, se acepta; si no, el
                    # detalle explica qué informó cada fuente, para la revisión humana.
                    errores_previos = len(errores)
                    otro = self._mejor_candidato(ref, consultar(
                        "semantic_scholar", semantic_scholar.buscar_por_titulo, ref.titulo) or [])
                    informa = f"{mejor.fuente} informa el año {mejor.anio}"
                    if otro and not campos_distintos(ref, otro):
                        resultado = self._clasificar(ref, otro, consultadas)
                        resultado.alertas.append(ANIO_SEGUN_OTRA_FUENTE)
                        resultado.detalle = (f"{informa}; {otro.fuente} confirma el año citado "
                                             f"({ref.anio}).")
                    else:
                        resultado.fuentes_consultadas = list(consultadas)
                        if len(errores) > errores_previos:
                            segunda = f"no se pudo consultar Semantic Scholar ({errores[-1]})"
                        elif otro:
                            segunda = (f"en {otro.fuente} difiere: "
                                       f"{', '.join(campos_distintos(ref, otro))}")
                        else:
                            segunda = "Semantic Scholar no tiene la obra"
                        resultado.detalle = (f"{informa} y {segunda}. El año citado ({ref.anio}) "
                                             "no se pudo confirmar en una segunda fuente; como el "
                                             "error puede ser de la fuente, requiere revisión humana.")
                resultado.alertas = alertas + resultado.alertas
                if ref.doi:
                    self._revisar_doi_citado(resultado, registro_doi, error_en_doi)
                return resultado

        # 3. No se encontró la obra citada.
        if error_en_titulo or (error_en_doi and registro_doi is None):
            # Alguna búsqueda falló: no se puede afirmar que la obra no exista.
            return ResultadoVerificacion(ref, Estado.NO_VERIFICADA_ERROR, registro=registro_doi,
                                         fuentes_consultadas=consultadas, alertas=alertas,
                                         detalle="; ".join(errores))
        if registro_doi:
            return ResultadoVerificacion(
                ref, Estado.NO_ENCONTRADA, registro=registro_doi,
                campos_distintos=campos_distintos(ref, registro_doi),
                fuentes_consultadas=consultadas, alertas=alertas,
                detalle="El DOI citado pertenece a otra obra y el título citado no se encontró "
                        "en ninguna fuente: posible referencia fabricada. Requiere revisión humana.")
        return ResultadoVerificacion(ref, Estado.NO_ENCONTRADA, fuentes_consultadas=consultadas,
                                     detalle="No se encontró en ninguna fuente. Requiere revisión humana.")

    # ------------------------------------------------------------------ #
    @staticmethod
    def _mejor_candidato(ref: Referencia, candidatos: list[RegistroBibliografico]
                         ) -> RegistroBibliografico | None:
        if not candidatos:
            return None
        completos = [c for c in candidatos
                     if similitud_titulo(ref.titulo, c.titulo) >= config.UMBRAL_TITULO]
        if completos:
            # Varios registros con el título citado (duplicados de la misma obra, o una versión
            # de congreso y otra de revista): se prefiere el que menos difiere de la referencia.
            return min(completos, key=lambda c: (len(campos_distintos(ref, c)),
                                                 -similitud_titulo(ref.titulo, c.titulo)))
        # Segunda opción: coincide solo el título principal (por ejemplo, se citó sin el
        # subtítulo). Se acepta únicamente si el primer autor y el año lo corroboran.
        parciales = [c for c in candidatos
                     if coincidencia_titulo(ref.titulo, c.titulo) == "parcial"
                     and corroboran_autor_y_anio(ref, c)]
        if parciales:
            principal = titulo_principal(ref.titulo)
            return max(parciales,
                       key=lambda c: similitud_titulo(principal, titulo_principal(c.titulo)))
        return None

    @staticmethod
    def _clasificar(ref: Referencia, registro: RegistroBibliografico,
                    consultadas: list[str]) -> ResultadoVerificacion:
        distintos, observaciones = comparar(ref, registro)
        estado = Estado.METADATOS_INCORRECTOS if distintos else Estado.CORRECTA
        return ResultadoVerificacion(ref, estado, registro=registro, campos_distintos=distintos,
                                     fuentes_consultadas=list(consultadas),
                                     alertas=observaciones)

    @staticmethod
    def _revisar_doi_citado(resultado: ResultadoVerificacion,
                            registro_doi: RegistroBibliografico | None,
                            error_en_doi: bool) -> None:
        """La obra se encontró por título y la referencia traía DOI: ¿qué pasó con el DOI?"""
        doi_citado = normalizar_doi(resultado.referencia.doi)
        doi_registro = normalizar_doi(resultado.registro.doi) if resultado.registro else ""
        if doi_registro == doi_citado:
            return  # el registro encontrado confirma el DOI (por ejemplo, un DOI de arXiv)
        if registro_doi is not None:
            detalle = "El DOI citado pertenece a otra obra; la obra citada se encontró por título."
        elif doi_registro:
            detalle = "El DOI citado no coincide con el de la obra encontrada."
        elif error_en_doi:
            resultado.alertas.append(DOI_NO_VERIFICADO)
            resultado.detalle = ("No se pudo comprobar el DOI por un error de conexión; "
                                 "la obra se encontró por título.")
            return
        else:
            detalle = "El DOI citado no existe; la obra se encontró por título."
        if "doi" not in resultado.campos_distintos:
            resultado.campos_distintos.append("doi")
        resultado.estado = Estado.METADATOS_INCORRECTOS
        resultado.detalle = detalle
