"""Testes unitarios, assincronos e smoke tests para a Splash Screen e main.py."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import flet as ft
import pytest

import main as app_main
from core.config import BG_PRINCIPAL, NOME_APLICACAO
from repositories.compra_repository import CompraRepository
from ui.components.splash_screen import (
    LARGURA_BARRA_ENERGIA_PX,
    SplashScreenP4Market,
)
from ui.views.carrinho_view import CarrinhoView


class _JanelaFalsa:
    """Simula propriedades basicas de dimensao da janela desktop no smoke test."""

    def __init__(self) -> None:
        """Inicializa dimensoes nulas."""
        self.width: int | None = None
        self.height: int | None = None


class _PaginaFalsa:
    """Stub minimo de ft.Page para validar a montagem inicial em main.py."""

    def __init__(self) -> None:
        """Inicializa estado da pagina simulada."""
        self.title: str = ""
        self.theme_mode: ft.ThemeMode | None = None
        self.theme: ft.Theme | None = None
        self.bgcolor: str | None = None
        self.padding: Any = None
        self.navigation_bar: ft.NavigationBar | None = None
        self.window: _JanelaFalsa = _JanelaFalsa()
        self.controles_adicionados: list[ft.Control] = []
        self.tarefas_agendadas: list[Callable[[], Awaitable[Any]]] = []
        self.atualizacoes: int = 0

    def add(self, *controls: ft.Control) -> None:
        """Registra controles adicionados a pagina."""
        self.controles_adicionados.extend(controls)

    def run_task(self, handler: Callable[[], Awaitable[Any]]) -> None:
        """Registra coroutine agendada via page.run_task."""
        self.tarefas_agendadas.append(handler)

    def update(self) -> None:
        """Contabiliza chamadas de atualizacao da pagina."""
        self.atualizacoes += 1


class TestSplashScreenP4Market:
    """Valida instanciacao, idempotencia e coreografia assincrona da Splash."""

    def test_instanciacao_e_validacao_duracao(self) -> None:
        """Instancia SplashScreenP4Market sem warnings e rejeita duracao <= 0."""
        splash = SplashScreenP4Market(on_concluir=lambda: None)
        assert isinstance(splash, ft.Container)
        assert splash.concluida is False

        with pytest.raises(ValueError):
            SplashScreenP4Market(on_concluir=lambda: None, duracao_total_ms=0)

    def test_idempotencia_callback_on_concluir(self) -> None:
        """Garante que pular e fim da animacao jamais disparam on_concluir duas vezes."""
        chamadas: list[int] = []
        splash = SplashScreenP4Market(
            on_concluir=lambda: chamadas.append(1),
            duracao_total_ms=20,
        )

        splash.pular()
        splash.pular()
        asyncio.run(splash.executar_animacao())

        assert splash.concluida is True
        assert len(chamadas) == 1

    def test_execucao_assincrona_acelerada_completa_todas_as_fases(self) -> None:
        """Executa coreografia completa em milissegundos validando transicoes finais."""
        concluido: list[bool] = []
        splash = SplashScreenP4Market(
            on_concluir=lambda: concluido.append(True),
            duracao_total_ms=25,
        )

        asyncio.run(splash.executar_animacao())

        assert splash.concluida is True
        assert concluido == [True]
        assert splash.opacity == 0.0
        assert splash._emblema_carrinho.offset == ft.Offset(0, 0)
        assert splash._emblema_carrinho.opacity == 1.0
        assert splash._bloco_marca.opacity == 1.0
        assert splash._preenchimento_barra.width == LARGURA_BARRA_ENERGIA_PX


class TestMontagemInicialMain:
    """Smoke test da inicializacao completa de main.py com Splash Screen."""

    def test_main_exibe_splash_sem_navbar_e_transiciona_para_carrinho(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Valida Splash em tela cheia na abertura e ativacao da NavigationBar ao concluir."""
        banco_temp = tmp_path / "main_splash_test.db"
        monkeypatch.setattr(app_main, "inicializar_banco", lambda: None)
        monkeypatch.setattr(
            app_main,
            "CompraRepository",
            lambda: CompraRepository(banco_temp),
        )

        pagina = _PaginaFalsa()
        app_main.main(pagina)  # type: ignore[arg-type]

        assert pagina.title == NOME_APLICACAO
        assert pagina.bgcolor == BG_PRINCIPAL
        assert pagina.theme_mode == ft.ThemeMode.DARK
        assert pagina.window.width == app_main.LARGURA_MOBILE_INICIAL
        assert pagina.window.height == app_main.ALTURA_MOBILE_INICIAL

        # Durante a splash, a NavigationBar deve permanecer oculta (None)
        assert pagina.navigation_bar is None
        assert len(pagina.controles_adicionados) == 1
        assert len(pagina.tarefas_agendadas) == 1

        area_segura = pagina.controles_adicionados[0]
        assert isinstance(area_segura, ft.SafeArea)
        assert area_segura.avoid_intrusions_top is True
        assert area_segura.avoid_intrusions_bottom is False
        assert area_segura.avoid_intrusions_left is True
        assert area_segura.avoid_intrusions_right is True
        assert area_segura.expand is True

        area_conteudo = area_segura.content
        assert isinstance(area_conteudo, ft.Container)
        assert isinstance(area_conteudo.content, SplashScreenP4Market)

        # Ao pular a splash, entra no CarrinhoView e exibe NavigationBar
        area_conteudo.content.pular()
        assert isinstance(area_conteudo.content, CarrinhoView)
        assert isinstance(pagina.navigation_bar, ft.NavigationBar)
        assert pagina.navigation_bar.selected_index == 0
        assert pagina.atualizacoes >= 1
