"""Captura de la ventana principal de un proceso de Windows como PNG.

Se le pide a la propia ventana que se dibuje (PrintWindow): sale solo esa ventana, aunque otra la tape, y nunca
el resto de la pantalla. No usa Openness.

Con la pantalla escalada (125 %, 150 %...) una aplicación que no se adapta, como TIA Portal, se dibuja a su tamaño
sin escalar y Windows la estira. Por eso la ventana se mide con la misma escala que usa ella: si se midiera en
píxeles reales, la imagen saldría con el dibujo en una esquina y el resto en negro.
"""
from __future__ import annotations

import contextlib
import ctypes
import time
from ctypes import wintypes
from pathlib import Path

from PIL import Image

from ..errores import EntradaInvalida, OperacionTiaFallida

_CONTENIDO_COMPLETO = 2      # PW_RENDERFULLCONTENT: incluye lo que dibuja la tarjeta gráfica
_BI_RGB = 0


_VISITANTE = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


class _CabeceraBitmap(ctypes.Structure):
    _fields_ = (("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD))


def capturar_proceso(pid: int, carpeta: Path) -> Path:
    """Guarda en `carpeta` la ventana principal del proceso `pid` y devuelve la ruta del PNG."""
    ventana = ventana_principal(pid)
    if not ventana:
        raise EntradaInvalida(f"El proceso {pid} no tiene ventana visible (¿TIA sin interfaz?).")
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"tia_{pid}_{time.strftime('%Y%m%d_%H%M%S')}.png"
    capturar(ventana, destino)
    return destino


def capturar(ventana: int, destino: Path) -> Path:
    usuario, graficos = _apis()
    if usuario.IsIconic(ventana):
        raise EntradaInvalida("La ventana está minimizada: el usuario debe restaurarla para poder verla.")
    with _escala_de(usuario, ventana):
        return _dibujar(usuario, graficos, ventana, destino)


@contextlib.contextmanager
def _escala_de(usuario, ventana: int):
    """Durante el bloque, este hilo mide como la ventana (misma escala de pantalla). Windows 10 1607 o posterior."""
    anterior = None
    with contextlib.suppress(AttributeError, OSError):
        usuario.GetWindowDpiAwarenessContext.argtypes = (wintypes.HWND,)
        usuario.GetWindowDpiAwarenessContext.restype = ctypes.c_void_p
        usuario.SetThreadDpiAwarenessContext.argtypes = (ctypes.c_void_p,)
        usuario.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        contexto = usuario.GetWindowDpiAwarenessContext(ventana)
        if contexto:
            anterior = usuario.SetThreadDpiAwarenessContext(contexto)
    try:
        yield
    finally:
        if anterior:
            usuario.SetThreadDpiAwarenessContext(anterior)


def _dibujar(usuario, graficos, ventana: int, destino: Path) -> Path:
    rect = wintypes.RECT()
    usuario.GetWindowRect(ventana, ctypes.byref(rect))
    ancho, alto = rect.right - rect.left, rect.bottom - rect.top
    if ancho <= 0 or alto <= 0:
        raise OperacionTiaFallida("Windows no dio el tamaño de la ventana.")
    dc_ventana = usuario.GetWindowDC(ventana)
    dc_memoria = graficos.CreateCompatibleDC(dc_ventana)
    mapa = graficos.CreateCompatibleBitmap(dc_ventana, ancho, alto)
    anterior = graficos.SelectObject(dc_memoria, mapa)
    try:
        if not usuario.PrintWindow(ventana, dc_memoria, _CONTENIDO_COMPLETO):
            raise OperacionTiaFallida("La ventana no se dejó dibujar (PrintWindow).")
        cabecera = _CabeceraBitmap(biSize=ctypes.sizeof(_CabeceraBitmap), biWidth=ancho, biHeight=-alto,
                                   biPlanes=1, biBitCount=32, biCompression=_BI_RGB)
        puntos = ctypes.create_string_buffer(ancho * alto * 4)
        if not graficos.GetDIBits(dc_memoria, mapa, 0, alto, puntos, ctypes.byref(cabecera), 0):
            raise OperacionTiaFallida("Windows no entregó la imagen de la ventana.")
    finally:
        graficos.SelectObject(dc_memoria, anterior)
        graficos.DeleteObject(mapa)
        graficos.DeleteDC(dc_memoria)
        usuario.ReleaseDC(ventana, dc_ventana)
    Image.frombuffer("RGB", (ancho, alto), puntos.raw, "raw", "BGRX", 0, 1).save(destino)
    return destino


def ventana_principal(pid: int) -> int:
    """Ventana visible, con título y sin dueña, más grande del proceso."""
    usuario, _ = _apis()
    mejores: list[tuple[int, int]] = []

    @_VISITANTE
    def visitar(ventana, _parametro):
        dueno = wintypes.DWORD()
        usuario.GetWindowThreadProcessId(ventana, ctypes.byref(dueno))
        if dueno.value == pid and usuario.IsWindowVisible(ventana) and usuario.GetWindowTextLengthW(ventana) > 0:
            rect = wintypes.RECT()
            usuario.GetWindowRect(ventana, ctypes.byref(rect))
            mejores.append(((rect.right - rect.left) * (rect.bottom - rect.top), ventana))
        return True

    usuario.EnumWindows(visitar, 0)
    return max(mejores)[1] if mejores else 0


def _apis():
    """user32 y gdi32 con los tipos declarados (los identificadores son de 64 bits)."""
    usuario, graficos = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    with contextlib.suppress(AttributeError, OSError):
        usuario.SetProcessDPIAware()       # tamaños en píxeles reales con la pantalla escalada
    firmas = (
        (usuario.EnumWindows, (_VISITANTE, wintypes.LPARAM), wintypes.BOOL),
        (usuario.IsIconic, (wintypes.HWND,), wintypes.BOOL),
        (usuario.IsWindowVisible, (wintypes.HWND,), wintypes.BOOL),
        (usuario.GetWindowTextLengthW, (wintypes.HWND,), ctypes.c_int),
        (usuario.GetWindowRect, (wintypes.HWND, ctypes.POINTER(wintypes.RECT)), wintypes.BOOL),
        (usuario.GetWindowThreadProcessId, (wintypes.HWND, ctypes.POINTER(wintypes.DWORD)), wintypes.DWORD),
        (usuario.GetWindowDC, (wintypes.HWND,), wintypes.HDC),
        (usuario.ReleaseDC, (wintypes.HWND, wintypes.HDC), ctypes.c_int),
        (usuario.PrintWindow, (wintypes.HWND, wintypes.HDC, wintypes.UINT), wintypes.BOOL),
        (graficos.CreateCompatibleDC, (wintypes.HDC,), wintypes.HDC),
        (graficos.CreateCompatibleBitmap, (wintypes.HDC, ctypes.c_int, ctypes.c_int), wintypes.HBITMAP),
        (graficos.SelectObject, (wintypes.HDC, wintypes.HGDIOBJ), wintypes.HGDIOBJ),
        (graficos.DeleteObject, (wintypes.HGDIOBJ,), wintypes.BOOL),
        (graficos.DeleteDC, (wintypes.HDC,), wintypes.BOOL),
        (graficos.GetDIBits, (wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
                              ctypes.POINTER(_CabeceraBitmap), wintypes.UINT), ctypes.c_int),
    )
    for funcion, argumentos, retorno in firmas:
        funcion.argtypes, funcion.restype = argumentos, retorno
    return usuario, graficos
