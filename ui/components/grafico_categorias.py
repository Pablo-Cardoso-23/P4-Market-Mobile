"""Componente visual nativo de barras horizontais para Raio-X de Categorias."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Final

import flet as ft

from services.calculadora import formatar_brl
from services.categorias import (
    ItemRaioXCategoria,
    formatar_percentual_categoria_pt_br,
)
from ui.theme import (
    ESPACAMENTO_MD,
    ESPACAMENTO_SM,
    ESPACAMENTO_XS,
    PaletaTema,
    RAIO_CHIP,
    TAMANHO_CORPO,
    TAMANHO_LEGENDA,
    TAMANHO_SUBTITULO,
    definir_paleta_ativa,
    gradiente_primario,
    obter_decoracao_card,
    obter_paleta_ativa,
)

_ESCALA_FLEX_BARRA: Final[Decimal] = Decimal("1000")
_UNIDADE_FLEX: Final[Decimal] = Decimal("1")


def _calcular_flex_barra_horizontal(proporcao: Decimal) -> tuple[int, int]:
    """Converte proporcao Decimal [0, 1] em pesos inteiros de flex (soma 1000)."""
    preenchido = int(
        (proporcao * _ESCALA_FLEX_BARRA).quantize(
            _UNIDADE_FLEX, rounding=ROUND_HALF_UP
        )
    )
    preenchido_limitado = min(max(preenchido, 1), 1000)
    vazio = 1000 - preenchido_limitado
    return preenchido_limitado, vazio


class GraficoCategorias(ft.Container):
    """Card com barras horizontais proporcionais exibindo gastos por categoria."""

    def __init__(self, itens_raiox: list[ItemRaioXCategoria]) -> None:
        """Constroi o card do Raio-X por Categoria.

        Args:
            itens_raiox: Lista agregada e ordenada por calcular_raiox_categorias.
        """
        paleta = obter_paleta_ativa()
        super().__init__(
            data="grafico_categorias",
            **obter_decoracao_card(paleta=paleta),
        )
        self._itens_raiox: list[ItemRaioXCategoria] = list(itens_raiox)
        self.content = self._construir_conteudo()

    @property
    def itens_raiox(self) -> list[ItemRaioXCategoria]:
        """Retorna copia dos itens de Raio-X atualmente renderizados."""
        return list(self._itens_raiox)

    def _obter_pagina(self) -> ft.Page | None:
        """Retorna a pagina anexada ou None se o controle estiver desanexado."""
        try:
            return self.page
        except RuntimeError:
            return None

    def atualizar(
        self,
        itens_raiox: list[ItemRaioXCategoria],
        atualizar_tela: bool = True,
    ) -> None:
        """Atualiza os dados do Raio-X e reconstroi as barras horizontais."""
        paleta = obter_paleta_ativa()
        self.bgcolor = paleta.superficie_card
        self.border = ft.Border.all(1, paleta.borda_sutil)
        self._itens_raiox = list(itens_raiox)
        self.content = self._construir_conteudo()
        if atualizar_tela and self._obter_pagina() is not None:
            self.update()

    def aplicar_tema(
        self,
        paleta: PaletaTema | None = None,
        atualizar_tela: bool = True,
    ) -> None:
        """Re-aplica as cores da PaletaTema ativa nas barras e rotulos."""
        if paleta is not None:
            definir_paleta_ativa(paleta)
        self.atualizar(self._itens_raiox, atualizar_tela=atualizar_tela)

    def _construir_conteudo(self) -> ft.Column:
        """Monta cabecalho, lista de barras horizontais ou estado vazio."""
        paleta = obter_paleta_ativa()
        qtd_cats = len(self._itens_raiox)
        if qtd_cats == 0:
            subtitulo = "Sem gastos categorizados no período"
        elif qtd_cats == 1:
            subtitulo = "1 categoria com gastos no período"
        else:
            subtitulo = f"{qtd_cats} categorias com gastos no período"

        cabecalho = ft.Column(
            controls=[
                ft.Text(
                    "Raio-X por Categoria",
                    size=TAMANHO_SUBTITULO,
                    weight=ft.FontWeight.BOLD,
                    color=paleta.texto_principal,
                ),
                ft.Text(
                    subtitulo,
                    size=TAMANHO_LEGENDA,
                    color=paleta.texto_secundario,
                ),
            ],
            spacing=2,
            tight=True,
        )

        if not self._itens_raiox:
            estado_vazio = ft.Container(
                content=ft.Text(
                    "Nenhum item comprado neste período para exibir a distribuição.",
                    size=TAMANHO_CORPO - 1,
                    color=paleta.texto_secundario,
                    text_align=ft.TextAlign.CENTER,
                ),
                bgcolor=paleta.superficie_elevada,
                border=ft.Border.all(1, paleta.borda_sutil),
                border_radius=ft.BorderRadius.all(RAIO_CHIP),
                padding=ft.Padding.all(ESPACAMENTO_MD),
                alignment=ft.Alignment.CENTER,
            )
            return ft.Column(
                controls=[cabecalho, estado_vazio],
                spacing=ESPACAMENTO_MD,
                tight=True,
            )

        linhas_barras: list[ft.Control] = []
        for indice, item_rx in enumerate(self._itens_raiox):
            eh_lider = indice == 0
            rotulo_itens = (
                "1 item"
                if item_rx.quantidade_itens == 1
                else f"{item_rx.quantidade_itens} itens"
            )
            perc_fmt = formatar_percentual_categoria_pt_br(item_rx.percentual)
            valor_fmt = formatar_brl(item_rx.total_centavos)

            flex_cheio, flex_vazio = _calcular_flex_barra_horizontal(
                item_rx.proporcao_barra
            )
            segmentos: list[ft.Control] = [
                ft.Container(
                    expand=flex_cheio,
                    height=8,
                    gradient=gradiente_primario(paleta) if eh_lider else None,
                    bgcolor=None if eh_lider else paleta.roxo_neon,
                    border_radius=ft.BorderRadius.all(6),
                    data=f"barra_categoria:{item_rx.categoria.value}",
                )
            ]
            if flex_vazio > 0:
                segmentos.append(
                    ft.Container(expand=flex_vazio, height=8)
                )

            trilho = ft.Container(
                content=ft.Row(controls=segmentos, spacing=0),
                height=8,
                bgcolor=paleta.superficie_elevada,
                border=ft.Border.all(1, paleta.borda_sutil),
                border_radius=ft.BorderRadius.all(6),
            )

            linhas_barras.append(
                ft.Column(
                    controls=[
                        ft.Row(
                            controls=[
                                ft.Row(
                                    controls=[
                                        ft.Text(
                                            item_rx.rotulo,
                                            size=TAMANHO_CORPO,
                                            weight=(
                                                ft.FontWeight.BOLD
                                                if eh_lider
                                                else ft.FontWeight.W_600
                                            ),
                                            color=paleta.texto_principal,
                                        ),
                                        ft.Text(
                                            f"({rotulo_itens})",
                                            size=TAMANHO_LEGENDA - 1,
                                            color=paleta.texto_secundario,
                                        ),
                                    ],
                                    spacing=6,
                                    tight=True,
                                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                ),
                                ft.Row(
                                    controls=[
                                        ft.Text(
                                            valor_fmt,
                                            size=TAMANHO_CORPO,
                                            weight=ft.FontWeight.BOLD,
                                            color=paleta.texto_principal,
                                        ),
                                        ft.Text(
                                            perc_fmt,
                                            size=TAMANHO_LEGENDA,
                                            weight=ft.FontWeight.W_600,
                                            color=(
                                                paleta.roxo_neon
                                                if eh_lider
                                                else paleta.texto_secundario
                                            ),
                                        ),
                                    ],
                                    spacing=6,
                                    tight=True,
                                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                ),
                            ],
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        trilho,
                    ],
                    spacing=ESPACAMENTO_XS,
                    tight=True,
                    data=f"linha_raiox:{item_rx.categoria.value}",
                )
            )

        return ft.Column(
            controls=[
                cabecalho,
                ft.Column(
                    controls=linhas_barras,
                    spacing=ESPACAMENTO_SM + 2,
                    tight=True,
                ),
            ],
            spacing=ESPACAMENTO_MD,
            tight=True,
        )


__all__ = ["GraficoCategorias"]
