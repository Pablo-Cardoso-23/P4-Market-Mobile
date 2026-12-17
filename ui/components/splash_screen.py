"""Splash Screen animada em estilo moderno futurista roxo neon para o P4 Market."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Final

import flet as ft

from ui.theme import (
    ESPACAMENTO_LG,
    ESPACAMENTO_MD,
    ESPACAMENTO_SM,
    TAMANHO_CORPO,
    TAMANHO_LEGENDA,
    gradiente_primario,
    obter_paleta_ativa,
)

DURACAO_PADRAO_SPLASH_MS: Final[int] = 1850
LARGURA_BARRA_ENERGIA_PX: Final[int] = 220


class SplashScreenP4Market(ft.Container):
    """Tela de abertura animada com emblema neon, marca P4 MARKET e toque para pular."""

    def __init__(
        self,
        on_concluir: Callable[[], None],
        duracao_total_ms: int = DURACAO_PADRAO_SPLASH_MS,
    ) -> None:
        """Constroi a Splash Screen pronta para executar a coreografia assincrona.

        Args:
            on_concluir: Callback idempotente invocado uma unica vez ao concluir
                ou pular a abertura.
            duracao_total_ms: Duracao total da sequencia em milissegundos
                (padrao 1850 ms; pode ser reduzida em testes automatizados).
        """
        if duracao_total_ms <= 0:
            raise ValueError("A duracao da splash screen deve ser maior que zero.")

        self._on_concluir: Callable[[], None] = on_concluir
        self._duracao_total_ms: int = duracao_total_ms
        self._concluida: bool = False
        paleta = obter_paleta_ativa()

        self._sombra_inicial = ft.BoxShadow(
            spread_radius=2,
            blur_radius=22,
            color=paleta.roxo_neon,
            offset=ft.Offset(0, 0),
        )
        self._sombra_pulso = ft.BoxShadow(
            spread_radius=7,
            blur_radius=38,
            color=paleta.roxo_neon,
            offset=ft.Offset(0, 0),
        )

        self._emblema_carrinho = ft.Container(
            content=ft.Icon(
                ft.Icons.SHOPPING_CART_ROUNDED,
                size=54,
                color=paleta.texto_sobre_primaria,
            ),
            width=112,
            height=112,
            border_radius=ft.BorderRadius.all(56),
            gradient=gradiente_primario(paleta),
            border=ft.Border.all(2, paleta.roxo_neon),
            shadow=self._sombra_inicial,
            alignment=ft.Alignment.CENTER,
            offset=ft.Offset(-0.6, 0),
            scale=ft.Scale(0.6),
            opacity=0.0,
            animate_offset=ft.Animation(450, ft.AnimationCurve.EASE_OUT_BACK),
            animate_scale=ft.Animation(450, ft.AnimationCurve.ELASTIC_OUT),
            animate_opacity=ft.Animation(350, ft.AnimationCurve.EASE_OUT),
            animate=ft.Animation(350, ft.AnimationCurve.EASE_IN_OUT),
        )

        self._bloco_marca = ft.Container(
            content=ft.Column(
                controls=[
                    ft.Text(
                        "P4 MARKET",
                        size=32,
                        weight=ft.FontWeight.BOLD,
                        color=paleta.texto_principal,
                        text_align=ft.TextAlign.CENTER,
                        style=ft.TextStyle(letter_spacing=4),
                    ),
                    ft.Text(
                        "Compras inteligentes, controle real",
                        size=TAMANHO_CORPO,
                        color=paleta.texto_secundario,
                        text_align=ft.TextAlign.CENTER,
                    ),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=6,
                tight=True,
            ),
            offset=ft.Offset(0, 0.35),
            opacity=0.0,
            animate_offset=ft.Animation(420, ft.AnimationCurve.EASE_OUT_CUBIC),
            animate_opacity=ft.Animation(420, ft.AnimationCurve.EASE_OUT),
        )

        self._preenchimento_barra = ft.Container(
            width=0,
            height=6,
            gradient=gradiente_primario(paleta),
            border_radius=ft.BorderRadius.all(6),
            animate=ft.Animation(500, ft.AnimationCurve.EASE_OUT_CUBIC),
        )

        self._trilho_barra = ft.Container(
            content=self._preenchimento_barra,
            width=LARGURA_BARRA_ENERGIA_PX,
            height=6,
            bgcolor=paleta.superficie_card,
            border=ft.Border.all(1, paleta.borda_sutil),
            border_radius=ft.BorderRadius.all(6),
            alignment=ft.Alignment.CENTER_LEFT,
            opacity=0.0,
            animate_opacity=ft.Animation(300, ft.AnimationCurve.EASE_OUT),
        )

        dica_pular = ft.Text(
            "Toque em qualquer lugar para pular",
            size=TAMANHO_LEGENDA,
            color=paleta.texto_secundario,
            text_align=ft.TextAlign.CENTER,
        )

        conteudo_central = ft.Column(
            controls=[
                ft.Container(expand=True),
                self._emblema_carrinho,
                ft.Container(height=ESPACAMENTO_MD),
                self._bloco_marca,
                ft.Container(height=ESPACAMENTO_LG),
                self._trilho_barra,
                ft.Container(expand=True),
                ft.Container(
                    content=dica_pular,
                    padding=ft.Padding.only(bottom=ESPACAMENTO_LG + ESPACAMENTO_SM),
                ),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            alignment=ft.MainAxisAlignment.CENTER,
            expand=True,
        )

        cor_centro_gradiente = (
            paleta.roxo_primario if paleta.eh_escuro else paleta.roxo_suave_fundo
        )
        super().__init__(
            content=conteudo_central,
            expand=True,
            alignment=ft.Alignment.CENTER,
            bgcolor=paleta.bg_principal,
            gradient=ft.RadialGradient(
                center=ft.Alignment.CENTER,
                radius=1.1,
                colors=[cor_centro_gradiente, paleta.bg_principal],
                stops=[0.0, 0.72],
            ),
            opacity=1.0,
            animate_opacity=ft.Animation(400, ft.AnimationCurve.EASE_OUT),
            on_click=self._ao_tocar_para_pular,
        )

    @property
    def concluida(self) -> bool:
        """Indica se a splash screen ja foi concluida ou pulada."""
        return self._concluida

    def _atualizar_seguro(self) -> bool:
        """Atualiza o controle apenas se estiver anexado a uma pagina ativa."""
        try:
            if self.page is None:
                return False
            self.update()
            return True
        except RuntimeError:
            return False

    def _finalizar(self) -> None:
        """Invoca o callback on_concluir de forma estritamente idempotente."""
        if self._concluida:
            return
        self._concluida = True
        self._on_concluir()

    def pular(self) -> None:
        """Encerra a splash imediatamente e libera a tela principal."""
        self._finalizar()

    def _ao_tocar_para_pular(self, _evento: ft.ControlEvent) -> None:
        """Handler de toque em qualquer area da splash para pular a abertura."""
        self.pular()

    def _ms_proporcional(self, milissegundos_base: int) -> float:
        """Converte duracao da fase base (1850 ms) para segundos proporcionais."""
        return (
            milissegundos_base * self._duracao_total_ms
        ) / (DURACAO_PADRAO_SPLASH_MS * 1000)

    async def executar_animacao(self) -> None:
        """Executa a coreografia em 3 fases e dispara on_concluir ao terminar."""
        try:
            if self._concluida:
                return

            # Pequeno frame inicial para garantir que o estado 0 seja renderizado
            await asyncio.sleep(self._ms_proporcional(40))
            if self._concluida:
                return

            # Fase 1 (0 ms -> 450 ms): entrada elastica do carrinho da esquerda
            self._emblema_carrinho.offset = ft.Offset(0, 0)
            self._emblema_carrinho.scale = ft.Scale(1.05)
            self._emblema_carrinho.opacity = 1.0
            self._atualizar_seguro()

            await asyncio.sleep(self._ms_proporcional(410))
            if self._concluida:
                return

            # Fase 2 (450 ms -> 950 ms): marca P4 MARKET, pulso neon e barra de energia
            self._emblema_carrinho.scale = ft.Scale(1.0)
            self._emblema_carrinho.shadow = self._sombra_pulso
            self._bloco_marca.offset = ft.Offset(0, 0)
            self._bloco_marca.opacity = 1.0
            self._trilho_barra.opacity = 1.0
            self._preenchimento_barra.width = LARGURA_BARRA_ENERGIA_PX
            self._atualizar_seguro()

            await asyncio.sleep(self._ms_proporcional(500))
            if self._concluida:
                return

            # Estabiliza pulso e mantem leitura breve ate 1450 ms
            self._emblema_carrinho.shadow = self._sombra_inicial
            self._atualizar_seguro()

            await asyncio.sleep(self._ms_proporcional(500))
            if self._concluida:
                return

            # Fase 3 (1450 ms -> 1850 ms): fade-out suave e conclusao
            self.opacity = 0.0
            self._atualizar_seguro()

            await asyncio.sleep(self._ms_proporcional(400))
            self._finalizar()
        except asyncio.CancelledError:
            return


__all__ = [
    "DURACAO_PADRAO_SPLASH_MS",
    "LARGURA_BARRA_ENERGIA_PX",
    "SplashScreenP4Market",
]
