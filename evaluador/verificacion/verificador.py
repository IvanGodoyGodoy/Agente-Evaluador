"""Módulo 2: verificación de referencias (RF-04, RF-05, RF-06).

Estrategia:
  1. Si la referencia trae DOI, se consulta en CrossRef (y en OpenAlex si CrossRef no la tiene).
  2. Si no trae DOI, o el DOI no existe, se busca por título en OpenAlex y Semantic Scholar.
  3. Se elige el registro con el título más parecido y se comparan los metadatos.
  4. Resultado: correcta / con metadatos incorrectos / no encontrada / no verificada por error.
"""

from evaluador import config
from evaluador.modelos import Estado, Referencia, RegistroBibliografico, ResultadoVerificacion
from evaluador.servicios import crossref, openalex, semantic_scholar
from evaluador.servicios.cliente_http import ClienteHTTP, ErrorServicio
from evaluador.verificacion.comparador import (campos_distintos, normalizar_doi,
                                               similitud_titulo)


class Verificador:
    def __init__(self, cliente: ClienteHTTP | None = None):
        self.cliente = cliente or ClienteHTTP()

    def verificar(self, ref: Referencia) -> ResultadoVerificacion:
        consultadas: list[str] = []
        errores: list[str] = []

        def consultar(nombre, funcion, *args):
            consultadas.append(nombre)
            try:
                return funcion(self.cliente, *args)
            except ErrorServicio as e:
                errores.append(str(e))
                return None

        # 1. Búsqueda por DOI.
        if ref.doi:
            doi = normalizar_doi(ref.doi)
            registro = (consultar("crossref", crossref.buscar_por_doi, doi)
                        or consultar("openalex (doi)", openalex.buscar_por_doi, doi))
            if registro:
                return self._clasificar(ref, registro, consultadas)

        # 2. Búsqueda por título.
        if ref.titulo:
            candidatos: list[RegistroBibliografico] = []
            candidatos += consultar("openalex (titulo)", openalex.buscar_por_titulo, ref.titulo) or []
            mejor = self._mejor_candidato(ref, candidatos)
            if not mejor:  # Semantic Scholar solo si OpenAlex no encontró nada
                candidatos += consultar("semantic_scholar", semantic_scholar.buscar_por_titulo,
                                        ref.titulo) or []
                mejor = self._mejor_candidato(ref, candidatos)
            if mejor:
                resultado = self._clasificar(ref, mejor, consultadas)
                if ref.doi and "doi" not in resultado.campos_distintos:
                    # El título existe, pero el DOI citado no llevó a ningún registro.
                    resultado.campos_distintos.append("doi")
                    resultado.estado = Estado.METADATOS_INCORRECTOS
                    resultado.detalle = "El DOI citado no existe; la obra se encontró por título."
                return resultado

        # 3. Sin resultados.
        if errores:
            return ResultadoVerificacion(ref, Estado.NO_VERIFICADA_ERROR,
                                         fuentes_consultadas=consultadas,
                                         detalle="; ".join(errores))
        return ResultadoVerificacion(ref, Estado.NO_ENCONTRADA, fuentes_consultadas=consultadas,
                                     detalle="No se encontró en ninguna fuente. Requiere revisión humana.")

    # ------------------------------------------------------------------ #
    @staticmethod
    def _mejor_candidato(ref: Referencia, candidatos: list[RegistroBibliografico]
                         ) -> RegistroBibliografico | None:
        if not candidatos:
            return None
        mejor = max(candidatos, key=lambda c: similitud_titulo(ref.titulo, c.titulo))
        if similitud_titulo(ref.titulo, mejor.titulo) >= config.UMBRAL_TITULO:
            return mejor
        return None

    @staticmethod
    def _clasificar(ref: Referencia, registro: RegistroBibliografico,
                    consultadas: list[str]) -> ResultadoVerificacion:
        distintos = campos_distintos(ref, registro)
        estado = Estado.METADATOS_INCORRECTOS if distintos else Estado.CORRECTA
        return ResultadoVerificacion(ref, estado, registro=registro, campos_distintos=distintos,
                                     fuentes_consultadas=list(consultadas))
