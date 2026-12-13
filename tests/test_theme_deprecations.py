"""Testes de conformidade do tema e prevencao de propriedades depreciadas no Flet."""

from __future__ import annotations

import ast
from pathlib import Path
import warnings

import flet as ft

from core.config import BORDA_SUTIL, ROXO_NEON, STATUS_LIMITE
from ui.theme import RAIO_CAMPO, obter_borda_campo_texto

_PROPRIEDADES_DEPRECIADAS_TEXTFIELD: frozenset[str] = frozenset(
    {
        "border_color",
        "focused_border_color",
        "focused_border_width",
        "border_width",
        "border_radius",
        "error_border_color",
        "focused_error_border_color",
    }
)


def _eh_chamada_textfield(node: ast.Call) -> bool:
    """Identifica chamadas a TextField ou ft.TextField na AST."""
    if isinstance(node.func, ast.Name):
        return node.func.id == "TextField"
    if isinstance(node.func, ast.Attribute):
        return node.func.attr == "TextField"
    return False


def test_nenhum_textfield_usa_propriedades_depreciadas_em_ui() -> None:
    """Garante via AST que nenhum TextField em ui/ usa argumentos depreciados."""
    raiz_ui = Path(__file__).resolve().parent.parent / "ui"
    arquivos = sorted(raiz_ui.rglob("*.py"))
    assert arquivos, "Nenhum arquivo encontrado em ui/."

    ocorrencias: list[str] = []
    for arquivo in arquivos:
        arvore = ast.parse(arquivo.read_text(encoding="utf-8"), filename=str(arquivo))
        for node in ast.walk(arvore):
            if isinstance(node, ast.Call) and _eh_chamada_textfield(node):
                for kw in node.keywords:
                    if kw.arg in _PROPRIEDADES_DEPRECIADAS_TEXTFIELD:
                        ocorrencias.append(
                            f"{arquivo.relative_to(raiz_ui.parent)}:{node.lineno} -> {kw.arg}"
                        )

    assert ocorrencias == [], f"Propriedades depreciadas encontradas: {ocorrencias}"


def test_obter_borda_campo_texto_retorna_estados_validos_sem_warnings() -> None:
    """Valida a estrutura da borda por ControlState e criacao de TextField sem warnings."""
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        mapa_bordas = obter_borda_campo_texto()
        campo = ft.TextField(
            label="Teste",
            value="Arroz",
            border=mapa_bordas,
        )

    assert set(mapa_bordas.keys()) == {
        ft.ControlState.DEFAULT,
        ft.ControlState.FOCUSED,
        ft.ControlState.ERROR,
    }
    borda_padrao = mapa_bordas[ft.ControlState.DEFAULT]
    borda_foco = mapa_bordas[ft.ControlState.FOCUSED]
    borda_erro = mapa_bordas[ft.ControlState.ERROR]

    assert isinstance(borda_padrao, ft.OutlineInputBorder)
    assert isinstance(borda_foco, ft.OutlineInputBorder)
    assert isinstance(borda_erro, ft.OutlineInputBorder)

    assert borda_padrao.side == ft.BorderSide(width=1, color=BORDA_SUTIL)
    assert borda_foco.side == ft.BorderSide(width=1.5, color=ROXO_NEON)
    assert borda_erro.side == ft.BorderSide(width=1.5, color=STATUS_LIMITE)
    assert borda_padrao.border_radius == ft.BorderRadius.all(RAIO_CAMPO)
    assert campo.value == "Arroz"
    assert isinstance(campo.border, dict)
