"""Las reglas 1 y 2 de CLAUDE.md como prueba: quién puede importar a quién (contratos en `pyproject.toml`)."""
from __future__ import annotations

from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]


def test_las_capas_cumplen_los_contratos():
    cli = pytest.importorskip("importlinter.cli")
    assert cli.lint_imports(config_filename=str(RAIZ / "pyproject.toml"), no_cache=True) == 0


def test_los_contratos_ven_las_importaciones_de_net():
    """Si el grafo dejara de ver `clr`, `System` y `Siemens`, la regla 1 se cumpliría sin comprobar nada."""
    grimp = pytest.importorskip("grimp")
    grafo = grimp.build_graph("tia_mcp", include_external_packages=True, cache_dir=None)
    for modulo in ("clr", "System", "Siemens"):
        quienes = grafo.find_modules_that_directly_import(modulo)
        assert quienes and all(m.startswith("tia_mcp.openness.") for m in quienes), (modulo, quienes)
