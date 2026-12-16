"""Ponto de entrada executavel do aplicativo mobile offline-first P4 Market."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Final

import flet as ft

from core.config import NOME_APLICACAO
from core.database import inicializar_banco
from models.configuracao import ModoTema, PreferenciasApp
from repositories.backup_repository import BackupRepository, ResumoRestauracao
from repositories.compra_repository import CompraRepository
from repositories.config_repository import ConfigRepository
from repositories.lista_repository import ListaRepository
from services.backup_json import (
    DadosBackupValidado,
    ler_arquivo_backup_json,
    listar_backups_json_locais,
    salvar_backup_json,
)
from ui.components.modal_configuracoes import criar_bottom_sheet_configuracoes
from ui.components.splash_screen import SplashScreenP4Market
from ui.theme import (
    PALETA_ESCURA,
    PaletaTema,
    definir_paleta_ativa,
    obter_paleta_ativa,
    obter_tema_flet,
    resolver_paleta,
)
from ui.views.carrinho_view import CarrinhoView
from ui.views.dashboard_view import DashboardView
from ui.views.lista_view import ListaView

LARGURA_MOBILE_INICIAL: Final[int] = 412
ALTURA_MOBILE_INICIAL: Final[int] = 860
ASSETS_DIR: Final[str] = "assets"


def criar_views_principais(
    repository: CompraRepository,
    obter_limiar_alerta: Callable[[], Decimal] | None = None,
    on_abrir_configuracoes: Callable[[], None] | None = None,
) -> tuple[CarrinhoView, DashboardView]:
    """Instancia CarrinhoView e DashboardView conectados de forma reativa.

    Mantem compatibilidade retroativa com testes que consomem a dupla principal.

    Args:
        repository: Instancia compartilhada de CompraRepository.
        obter_limiar_alerta: Callback opcional para obter o limiar de alerta.
        on_abrir_configuracoes: Callback opcional para abrir o painel de opcoes.

    Returns:
        Tupla contendo (CarrinhoView, DashboardView).
    """
    view_dashboard = DashboardView(
        repository=repository,
        on_abrir_configuracoes=on_abrir_configuracoes,
    )
    view_carrinho = CarrinhoView(
        repository=repository,
        on_compra_salva=view_dashboard.recarregar,
        obter_limiar_alerta=obter_limiar_alerta,
        on_abrir_configuracoes=on_abrir_configuracoes,
    )
    return view_carrinho, view_dashboard


def criar_conjunto_views(
    compra_repository: CompraRepository,
    lista_repository: ListaRepository,
    obter_limiar_alerta: Callable[[], Decimal] | None = None,
    on_abrir_configuracoes: Callable[[], None] | None = None,
) -> tuple[CarrinhoView, ListaView, DashboardView]:
    """Instancia CarrinhoView, ListaView e DashboardView sincronizados entre si."""
    view_carrinho, view_dashboard = criar_views_principais(
        repository=compra_repository,
        obter_limiar_alerta=obter_limiar_alerta,
        on_abrir_configuracoes=on_abrir_configuracoes,
    )
    view_lista = ListaView(
        lista_repository=lista_repository,
        compra_repository=compra_repository,
        on_item_adicionado_ao_carrinho=view_carrinho.recarregar_estado,
    )
    return view_carrinho, view_lista, view_dashboard


def criar_barra_navegacao(
    on_change: Callable[[ft.ControlEvent], None],
    paleta: PaletaTema | None = None,
) -> ft.NavigationBar:
    """Constroi a barra de navegacao inferior com Carrinho (0), Lista (1) e Dashboard (2)."""
    paleta_efetiva = paleta if paleta is not None else obter_paleta_ativa()
    return ft.NavigationBar(
        selected_index=0,
        bgcolor=paleta_efetiva.superficie_card,
        indicator_color=paleta_efetiva.roxo_suave_fundo,
        destinations=[
            ft.NavigationBarDestination(
                icon=ft.Icons.SHOPPING_CART_OUTLINED,
                selected_icon=ft.Icons.SHOPPING_CART,
                label="Carrinho",
            ),
            ft.NavigationBarDestination(
                icon=ft.Icons.FACT_CHECK_OUTLINED,
                selected_icon=ft.Icons.CHECKLIST_ROUNDED,
                label="Lista",
            ),
            ft.NavigationBarDestination(
                icon=ft.Icons.INSIGHTS_OUTLINED,
                selected_icon=ft.Icons.INSIGHTS,
                label="Dashboard",
            ),
        ],
        on_change=on_change,
    )


def _sistema_esta_escuro(page: ft.Page) -> bool:
    """Detecta se o brilho atual do sistema operacional e escuro."""
    brilho = getattr(page, "platform_brightness", None)
    return brilho != ft.Brightness.LIGHT


def main(page: ft.Page) -> None:
    """Configura tema dinamico, exibe Splash Screen e inicia a navegacao."""
    inicializar_banco()
    compra_repository = CompraRepository()
    lista_repository = ListaRepository(compra_repository.caminho_banco)
    config_repository = ConfigRepository(compra_repository.caminho_banco)
    backup_repository = BackupRepository(compra_repository.caminho_banco)

    preferencias_atuais: list[PreferenciasApp] = [
        config_repository.obter_preferencias()
    ]
    paleta_inicial = resolver_paleta(
        preferencias_atuais[0].modo_tema,
        sistema_escuro=_sistema_esta_escuro(page),
    )
    definir_paleta_ativa(paleta_inicial)

    page.title = NOME_APLICACAO
    page.theme_mode = (
        ft.ThemeMode.DARK if paleta_inicial.eh_escuro else ft.ThemeMode.LIGHT
    )
    page.theme = obter_tema_flet(paleta_inicial)
    page.dark_theme = obter_tema_flet(PALETA_ESCURA)
    page.bgcolor = paleta_inicial.bg_principal
    page.padding = ft.Padding.all(0)
    page.navigation_bar = None

    if getattr(page, "window", None) is not None:
        page.window.width = LARGURA_MOBILE_INICIAL
        page.window.height = ALTURA_MOBILE_INICIAL

    area_conteudo = ft.Container(
        expand=True,
        bgcolor=paleta_inicial.bg_principal,
    )

    def abrir_configuracoes() -> None:
        def ao_alterar_tema(novo_modo: ModoTema) -> None:
            config_repository.salvar_modo_tema(novo_modo)
            preferencias_atuais[0] = PreferenciasApp(
                modo_tema=novo_modo,
                limiar_alerta_orcamento=(
                    preferencias_atuais[0].limiar_alerta_orcamento
                ),
            )
            aplicar_preferencias_em_tela()

        def ao_alterar_limiar(novo_limiar: Decimal) -> None:
            config_repository.salvar_limiar_alerta(novo_limiar)
            preferencias_atuais[0] = PreferenciasApp(
                modo_tema=preferencias_atuais[0].modo_tema,
                limiar_alerta_orcamento=novo_limiar,
            )
            view_carrinho.recarregar_estado(atualizar_tela=False)
            page.update()

        def ao_exportar_backup() -> Path:
            sessoes, itens_por_sessao, itens_lista, prefs = (
                backup_repository.exportar_dados_completos()
            )
            return salvar_backup_json(
                sessoes=sessoes,
                itens_por_sessao=itens_por_sessao,
                itens_lista=itens_lista,
                preferencias=prefs,
            )

        def ao_confirmar_restauracao(
            dados: DadosBackupValidado,
        ) -> ResumoRestauracao:
            resumo = backup_repository.restaurar_dados_completos(dados)
            preferencias_atuais[0] = resumo.preferencias
            aplicar_preferencias_em_tela()
            return resumo

        sheet = criar_bottom_sheet_configuracoes(
            preferencias_atuais=preferencias_atuais[0],
            on_alterar_tema=ao_alterar_tema,
            on_alterar_limiar=ao_alterar_limiar,
            on_fechar=lambda: page.pop_dialog(),
            on_exportar_backup=ao_exportar_backup,
            on_listar_backups_locais=listar_backups_json_locais,
            on_carregar_backup_arquivo=ler_arquivo_backup_json,
            on_confirmar_restauracao=ao_confirmar_restauracao,
        )
        page.show_dialog(sheet)

    view_carrinho, view_lista, view_dashboard = criar_conjunto_views(
        compra_repository=compra_repository,
        lista_repository=lista_repository,
        obter_limiar_alerta=lambda: preferencias_atuais[
            0
        ].limiar_alerta_orcamento,
        on_abrir_configuracoes=abrir_configuracoes,
    )

    def ao_mudar_aba(evento: ft.ControlEvent) -> None:
        indice = evento.control.selected_index
        if indice == 0:
            view_carrinho.recarregar_estado(atualizar_tela=False)
            area_conteudo.content = view_carrinho
        elif indice == 1:
            view_lista.recarregar(atualizar_tela=False)
            area_conteudo.content = view_lista
        else:
            view_dashboard.recarregar(atualizar_tela=False)
            area_conteudo.content = view_dashboard
        area_conteudo.update()

    barra_navegacao = criar_barra_navegacao(
        on_change=ao_mudar_aba,
        paleta=paleta_inicial,
    )

    def aplicar_preferencias_em_tela() -> None:
        nova_paleta = resolver_paleta(
            preferencias_atuais[0].modo_tema,
            sistema_escuro=_sistema_esta_escuro(page),
        )
        definir_paleta_ativa(nova_paleta)

        page.theme_mode = (
            ft.ThemeMode.DARK if nova_paleta.eh_escuro else ft.ThemeMode.LIGHT
        )
        page.theme = obter_tema_flet(nova_paleta)
        page.bgcolor = nova_paleta.bg_principal
        area_conteudo.bgcolor = nova_paleta.bg_principal
        barra_navegacao.bgcolor = nova_paleta.superficie_card
        barra_navegacao.indicator_color = nova_paleta.roxo_suave_fundo

        view_carrinho.recarregar_estado(atualizar_tela=False)
        view_lista.recarregar(atualizar_tela=False)
        view_dashboard.recarregar(atualizar_tela=False)
        page.update()

    def ao_mudar_brilho_sistema(_evento: ft.ControlEvent) -> None:
        if preferencias_atuais[0].modo_tema == ModoTema.SISTEMA:
            aplicar_preferencias_em_tela()

    page.on_platform_brightness_change = ao_mudar_brilho_sistema

    def ao_concluir_splash() -> None:
        view_carrinho.recarregar_estado(atualizar_tela=False)
        area_conteudo.content = view_carrinho
        page.navigation_bar = barra_navegacao
        page.update()

    splash = SplashScreenP4Market(on_concluir=ao_concluir_splash)
    area_conteudo.content = splash

    area_segura = ft.SafeArea(
        content=area_conteudo,
        avoid_intrusions_top=True,
        avoid_intrusions_bottom=False,
        avoid_intrusions_left=True,
        avoid_intrusions_right=True,
        minimum_padding=ft.Padding.only(top=4),
        expand=True,
    )

    page.add(area_segura)
    page.run_task(splash.executar_animacao)


if __name__ == "__main__":
    ft.run(main, assets_dir=ASSETS_DIR)
