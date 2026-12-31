"""Genera SimaticML (FlgNet v4) para TIA Portal V17 a partir de los elementos KOP.

Cada elemento se "emite" recibiendo el pin que le da corriente y devuelve el pin
de su salida para que lo use el siguiente. El último pin de un escalón queda libre.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from xml.sax.saxutils import escape, quoteattr

from ...errores import EntradaInvalida
from .elementos import (
    OPERACIONES_SALTO,
    SECCIONES_FB,
    SECCIONES_FC,
    SECCIONES_OB,
    Bobina,
    BobinaTemporizador,
    Caja,
    Comparacion,
    Contacto,
    ContactoFlanco,
    DefinicionBloque,
    Derivacion,
    LlamadaBloque,
    Negacion,
    Paralelo,
    Red,
    Retorno,
    Salto,
    SaltoLista,
    SaltoSegun,
    Serie,
    Variable,
)
from .instrucciones import AUTO, DefinicionCaja, definicion, definicion_libre, tipo_plantilla, version_tipo_sistema
from .operandos import Contexto, instancia, operando

NS_INTERFAZ_V17 = "http://www.siemens.com/automation/Openness/SW/Interface/v5"
NS_FLGNET_V17 = "http://www.siemens.com/automation/Openness/SW/NetworkSource/FlgNet/v4"

_COMPARADORES = {"==": "Eq", "=": "Eq", "<>": "Ne", "!=": "Ne", ">": "Gt", ">=": "Ge", "<": "Lt", "<=": "Le"}
_POWERRAIL = ("powerrail",)
_ENTRADAS_OB_CICLO = (Variable("Initial_Call", "Bool"), Variable("Remanence", "Bool"))  # informativas
_PRIMER_UID = 21  # TIA numera desde 21 dentro de cada red
_SIN_CONTEXTO = Contexto()


@dataclass
class _Pieza:
    """Un <Part> o <Call> de la red. Los pines negados se pueden marcar después de crearlo (lo usa FUP)."""
    apertura: str                    # '<Part Name="Contact" UId="21"', sin cerrar
    hijos: str = ""
    etiqueta: str = "Part"
    negados: list[str] = field(default_factory=list)

    def xml(self) -> str:
        cuerpo = self.hijos + "".join(f'<Negated Name="{pin}" />' for pin in self.negados)
        return f"{self.apertura}>{cuerpo}</{self.etiqueta}>" if cuerpo else f"{self.apertura} />"


class _ConstructorRed:
    def __init__(self, contexto: Contexto = _SIN_CONTEXTO, etiqueta: str = "") -> None:
        self._contexto = contexto
        self._uid = _PRIMER_UID - 1
        self._etiqueta = (etiqueta, self._nuevo_uid()) if etiqueta else None
        self._accesos: list[str] = []
        self._piezas: dict[int, _Pieza] = {}
        self._cables: dict[tuple[Any, ...], list[tuple[Any, ...]]] = {}
        # Instrucciones de librería: TIA exige sus pines de datos cableados; los libres van a <OpenCon>.
        self._pines_de_cajas: list[tuple[int, tuple[str, ...], tuple[str, ...]]] = []

    def _nuevo_uid(self) -> int:
        self._uid += 1
        return self._uid

    def _conectar(self, origen: tuple[Any, ...], destino: tuple[Any, ...]) -> None:
        self._cables.setdefault(origen, []).append(destino)

    def _acceso(self, texto: str, tipo_sugerido: str | None = None) -> tuple[Any, ...]:
        uid = self._nuevo_uid()
        self._accesos.append(operando(texto, tipo_sugerido, self._contexto).xml(uid))
        return ("ident", uid)

    def _entrada_desde(self, texto: str, uid: int, pin: str, tipo: str | None = None) -> None:
        self._conectar(self._acceso(texto, tipo), ("name", uid, pin))

    def _salida_hacia(self, uid: int, pin: str, texto: str) -> None:
        self._conectar(("name", uid, pin), self._acceso(texto))

    def _pieza(self, uid: int, nombre: str, hijos: str = "", atributos: str = "",
               negados: tuple[Any, ...] = ()) -> None:
        """`atributos`: los que siguen a Name, con el UId incluido (las cajas añaden Version y DisabledENO)."""
        atributos = atributos or f' UId="{uid}"'
        self._piezas[uid] = _Pieza(f'<Part Name="{nombre}"{atributos}', hijos, negados=list(negados))

    # ------------------------------------------------------------------ flujo (lo que cambia entre KOP y FUP)
    def _flujo(self, entrada: tuple[Any, ...], uid: int, pin_entrada: str | None,
               pin_salida: str | None) -> tuple[Any, ...] | None:
        """Conecta el flujo que llega a `pin_entrada` y devuelve el que sale por `pin_salida`."""
        if pin_entrada:
            self._conectar(entrada, ("name", uid, pin_entrada))
        return ("name", uid, pin_salida) if pin_salida else None

    def _flujo_bobina(self, entrada: tuple[Any, ...], uid: int) -> tuple[Any, ...] | None:
        """Una bobina deja pasar el flujo: tras ella pueden ir más bobinas en serie."""
        return self._flujo(entrada, uid, "in", "out")

    # ------------------------------------------------------------------ emisión
    def emitir(self, elemento: object, entrada: tuple[Any, ...]) -> tuple[Any, ...] | None:
        emisores: dict[type, Callable[[Any, tuple[Any, ...]], tuple[Any, ...] | None]] = {
            Contacto: self._contacto, ContactoFlanco: self._contacto_flanco, Bobina: self._bobina,
            Comparacion: self._comparacion, Caja: self._caja, LlamadaBloque: self._llamada,
            Serie: self._serie, Paralelo: self._paralelo, Negacion: self._negacion, Derivacion: self._derivacion,
            BobinaTemporizador: self._bobina_temporizador, Salto: self._salto, Retorno: self._retorno,
            SaltoLista: self._salto_lista, SaltoSegun: self._salto_segun,
        }
        emisor = emisores.get(type(elemento))
        if emisor is None:
            raise EntradaInvalida(f"Elemento KOP desconocido: {elemento!r}")
        return emisor(elemento, entrada)

    def _contacto(self, c: Contacto, entrada: tuple[Any, ...]) -> tuple[Any, ...] | None:
        uid = self._nuevo_uid()
        self._pieza(uid, "Contact", negados=("operand",) if c.negado else ())
        self._entrada_desde(c.operando, uid, "operand")
        return self._flujo(entrada, uid, "in", "out")

    def _contacto_flanco(self, c: ContactoFlanco, entrada: tuple[Any, ...]) -> tuple[Any, ...] | None:
        uid = self._nuevo_uid()
        self._pieza(uid, f"{c.flanco}Contact")
        self._entrada_desde(c.operando, uid, "operand")
        self._entrada_desde(c.memoria, uid, "bit")
        return self._flujo(entrada, uid, "pre", "out")  # los contactos de flanco usan "pre", no "in"

    def _negacion(self, _: Negacion, entrada: tuple[Any, ...]) -> tuple[Any, ...] | None:
        uid = self._nuevo_uid()
        self._pieza(uid, "Not")
        return self._flujo(entrada, uid, "in", "out")

    def _bobina(self, b: Bobina, entrada: tuple[Any, ...]) -> tuple[Any, ...] | None:
        uid = self._nuevo_uid()
        self._pieza(uid, b.tipo, negados=("operand",) if b.negada else ())
        self._entrada_desde(b.operando, uid, "operand")
        if b.memoria:
            self._entrada_desde(b.memoria, uid, "bit")
        return self._flujo_bobina(entrada, uid)

    def _bobina_temporizador(self, b: BobinaTemporizador, entrada: tuple[Any, ...]) -> tuple[Any, ...] | None:
        uid = self._nuevo_uid()
        if b.tipo == "PT":      # carga el tiempo; no arranca nada
            self._pieza(uid, "PtCoil")
        else:
            self._pieza(uid, f"Coil{b.tipo}", '<TemplateValue Name="time_type" Type="Type">Time</TemplateValue>')
        self._entrada_desde(b.instancia, uid, "operand")
        self._entrada_desde(b.tiempo, uid, "pt" if b.tipo == "PT" else "value", "Time")
        return self._flujo_bobina(entrada, uid)

    def _etiqueta_de_salto(self, nombre: str) -> tuple[Any, ...]:
        uid = self._nuevo_uid()
        self._accesos.append(f'<Access Scope="Label" UId="{uid}"><Label Name="{nombre}" /></Access>')
        return ("ident", uid)

    def _salto(self, s: Salto, entrada: tuple[Any, ...]) -> None:
        etiqueta, uid = self._etiqueta_de_salto(s.etiqueta), self._nuevo_uid()
        self._pieza(uid, "JumpNot" if s.si_no else "Jump")
        self._conectar(etiqueta, ("name", uid, "label"))
        self._flujo(entrada, uid, "in", None)

    def _salto_lista(self, s: SaltoLista, entrada: tuple[Any, ...]) -> None:
        """JMP_LIST: las salidas dest0..destN van cada una a su etiqueta (TIA las exige todas conectadas)."""
        uid = self._nuevo_uid()
        self._pieza(uid, "JmpList", f'<TemplateValue Name="Card" Type="Cardinality">{len(s.destinos)}</TemplateValue>')
        self._flujo(entrada, uid, "en", None)
        self._entrada_desde(s.indice, uid, "k", "UInt")
        for n, etiqueta in enumerate(s.destinos):
            self._conectar(("name", uid, f"dest{n}"), self._etiqueta_de_salto(etiqueta))

    def _salto_segun(self, s: SaltoSegun, entrada: tuple[Any, ...]) -> None:
        """SWITCH: cada caso es una comparación (plantilla CASEn de tipo Operation) con su valor y su etiqueta."""
        uid = self._nuevo_uid()
        operaciones = "".join(
            f'<TemplateValue Name="CASE{n}" Type="Operation">{OPERACIONES_SALTO[c.operador]}</TemplateValue>'
            for n, c in enumerate(s.casos))
        plantillas = (f'<TemplateValue Name="Card" Type="Cardinality">{len(s.casos)}</TemplateValue>{operaciones}'
                      f'<TemplateValue Name="SrcType" Type="Type">{escape(s.tipo)}</TemplateValue>')
        self._pieza(uid, "Switch", plantillas)
        self._flujo(entrada, uid, "en", None)
        self._entrada_desde(s.valor, uid, "k", s.tipo)
        for n, caso in enumerate(s.casos):
            self._entrada_desde(caso.valor, uid, f"case{n}", s.tipo)
        for n, caso in enumerate(s.casos):
            self._conectar(("name", uid, f"dest{n}"), self._etiqueta_de_salto(caso.etiqueta))
        self._conectar(("name", uid, "else"), self._etiqueta_de_salto(s.si_no))

    def _retorno(self, r: Retorno, entrada: tuple[Any, ...]) -> None:
        uid = self._nuevo_uid()
        fijo = {None: "Return", "TRUE": "ReturnTrue", "FALSE": "ReturnFalse"}.get(
            r.valor.upper() if isinstance(r.valor, str) else r.valor)
        self._pieza(uid, fijo or "ReturnValue")
        if not fijo:
            self._entrada_desde(str(r.valor), uid, "operand")
        self._flujo(entrada, uid, "in", None)

    def _comparacion(self, c: Comparacion, entrada: tuple[Any, ...]) -> tuple[Any, ...] | None:
        if c.operador not in _COMPARADORES:
            raise EntradaInvalida(f"Comparador no válido '{c.operador}'. Usa: {', '.join(_COMPARADORES)}.")
        uid = self._nuevo_uid()
        self._pieza(uid, _COMPARADORES[c.operador],
                    f'<TemplateValue Name="SrcType" Type="Type">{escape(c.tipo)}</TemplateValue>')
        salida = self._flujo(entrada, uid, "pre", "out")
        self._entrada_desde(c.a, uid, "in1", c.tipo)
        self._entrada_desde(c.b, uid, "in2", c.tipo)
        return salida

    def _caja(self, caja: Caja, entrada: tuple[Any, ...]) -> tuple[Any, ...] | None:
        d = definicion_libre({**caja.libre, "entradas": caja.entradas, "salidas": caja.salidas,
                              "instancia": caja.instancia}) if caja.libre else definicion(caja.instruccion)
        if d.requiere_instancia and not caja.instancia:
            raise EntradaInvalida(f"{caja.instruccion} necesita `instancia` (#Multiinstancia o \"DB\").")
        if d.ecuacion != bool(caja.ecuacion):
            motivo = ('falta `ecuacion` (p. ej. "(IN1 + IN2) * IN1").' if d.ecuacion
                      else "esta instrucción no lleva `ecuacion`.")
            raise EntradaInvalida(f"{caja.instruccion}: {motivo}")
        _exigir_pines(caja.instruccion, d, caja.entradas, "entradas")
        _exigir_pines(caja.instruccion, d, caja.salidas, "salidas")
        plantillas = {**d.plantillas, **caja.plantillas}
        if d.cardinalidad:
            plantillas = {"Card": str(_cardinalidad(d, caja)), **{n: v for n, v in plantillas.items() if n != "Card"}}
        uid = self._nuevo_uid()
        hijos = f"<Equation>{escape(caja.ecuacion)}</Equation>" if caja.ecuacion else ""
        if caja.instancia:
            hijos += instancia(caja.instancia).xml_instancia(self._nuevo_uid())
        hijos += "".join(f'<TemplateValue Name="{n}" Type="{tipo_plantilla(n)}">{escape(v)}</TemplateValue>'
                         for n, v in plantillas.items() if v != AUTO)
        hijos += "".join(f'<AutomaticTyped Name="{n}" />' for n, v in plantillas.items() if v == AUTO)
        version = caja.version or d.version
        if d.eno_desactivado and not caja.eno:
            eno = ' DisabledENO="true"'
        else:      # GATHER y SCATTER lo exigen escrito; en una caja libre lo pide `"eno": true`
            eno = ' DisabledENO="false"' if d.eno_explicito or (caja.libre and caja.eno) else ""
        atributos = (f' Version="{version}"' if version else "") + f' UId="{uid}"' + eno
        self._pieza(uid, d.parte, hijos, atributos)
        salida = self._flujo(entrada, uid, d.flujo_entrada, d.flujo_salida)
        for pin, texto in caja.entradas.items():
            self._entrada_desde(texto, uid, pin, d.tipo_de(pin, plantillas))
        for pin, texto in caja.salidas.items():
            self._salida_hacia(uid, pin, texto)
        if d.es_libreria:
            salidas_reales = tuple(p for p in (*d.salidas, d.flujo_salida) if p and p != "eno")
            self._pines_de_cajas.append((uid, d.entradas, salidas_reales))
        return salida

    def _llamada(self, llamada: LlamadaBloque, entrada: tuple[Any, ...]) -> tuple[Any, ...] | None:
        if llamada.tipo_bloque == "FB" and not llamada.instancia:
            raise EntradaInvalida(f"La llamada al FB {llamada.bloque} necesita `instancia`.")
        uid = self._nuevo_uid()
        instancia_xml = instancia(llamada.instancia).xml_instancia(self._nuevo_uid()) if llamada.instancia else ""
        parametros = "".join(f"<Parameter Name={quoteattr(n)} Section={quoteattr(p.seccion)} "
                             f"Type={quoteattr(p.tipo)} />" for n, p in llamada.parametros.items())
        self._piezas[uid] = _Pieza(f'<Call UId="{uid}"', f"<CallInfo Name={quoteattr(llamada.bloque)} "
                                   f'BlockType="{llamada.tipo_bloque}">{instancia_xml}{parametros}</CallInfo>', "Call")
        salida = self._flujo(entrada, uid, "en", "eno")
        for nombre, p in llamada.parametros.items():
            if p.seccion == "Output":
                self._salida_hacia(uid, nombre, p.operando)
            else:
                self._entrada_desde(p.operando, uid, nombre, p.tipo)
        return salida

    def _serie(self, serie: Serie, entrada: tuple[Any, ...]) -> tuple[Any, ...] | None:
        pin: tuple[Any, ...] | None = entrada
        for elemento in serie.elementos:
            if pin is None:
                raise EntradaInvalida("Hay elementos después de una derivación, un salto, un retorno o una "
                                      "instrucción que cierra el escalón: deben ir al final.")
            pin = self.emitir(elemento, pin)
        return pin

    def _paralelo(self, paralelo: Paralelo, entrada: tuple[Any, ...]) -> tuple[Any, ...]:
        if any(_termina_en_salida(rama) for rama in paralelo.ramas):
            raise EntradaInvalida("Las ramas de un paralelo son condiciones: no pueden terminar en bobina. "
                                  "Pon la bobina después, o usa `derivar` para varias salidas.")
        salidas = [self.emitir(rama, entrada) for rama in paralelo.ramas]
        uid = self._nuevo_uid()
        self._pieza(uid, "O", f'<TemplateValue Name="Card" Type="Cardinality">{len(salidas)}</TemplateValue>')
        for i, salida in enumerate(salidas, start=1):
            if salida is None:
                raise EntradaInvalida("Una rama del paralelo termina en una instrucción que cierra el escalón: "
                                      "no puede ir dentro de un paralelo.")
            self._conectar(salida, ("name", uid, f"in{i}"))
        return ("name", uid, "out")

    def _derivacion(self, derivacion: Derivacion, entrada: tuple[Any, ...]) -> None:
        for rama in derivacion.ramas:
            self.emitir(rama, entrada)
        # cada rama termina por su cuenta: la derivación cierra el escalón

    # ------------------------------------------------------------------ XML
    def _cablear_pines_libres(self) -> None:
        conectados = {extremo for origen, destinos in self._cables.items() for extremo in (origen, *destinos)}
        for uid, entradas, salidas in self._pines_de_cajas:
            for pin in entradas:
                if ("name", uid, pin) not in conectados:
                    self._conectar(("open", self._nuevo_uid()), ("name", uid, pin))
            for pin in salidas:
                if ("name", uid, pin) not in conectados:
                    self._conectar(("name", uid, pin), ("open", self._nuevo_uid()))

    def xml(self, ns_flgnet: str) -> str:
        self._cablear_pines_libres()
        cables = []
        for origen, destinos in self._cables.items():
            uid = self._nuevo_uid()
            cables.append(f'<Wire UId="{uid}">' + _conector(origen) + "".join(map(_conector, destinos)) + "</Wire>")
        etiquetas = (f'<Labels><LabelDeclaration UId="{self._etiqueta[1]}"><Label Name="{self._etiqueta[0]}" />'
                     "</LabelDeclaration></Labels>") if self._etiqueta else ""
        return (f'<FlgNet xmlns="{ns_flgnet}">{etiquetas}<Parts>' + "".join(self._accesos)
                + "".join(pieza.xml() for pieza in self._piezas.values())
                + "</Parts><Wires>" + "".join(cables) + "</Wires></FlgNet>")


def _conector(c: tuple[Any, ...]) -> str:
    if c[0] == "powerrail":
        return "<Powerrail />"
    if c[0] == "ident":
        return f'<IdentCon UId="{c[1]}" />'
    if c[0] == "open":
        return f'<OpenCon UId="{c[1]}" />'
    return f'<NameCon UId="{c[1]}" Name="{c[2]}" />'


def _exigir_pines(instruccion: str, d: DefinicionCaja, dados: dict[str, Any], que: str) -> None:
    desconocidos = sorted(p for p in dados if not d.acepta(p, que))
    if desconocidos:
        validos = ", ".join(d.pines_validos(que)) or "ninguna"
        raise EntradaInvalida(f"{instruccion}: {que} desconocidas {desconocidos}. Válidas: {validos}.")


def _cardinalidad(d: DefinicionCaja, caja: Caja) -> int:
    """Card = cuántos pines del abanico (in1..inN u out1..outN) se usan, con el mínimo de la instrucción."""
    if not d.abanico:
        return int(caja.plantillas.get("Card") or d.cardinalidad or 1)
    dados = caja.entradas if d.abanico == "in" else caja.salidas
    indices = [int(p[len(d.abanico):]) for p in dados if p.startswith(d.abanico) and p[len(d.abanico):].isdigit()]
    usados = max(indices) - d.abanico_desde + 1 if indices else 0
    return max(d.cardinalidad or 1, usados)


def _termina_en_salida(elemento: object) -> bool:
    if isinstance(elemento, (Bobina, BobinaTemporizador, Derivacion, Salto, SaltoLista, SaltoSegun, Retorno)):
        return True
    return isinstance(elemento, Serie) and _termina_en_salida(elemento.elementos[-1])


def flgnet(logica: object, ns_flgnet: str = NS_FLGNET_V17, contexto: Contexto = _SIN_CONTEXTO,
           etiqueta: str = "") -> str:
    """Solo el <FlgNet> de un escalón; `etiqueta` lo marca como destino de saltos."""
    constructor = _ConstructorRed(contexto, etiqueta)
    constructor.emitir(logica, _POWERRAIL)
    return constructor.xml(ns_flgnet)


# --------------------------------------------------------------------------- documento
class _Ids:
    """IDs de documento en hexadecimal, como los escribe TIA."""

    def __init__(self) -> None:
        self._n = 0  # el ID 0 es el propio bloque

    def __call__(self) -> str:
        self._n += 1
        return format(self._n, "X")


def _texto_multilingue(ids: _Ids, composicion: str, texto: str, cultura: str) -> str:
    return (f'<MultilingualText ID="{ids()}" CompositionName="{composicion}"><ObjectList>'
            f'<MultilingualTextItem ID="{ids()}" CompositionName="Items"><AttributeList>'
            f"<Culture>{cultura}</Culture><Text>{escape(texto)}</Text>"
            "</AttributeList></MultilingualTextItem></ObjectList></MultilingualText>")


def _miembro(v: Variable, cultura: str, informativo: bool = False) -> str:
    version = v.version or version_tipo_sistema(v.tipo)
    atributos = (f"Name={quoteattr(v.nombre)} Datatype={quoteattr(v.tipo)}"
                 + (f" Version={quoteattr(version)}" if version else "")
                 + (' Informative="true"' if informativo else ""))
    hijos = ""
    if v.comentario:
        hijos += f'<Comment><MultiLanguageText Lang="{cultura}">{escape(v.comentario)}</MultiLanguageText></Comment>'
    if v.valor_inicial:
        hijos += f"<StartValue>{escape(v.valor_inicial)}</StartValue>"
    return f"<Member {atributos}>{hijos}</Member>" if hijos else f"<Member {atributos} />"


def _interfaz(definicion_bloque: DefinicionBloque, cultura: str, ns_interfaz: str) -> str:
    orden = {"FB": SECCIONES_FB, "FC": SECCIONES_FC, "OB": SECCIONES_OB}[definicion_bloque.tipo]
    secciones = {s: list(definicion_bloque.interfaz.get(s, [])) for s in orden}
    if definicion_bloque.tipo == "FC" and not secciones["Return"]:
        secciones["Return"] = [Variable("Ret_Val", "Void")]
    partes = []
    for nombre, declaradas in secciones.items():
        informativa = definicion_bloque.tipo == "OB" and nombre == "Input"
        variables = (_ENTRADAS_OB_CICLO if informativa and definicion_bloque.tipo_ob == "ProgramCycle"
                     else declaradas)
        cuerpo = "".join(_miembro(v, cultura, informativa) for v in variables)
        partes.append(f'<Section Name="{nombre}">{cuerpo}</Section>' if cuerpo else f'<Section Name="{nombre}" />')
    return f'<Interface><Sections xmlns="{ns_interfaz}">' + "".join(partes) + "</Sections></Interface>"


def _unidades(ids: _Ids, redes: list[Red], cultura: str, ns_flgnet: str, contexto: Contexto, lenguaje: str,
              red_a_flgnet: Callable[..., str]) -> str:
    return "".join(
        f'<SW.Blocks.CompileUnit ID="{ids()}" CompositionName="CompileUnits"><AttributeList>'
        f"<NetworkSource>{red_a_flgnet(red.logica, ns_flgnet, contexto, red.etiqueta)}</NetworkSource>"
        f"<ProgrammingLanguage>{lenguaje}</ProgrammingLanguage></AttributeList><ObjectList>"
        + _texto_multilingue(ids, "Comment", red.comentario, cultura)
        + _texto_multilingue(ids, "Title", red.titulo, cultura)
        + "</ObjectList></SW.Blocks.CompileUnit>"
        for red in redes
    )


def documento(bloque: DefinicionBloque, cultura: str = "es-ES", ns_interfaz: str = NS_INTERFAZ_V17,
              ns_flgnet: str = NS_FLGNET_V17, constantes_globales: frozenset[str] = frozenset(),
              lenguaje: str = "LAD", red_a_flgnet: Callable[..., str] = flgnet) -> str:
    """Documento SimaticML completo de un FB, FC u OB en KOP (o en FUP: ver `fup.documento_fup`).

    `constantes_globales`: nombres de las constantes de usuario del PLC, para que `"NOMBRE"` se escriba
    como constante y no como variable. Las de la sección Constant del bloque se detectan solas.
    """
    ids = _Ids()
    contexto = Contexto(frozenset(v.nombre for v in bloque.interfaz.get("Constant", [])), constantes_globales)
    atributos = (_interfaz(bloque, cultura, ns_interfaz)
                 + "<MemoryLayout>Optimized</MemoryLayout>"
                 + f"<Name>{escape(bloque.nombre)}</Name><Number>{bloque.numero}</Number>"
                 + f"<ProgrammingLanguage>{lenguaje}</ProgrammingLanguage>"
                 + (f"<SecondaryType>{escape(bloque.tipo_ob)}</SecondaryType>" if bloque.tipo == "OB" else ""))
    cuerpo = (_texto_multilingue(ids, "Comment", bloque.comentario, cultura)
              + _unidades(ids, bloque.redes, cultura, ns_flgnet, contexto, lenguaje, red_a_flgnet)
              + _texto_multilingue(ids, "Title", bloque.titulo, cultura))
    etiqueta = f"SW.Blocks.{bloque.tipo}"
    return ('<?xml version="1.0" encoding="utf-8"?>\n<Document>\n  <Engineering version="V17" />\n'
            f'  <{etiqueta} ID="0">\n    <AttributeList>{atributos}</AttributeList>\n'
            f"    <ObjectList>{cuerpo}</ObjectList>\n  </{etiqueta}>\n</Document>\n")
