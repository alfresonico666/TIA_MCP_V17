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


def test_cada_error_dice_la_linea():
    sin_end_case = verificar(FB.replace("      END_CASE;\n", ""))
    assert sin_end_case.errores == ["Línea 9: CASE sin su END_CASE."]
    sin_end_var = verificar(FB.replace("   END_VAR\n", ""))
    assert sin_end_var.errores == ["Línea 4: VAR sin su END_VAR."]
    sobra = verificar(FB.replace("END_FUNCTION_BLOCK", "END_IF;\nEND_FUNCTION_BLOCK"))
    assert sobra.errores == ["Línea 15: END_IF sin IF que lo abra."]


def test_parentesis_sin_pareja_y_comentario_sin_terminar():
    abierto = verificar(FB.replace("0: #Paso := 10;", "0: #Paso := ABS(10;"))
    assert abierto.errores == ["Línea 10: ( sin su ) (o un comentario (* sin terminar)."]
    comentario = verificar(FB.replace("0: #Paso := 10;", "0: #Paso := 10;   (* nota"))
    assert any("Línea 10: ( sin su )" in e for e in comentario.errores)


def test_nombres_y_textos_que_parecen_codigo_no_cuentan():
    codigo = FB.replace("Paso : Int;", "Paso : Int;\n      Type : Int;\n      Region : Int;")
    codigo = codigo.replace("0: #Paso := 10;", "0: #Paso := 10; #Type := #Region; \"DB_For\".Case := 'http://a(';")
    codigo = codigo.replace("   END_REGION", "   END_REGION fin del CASE y del FOR de pasos")
    assert verificar(codigo).correcto, verificar(codigo).resumen()
