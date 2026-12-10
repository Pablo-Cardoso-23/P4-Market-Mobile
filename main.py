"""Ponto de entrada executavel do aplicativo mobile offline-first P4 Market."""

from __future__ import annotations

from typing import Final

import flet as ft

from core.config import BG_PRINCIPAL, BORDA_SUTIL, NOME_APLICACAO, ROXO_NEON, SUPERFICIE_CARD
from core.database import inicializar_banco
from repositories.compra_repository import CompraRepository
from ui.theme import (
    ESPACAMENTO_LG,
    ESPACAMENTO_MD,
    ESPACAMENTO_SM,
    RAIO_CARD,
    SUPERFICIE_ELEVADA,
    TAMANHO_CORPO,
    TAMANHO_TITULO_SECAO,
    TEXTO_PRIMARIO,
    TEXTO_SECUNDARIO,
    obter_tema_flet,
)
from ui.views.carrinho_view import CarrinhoView

LARGURA_MOBILE_INICIAL: Final[int] = 412
ALTURA_MOBILE_INICIAL: Final[int] = 860


def criar_placeholder_dashboard() -> ft.Container:
    """Cria a tela provisoria do Dashboard analitico para a Etapa 4."""
    return ft.Container(
        content=ft.Column(
            controls=[
                ft.Container(
                    content=ft.Icon(
                        ft.Icons.INSIGHTS,
                        size=44,
                        color=ROXO_NEON,
                    ),
                    width=80,
                    height=80,
                    border_radius=ft.BorderRadius.all(40),
                    bgcolor=SUPERFICIE_ELEVADA,
                    border=ft.Border.all(1, BORDA_SUTIL),
                    alignment=ft.Alignment.CENTER,
                ),
                ft.Text(
                    "Dashboard Analitico",
                    size=TAMANHO_TITULO_SECAO + 2,
                    weight=ft.FontWeight.BOLD,
                    color=TEXTO_PRIMARIO,
                    text_align=ft.TextAlign.CENTER,
                ),
                ft.Text(
                    "Historico de compras salvas, ticket medio, economia "
                    "acumulada e adesao ao orcamento serao exibidos aqui na Etapa 4.",
                    size=TAMANHO_CORPO,
                    color=TEXTO_SECUNDARIO,
                    text_align=ft.TextAlign.CENTER,
                ),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=ESPACAMENTO_SM,
        ),
        bgcolor=SUPERFICIE_CARD,
        border=ft.Border.all(1, BORDA_SUTIL),
        border_radius=ft.BorderRadius.all(RAIO_CARD),
        padding=ft.Padding.all(ESPACAMENTO_LG),
        margin=ft.Margin.all(ESPACAMENTO_MD),
        alignment=ft.Alignment.CENTER,
        expand=True,
    )


def main(page: ft.Page) -> None:
    """Inicializa persistencia local, tema Dark Mode e navegacao principal."""
    inicializar_banco()

    page.title = NOME_APLICACAO
    page.theme_mode = ft.ThemeMode.DARK
    page.theme = obter_tema_flet()
    page.bgcolor = BG_PRINCIPAL
    page.padding = ft.Padding.all(0)

    if getattr(page, "window", None) is not None:
        page.window.width = LARGURA_MOBILE_INICIAL
        page.window.height = ALTURA_MOBILE_INICIAL

    repository = CompraRepository()

    def ao_salvar_compra() -> None:
        """Hook reservado para atualizar o Dashboard na Etapa 4."""
        return None

    view_carrinho = CarrinhoView(
        repository=repository,
        on_compra_salva=ao_salvar_compra,
    )
    view_dashboard = criar_placeholder_dashboard()

    area_conteudo = ft.Container(
        content=view_carrinho,
        expand=True,
        bgcolor=BG_PRINCIPAL,
    )

    def ao_mudar_aba(evento: ft.ControlEvent) -> None:
        indice = evento.control.selected_index
        if indice == 0:
            view_carrinho.recarregar_estado(atualizar_tela=False)
            area_conteudo.content = view_carrinho
        else:
            area_conteudo.content = view_dashboard
        area_conteudo.update()

    page.navigation_bar = ft.NavigationBar(
        selected_index=0,
        bgcolor=SUPERFICIE_CARD,
        indicator_color=BORDA_SUTIL,
        destinations=[
            ft.NavigationBarDestination(
                icon=ft.Icons.SHOPPING_CART_OUTLINED,
                selected_icon=ft.Icons.SHOPPING_CART,
                label="Carrinho",
            ),
            ft.NavigationBarDestination(
                icon=ft.Icons.INSIGHTS_OUTLINED,
                selected_icon=ft.Icons.INSIGHTS,
                label="Dashboard",
            ),
        ],
        on_change=ao_mudar_aba,
    )

    page.add(area_conteudo)


if __name__ == "__main__":
    ft.run(main)
