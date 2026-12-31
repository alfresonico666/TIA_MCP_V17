"""Escritura de programa con red de seguridad: validar → respaldar → importar → compilar → (restaurar).

Flujo común para KOP (JSON), SCL (fuente) y XML (SimaticML): si la compilación falla y el
bloque ya existía, se restaura la versión anterior y se devuelven los errores para corregir.
"""
from __future__ import annotations

import contextlib
import re
import uuid
from collections.abc import Callable
from pathlib import Path

from ..errores import EntradaInvalida
from ..scl.verificacion import verificar
from ..simaticml import ob
from ..simaticml.kop.desde_json import bloque_desde_json
from ..simaticml.kop.fup import documento_fup
from ..simaticml.kop.generador import NS_FLGNET_V17, NS_INTERFAZ_V17, documento
from ..simaticml.lector import leer_bloque
from ..simaticml.validador_xsd import ValidadorXsd
from . import atributos, bloques, vigilar
from .compilacion import compilar
from .proyecto import cultura_edicion
from .sesion import SesionTia, ruta_proyecto
from .tags import recorrer_tablas

_NS_INTERFAZ = re.compile(r'xmlns="(http://www\.siemens\.com/automation/Openness/SW/Interface/v\d+)"')
_NOMBRE_EN_XML = re.compile(r"<Name>([^<]+)</Name>")
_EXTENSIONES = {"TYPE": ".udt", "DATA_BLOCK": ".db"}


class Programador:
    def __init__(self, sesion: SesionTia) -> None:
        self._sesion = sesion
        self._validador = ValidadorXsd(sesion.config.dir_esquemas)
        self._ns_interfaz: dict[str, str] = {}
        self.sobrescribir_sin_leer = False      # permiso para una llamada: reemplazar un bloque ajeno sin leerlo

    # ------------------------------------------------------------------ KOP y FUP
    def crear_kop(self, plc, especificacion: dict, carpeta: str | None = None, compilar_despues: bool = True,
                  restaurar_si_falla: bool = True) -> str:
        return self._crear_grafico(documento, plc, especificacion, carpeta, compilar_despues, restaurar_si_falla)

    def crear_fup(self, plc, especificacion: dict, carpeta: str | None = None, compilar_despues: bool = True,
                  restaurar_si_falla: bool = True) -> str:
        """Misma especificación que `crear_kop`; el bloque se genera en FUP (cajas AND/OR en vez de contactos)."""
        return self._crear_grafico(documento_fup, plc, especificacion, carpeta, compilar_despues, restaurar_si_falla)

    def _crear_grafico(self, generar: Callable[..., str], plc, especificacion: dict, carpeta: str | None,
                       compilar_despues: bool, restaurar_si_falla: bool) -> str:
        datos = dict(especificacion)
        tipo = str(datos.get("tipo", "")).upper()
        existente = bloques.buscar_o_nada(plc, str(datos.get("nombre", "")))
        ciclo_anterior = bloques.datos_ob(existente)[1:] if existente is not None and tipo == "OB" else (None, None)
        if "numero" not in datos:
            datos["numero"] = (int(existente.Number) if existente is not None
                               else self._numero_libre(plc, tipo, str(datos.get("tipo_ob", "ProgramCycle"))))
        definicion = bloque_desde_json(datos, lambda nombre: self._parametros_de(plc, nombre))
        _exigir_ciclica(definicion.tipo_ob if tipo == "OB" else None, datos)
        xml = generar(definicion, cultura_edicion(self._sesion.proyecto), self._namespace_interfaz(plc),
                      NS_FLGNET_V17, self._constantes_globales(plc))
        errores = self._validador.errores(xml)
        if errores:
            raise EntradaInvalida("El XML generado no cumple el esquema de TIA V17:\n" + "\n".join(errores))
        informe = self._importar(plc, [definicion.nombre], lambda archivo: bloques.importar_xml(
            self._sesion, plc, archivo, carpeta), xml, ".xml", compilar_despues, restaurar_si_falla)
        if tipo != "OB":
            return informe
        nuevos = (None, None) if "RESTAURADO" in informe else (datos.get("tiempo_ciclo_ms"), datos.get("desfase_ms"))
        ciclo = self._fijar_ciclo(bloques.buscar(plc, definicion.nombre), *nuevos, conservar=ciclo_anterior)
        return f"{informe}\n{ciclo}" if ciclo else informe

    # ------------------------------------------------------------------ OB
    def crear_ob(self, plc, especificacion: dict, carpeta: str | None = None) -> str:
        """Crea un OB vacío en SCL de la clase pedida o, si ya existe, le ajusta el tiempo de ciclo.

        `especificacion`: {"nombre", "tipo_ob", "numero" (opcional), "tiempo_ciclo_ms", "desfase_ms"}. El código se
        pone después con `importar_scl` (mismo nombre): TIA conserva la clase, el número y el tiempo de ciclo.
        """
        try:
            nombre = str(especificacion["nombre"])
        except KeyError as e:
            raise EntradaInvalida("crear_ob necesita 'nombre' en la especificación.") from e
        existente = bloques.buscar_o_nada(plc, nombre)
        pedida = especificacion.get("tipo_ob")
        if existente is None:
            clase = ob.clase_ob(pedida or "ProgramCycle").clase
        elif not bloques.es_ob(existente):
            raise EntradaInvalida(f"'{nombre}' ya existe y no es un OB.")
        else:
            clase = bloques.datos_ob(existente)[0]
            if pedida and ob.clase_ob(pedida).clase != clase:
                raise EntradaInvalida(f"'{nombre}' ya existe como OB de clase {clase}: la clase no se cambia. "
                                      f"Bórralo (borrar_bloque) y créalo de nuevo como {pedida}.")
        _exigir_ciclica(clase, especificacion)
        hecho = "ya existía"
        if existente is None:
            numero = int(especificacion.get("numero") or self._numero_libre(plc, "OB", clase))
            archivo = self._escribir_temporal(ob.ob_vacio_scl(nombre, numero, clase, self._namespace_interfaz(plc)),
                                              ".xml")
            try:
                bloques.importar_xml(self._sesion, plc, archivo, carpeta)
            finally:
                archivo.unlink(missing_ok=True)
            existente, hecho = bloques.buscar(plc, nombre), "creado vacío en SCL"
        ciclo = self._fijar_ciclo(existente, especificacion.get("tiempo_ciclo_ms"), especificacion.get("desfase_ms"))
        conocida = ob.CLASES_OB.get(clase or "")
        return "\n".join(filter(None, [
            f"{nombre}: OB{int(existente.Number)} de clase {clase}{f' ({conocida.uso})' if conocida else ''}, "
            f"{hecho}.", ciclo, "Para ponerle código SCL: importar_scl con ORGANIZATION_BLOCK del mismo nombre."]))

    def _fijar_ciclo(self, bloque, tiempo_ms=None, desfase_ms=None, conservar=(None, None)) -> str:
        """Tiempo de ciclo y desfase de un OB de alarma cíclica ('' si no hay nada que fijar).

        `conservar`: (ciclo, desfase) que tenía el OB antes de volver a importarlo, por si TIA lo deja con los de
        fábrica; se usan cuando no se pide un valor nuevo.
        """
        clase, ciclo_actual, desfase_actual = bloques.datos_ob(bloque)
        if clase != ob.CICLICA:
            return ""
        tiempo = conservar[0] if tiempo_ms is None else atributos.entero(tiempo_ms)
        desfase = conservar[1] if desfase_ms is None else atributos.entero(desfase_ms)
        if tiempo is None and desfase is None:
            return ""
        if tiempo is not None and tiempo != ciclo_actual:
            atributos.poner(self._sesion, bloque, "CyclicTime", tiempo)
        if desfase is not None and desfase != desfase_actual:
            atributos.poner(self._sesion, bloque, "PhaseOffset", desfase)
        _, ciclo, desfase_final = bloques.datos_ob(bloque)
        return f"{bloque.Name}: se ejecuta cada {ciclo} ms, desfase {desfase_final} ms."

    # ------------------------------------------------------------------ SCL
    def importar_scl(self, plc, codigo: str, carpeta: str | None = None, compilar_despues: bool = True,
                     restaurar_si_falla: bool = True) -> str:
        verificacion = verificar(codigo)
        if not verificacion.correcto:
            raise EntradaInvalida("El SCL tiene errores antes de importar:\n" + verificacion.resumen())
        nombres = [b.split(" ", 1)[1].strip('"') for b in verificacion.bloques]
        primera = verificacion.bloques[0].split(" ", 1)[0]
        informe = self._importar(plc, nombres, lambda archivo: bloques.importar_fuente(
            self._sesion, plc, archivo, carpeta), codigo, _EXTENSIONES.get(primera, ".scl"),
            compilar_despues, restaurar_si_falla)
        avisos = "\n".join(f"AVISO: {a}" for a in verificacion.advertencias)
        return f"{informe}\n{avisos}".strip()

    # ------------------------------------------------------------------ XML
    def importar_xml(self, plc, xml: str, carpeta: str | None = None, compilar_despues: bool = True,
                     restaurar_si_falla: bool = True) -> str:
        if "<FlgNet" in xml:
            errores = self._validador.errores(xml)
            if errores:
                raise EntradaInvalida("El XML no cumple el esquema de TIA V17:\n" + "\n".join(errores))
        nombres = _NOMBRE_EN_XML.findall(xml)[:1]
        return self._importar(plc, nombres, lambda archivo: bloques.importar_xml(
            self._sesion, plc, archivo, carpeta), xml, ".xml", compilar_despues, restaurar_si_falla)

    # ------------------------------------------------------------------ flujo común
    def _importar(self, plc, nombres: list[str], importar: Callable[[Path], list[str]], contenido: str,
                  extension: str, compilar_despues: bool, restaurar_si_falla: bool) -> str:
        if not self.sobrescribir_sin_leer:
            vigilar.exigir_sobrescribibles(self._sesion, plc, nombres)
        archivo = self._escribir_temporal(contenido, extension)
        respaldo = bloques.RespaldoBloques(self._sesion, plc, nombres)
        creados: list[str] = []
        try:
            with vigilar.cambio_propio(self._sesion):
                creados = importar(archivo)
                return self._compilar_importados(plc, nombres, creados, respaldo, compilar_despues,
                                                 restaurar_si_falla)
        finally:
            archivo.unlink(missing_ok=True)
            respaldo.descartar()
            with contextlib.suppress(Exception):        # si TIA cayó, que se vea el error de la importación
                vigilar.vistos(self._sesion, plc, {*nombres, *creados})

    def _compilar_importados(self, plc, nombres: list[str], creados: list[str], respaldo: bloques.RespaldoBloques,
                             compilar_despues: bool, restaurar_si_falla: bool) -> str:
        lineas = [f"Importado: {', '.join(creados) or ', '.join(nombres)}"
                  + (f" (sobrescribió: {', '.join(respaldo.respaldados)})" if respaldo.respaldados else "")]
        if not compilar_despues:
            return "\n".join([*lineas, "Sin compilar (compilar_despues=false)."])
        resultado = compilar(self._sesion, plc)
        lineas.append(resultado.resumen())
        if not resultado.correcto and restaurar_si_falla and respaldo.respaldados:
            restaurados = respaldo.restaurar()
            lineas.append(f"RESTAURADO a la versión anterior: {', '.join(restaurados)}. Corrige los errores y "
                          f"vuelve a intentarlo.")
        elif not resultado.correcto:
            lineas.append("El bloque quedó en el proyecto con errores: corrígelos y vuelve a importarlo.")
        return "\n".join(lineas)

    def _escribir_temporal(self, contenido: str, extension: str) -> Path:
        carpeta = self._sesion.config.dir_trabajo
        carpeta.mkdir(parents=True, exist_ok=True)
        archivo = carpeta / f"importar_{uuid.uuid4().hex[:8]}{extension}"
        archivo.write_text(contenido, encoding="utf-8-sig" if extension != ".xml" else "utf-8")
        return archivo

    # ------------------------------------------------------------------ apoyo
    def _parametros_de(self, plc, nombre_bloque: str) -> dict[str, tuple[str, str]]:
        """Sección y tipo de cada parámetro del bloque llamado, leídos del propio TIA."""
        bloque = bloques.buscar(plc, nombre_bloque)
        vigilar.compilar_si_hace_falta(self._sesion, bloque)
        leido = leer_bloque(bloques.xml_de(self._sesion, bloque))
        return {m.nombre: (seccion, m.tipo) for seccion in ("Input", "Output", "InOut")
                for m in leido.interfaz.get(seccion, [])}

    @staticmethod
    def _constantes_globales(plc) -> frozenset[str]:
        """Constantes de usuario del PLC: en KOP se escriben con otro alcance que las variables."""
        try:
            return frozenset(str(c.Name) for tabla, _ in recorrer_tablas(plc) for c in tabla.UserConstants)
        except Exception:  # sin acceso a las tablas: se tratan como variables y el compilador avisará
            return frozenset()

    def _numero_libre(self, plc, tipo: str, tipo_ob: str = "ProgramCycle") -> int:
        usados = {b.numero for b in bloques.listar(plc) if _misma_familia(b.tipo, tipo)}
        if tipo == "OB":
            return ob.numero_para(tipo_ob, usados)
        numero = 1
        while numero in usados:
            numero += 1
        return numero

    def _namespace_interfaz(self, plc) -> str:
        """Namespace de <Sections> que usa ESTE TIA: se lee de un bloque existente (una vez por proyecto)."""
        clave = str(ruta_proyecto(self._sesion.proyecto))
        if clave not in self._ns_interfaz:
            self._ns_interfaz[clave] = self._detectar_namespace(plc)
        return self._ns_interfaz[clave]

    def _detectar_namespace(self, plc) -> str:
        for bloque, _ in bloques.recorrer(plc):
            if bool(bloque.IsConsistent):
                coincidencia = _NS_INTERFAZ.search(bloques.xml_de(self._sesion, bloque))
                if coincidencia:
                    return coincidencia.group(1)
        return NS_INTERFAZ_V17


def _exigir_ciclica(clase: str | None, datos: dict) -> None:
    """Antes de tocar TIA: el tiempo de ciclo solo tiene sentido en un OB de alarma cíclica, y es un entero >= 1."""
    tiempo, desfase = datos.get("tiempo_ciclo_ms"), datos.get("desfase_ms")
    if tiempo is None and desfase is None:
        return
    if clase != ob.CICLICA:
        raise EntradaInvalida(f"'tiempo_ciclo_ms' y 'desfase_ms' solo valen en un OB de clase {ob.CICLICA} "
                              f"(este es {clase or 'un FB o FC'}).")
    if tiempo is not None and atributos.entero(tiempo) < 1:
        raise EntradaInvalida("'tiempo_ciclo_ms' debe ser un entero de 1 ms o más.")
    if desfase is not None and atributos.entero(desfase) < 0:
        raise EntradaInvalida("'desfase_ms' debe ser un entero de 0 ms o más.")


def _misma_familia(tipo_existente: str, tipo_nuevo: str) -> bool:
    if tipo_nuevo == "OB":
        return tipo_existente == "OB"
    if tipo_nuevo in ("FB", "FC"):
        return tipo_existente == tipo_nuevo
    return False
