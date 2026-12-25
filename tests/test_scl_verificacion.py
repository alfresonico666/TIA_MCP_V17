"""Verificador previo de fuentes SCL (Python puro; lo definitivo es la compilación en TIA)."""
from __future__ import annotations

from tia_mcp.scl.verificacion import verificar

FB = """FUNCTION_BLOCK "FB_Demo"
TITLE = Control FOR de la banda IF hay pieza
VERSION : 0.1
   VAR
      Paso : Int;
   END_VAR
BEGIN
   REGION CASE de pasos y WHILE de espera
      CASE #Paso OF
         0: #Paso := 10;
         ELSE
            #Paso := 0;
      END_CASE;
   END_REGION
END_FUNCTION_BLOCK
"""


def test_palabras_clave_en_region_y_title_no_cuentan():
    resultado = verificar(FB)
    assert resultado.correcto, resultado.resumen()
    assert resultado.bloques == ['FUNCTION_BLOCK "FB_Demo"']


def test_estructura_sin_cerrar_se_detecta():
    resultado = verificar(FB.replace("      END_CASE;\n", ""))
    assert not resultado.correcto
    assert any("CASE" in e for e in resultado.errores)


def test_region_sin_cerrar_se_detecta():
    resultado = verificar(FB.replace("   END_REGION\n", ""))
    assert any("REGION" in e for e in resultado.errores)


def test_palabras_clave_en_comentarios_y_cadenas_no_cuentan():
    codigo = FB.replace("0: #Paso := 10;", "0: #Paso := 10;   // IF sin cerrar en un comentario")
    assert verificar(codigo).correcto
