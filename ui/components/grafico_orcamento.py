"""Componente grafico nativo em Flet para comparativo Orcado vs. Realizado."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Final

import flet as ft

from models.sessao import SessaoCompra
from services.calculadora import formatar_brl
from services.gamificacao import avaliar_orcamento_atual
from ui.theme import (
    ESPACAMENTO_MD,
    ESPACAMENTO_SM,
    PaletaTema,
    RAIO_CHIP,
    TAMANHO_CORPO,
    TAMANHO_LEGENDA,
    TAMANHO_SUBTITULO,
    adaptar_cor_status,
    obter_decoracao_card,
    obter_paleta_ativa,
)

MAXIMO_COMPRAS_GRAFICO: Final[int] = 6
ALTURA_MAXIMA_BARRAS_PX: Final[int] = 120
ALTURA_MINIMA_BARRA_NAO_ZERO_PX: Final[int] = 6
_UNIDADE_INTEIRA: Final[Decimal] = Decimal("1")


def formatar_data_curta_br(data_iso: str) -> str:
    """Converte timestamp ISO-8601 em rotulo compacto 'DD/MM'."""
    instante = datetime.fromisoformat(data_iso)
    return instante.strftime("%d/%m")


def _proporcao_para_pixels(
    valor_centavos: int,
    referencia_maxima_centavos: int,
    altura_maxima_px: int,
) -> int:
    """Calcula altura proporcional em pixels inteiros usando Decimal (ROUND_HALF_UP)."""
    if valor_centavos <= 0 or referencia_maxima_centavos <= 0:
        return 0

    pixels_dec = (
        (Decimal(valor_centavos) * Decimal(altura_maxima_px))
        / Decimal(referencia_maxima_centavos)
    ).quantize(_UNIDADE_INTEIRA, rounding=ROUND_HALF_UP)
    pixels = int(pixels_dec)
    return max(ALTURA_MINIMA_BARRA_NAO_ZERO_PX, min(pixels, altura_maxima_px))


def calcular_alturas_grafico(
    sessoes: list[SessaoCompra],
    altura_maxima_px: int = ALTURA_MAXIMA_BARRAS_PX,
) -> list[tuple[SessaoCompra, int, int | None]]:
    """Seleciona ate as 6 compras mais recentes em ordem cronologica e calcula barras.

    Args:
        sessoes: Sessoes salvas no periodo filtrado.
        altura_maxima_px: Altura maxima em pixels das barras do grafico.

    Returns:
        Lista de tuplas (sessao, altura_realizado_px, altura_orcado_px_ou_None)
        ordenadas da compra mais antiga para a mais recente.
    """
    if not sessoes:
        return []

    ordenadas = sorted(
        sessoes,
        key=lambda s: (s.data_fim or s.data_inicio, s.id or 0),
    )
    recentes = ordenadas[-MAXIMO_COMPRAS_GRAFICO:]

    maior_valor = max(
        max(s.total_gasto_centavos, s.limite_centavos or 0)
        for s in recentes
    )

    resultado: list[tuple[SessaoCompra, int, int | None]] = []
    for sessao in recentes:
        altura_realizado = _proporcao_para_pixels(
            sessao.total_gasto_centavos,
            maior_valor,
            altura_maxima_px,
        )
        altura_orcado: int | None = None
        if sessao.limite_centavos is not None:
            altura_orcado = _proporcao_para_pixels(
                sessao.limite_centavos,
                maior_valor,
                altura_maxima_px,
            )
        resultado.append((sessao, altura_realizado, altura_orcado))

    return resultado


def _item_legenda(
    cor: str,
    texto: str,
    paleta: PaletaTema,
    borda: str | None = None,
) -> ft.Row:
    """Constroi indicador circular e rotulo para a legenda do grafico."""
    return ft.Row(
        controls=[
            ft.Container(
                width=10,
                height=10,
                border_radius=ft.BorderRadius.all(5),
                bgcolor=cor,
                border=ft.Border.all(1, borda) if borda else None,
            ),
            ft.Text(texto, size=TAMANHO_LEGENDA - 1, color=paleta.texto_secundario),
        ],
        spacing=4,
        tight=True,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )


class GraficoOrcamento(ft.Container):
    """Card comparativo nativo em Flet exibindo Orcado vs. Realizado em barras."""

    def __init__(self, sessoes: list[SessaoCompra]) -> None:
        """Constroi o grafico comparativo para as ultimas compras do periodo.

        Args:
            sessoes: Lista de sessoes salvas filtradas pelo periodo ativo.
        """
        paleta = obter_paleta_ativa()
        super().__init__(**obter_decoracao_card(paleta=paleta))
        self._sessoes: list[SessaoCompra] = list(sessoes)
        self.content = self._construir_conteudo()

    def atualizar(
        self,
        sessoes: list[SessaoCompra],
        atualizar_tela: bool = True,
    ) -> None:
        """Atualiza as barras do grafico quando o periodo ou historico mudar."""
        paleta = obter_paleta_ativa()
        self.bgcolor = paleta.superficie_card
        self.border = ft.Border.all(1, paleta.borda_sutil)
        self._sessoes = list(sessoes)
        self.content = self._construir_conteudo()
        if atualizar_tela and self._obter_pagina() is not None:
            self.update()

    def _obter_pagina(self) -> ft.Page | None:
        """Retorna a pagina anexada ou None se o controle ainda estiver desanexado."""
        try:
            return self.page
        except RuntimeError:
            return None

    def _construir_conteudo(self) -> ft.Column:
        """Monta cabecalho, legenda e area de barras ou estado vazio."""
        paleta = obter_paleta_ativa()
        cabecalho = ft.Column(
            controls=[
                ft.Text(
                    "Orçado vs. Realizado",
                    size=TAMANHO_SUBTITULO,
                    weight=ft.FontWeight.BOLD,
                    color=paleta.texto_principal,
                ),
                ft.Row(
                    controls=[
                        _item_legenda(
                            paleta.roxo_primario,
                            "Orçado",
                            paleta,
                            borda=paleta.borda_sutil,
                        ),
                        _item_legenda(paleta.status_economia, "Seguro", paleta),
                        _item_legenda(paleta.status_alerta, "Atenção", paleta),
                        _item_legenda(paleta.status_limite, "Excedido", paleta),
                        _item_legenda(paleta.roxo_neon, "Sem limite", paleta),
                    ],
                    spacing=ESPACAMENTO_SM,
                    wrap=True,
                ),
            ],
            spacing=6,
            tight=True,
        )

        barras_calculadas = calcular_alturas_grafico(self._sessoes)
        if not barras_calculadas:
            estado_vazio = ft.Container(
                content=ft.Text(
                    "Sem compras salvas neste período para exibir o comparativo.",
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

        colunas_compras: list[ft.Control] = []
        for sessao, alt_realizado, alt_orcado in barras_calculadas:
            status = avaliar_orcamento_atual(
                total_gasto_centavos=sessao.total_gasto_centavos,
                limite_centavos=sessao.limite_centavos,
            )
            cor_realizado = adaptar_cor_status(status.cor_hex, paleta)
            data_ref = sessao.data_fim or sessao.data_inicio
            rotulo_data = formatar_data_curta_br(data_ref)
            realizado_fmt = formatar_brl(sessao.total_gasto_centavos)
            orcado_fmt = (
                formatar_brl(sessao.limite_centavos)
                if sessao.limite_centavos is not None
                else "Sem limite"
            )
            dica_completa = (
                f"{rotulo_data} | Realizado: {realizado_fmt} | Orçado: {orcado_fmt}"
            )

            if alt_orcado is not None:
                barra_orcado = ft.Container(
                    width=13,
                    height=alt_orcado,
                    bgcolor=paleta.roxo_primario,
                    border=ft.Border.all(1, paleta.borda_sutil),
                    border_radius=ft.BorderRadius.only(top_left=5, top_right=5),
                    tooltip=f"Orçado: {orcado_fmt}",
                )
            else:
                barra_orcado = ft.Container(
                    width=13,
                    height=4,
                    bgcolor=paleta.borda_sutil,
                    border_radius=ft.BorderRadius.only(top_left=3, top_right=3),
                    tooltip="Sem limite definido",
                )

            barra_realizado = ft.Container(
                width=13,
                height=alt_realizado,
                bgcolor=cor_realizado,
                border_radius=ft.BorderRadius.only(top_left=5, top_right=5),
                tooltip=f"Realizado: {realizado_fmt}",
            )

            par_barras = ft.Container(
                content=ft.Row(
                    controls=[barra_orcado, barra_realizado],
                    spacing=4,
                    alignment=ft.MainAxisAlignment.CENTER,
                    vertical_alignment=ft.CrossAxisAlignment.END,
                ),
                height=ALTURA_MAXIMA_BARRAS_PX,
                alignment=ft.Alignment.BOTTOM_CENTER,
            )

            coluna_item = ft.Container(
                content=ft.Column(
                    controls=[
                        par_barras,
                        ft.Text(
                            rotulo_data,
                            size=TAMANHO_LEGENDA - 1,
                            weight=ft.FontWeight.W_600,
                            color=paleta.texto_principal,
                            text_align=ft.TextAlign.CENTER,
                        ),
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=6,
                    tight=True,
                ),
                tooltip=dica_completa,
                expand=True,
            )
            colunas_compras.append(coluna_item)

        area_grafico = ft.Container(
            content=ft.Column(
                controls=[
                    ft.Row(
                        controls=colunas_compras,
                        alignment=ft.MainAxisAlignment.SPACE_EVENLY,
                        vertical_alignment=ft.CrossAxisAlignment.END,
                        spacing=4,
                    ),
                    ft.Divider(height=1, color=paleta.borda_sutil),
                ],
                spacing=4,
                tight=True,
            ),
            bgcolor=paleta.superficie_elevada,
            border=ft.Border.all(1, paleta.borda_sutil),
            border_radius=ft.BorderRadius.all(RAIO_CHIP),
            padding=ft.Padding.only(
                left=ESPACAMENTO_SM,
                right=ESPACAMENTO_SM,
                top=ESPACAMENTO_MD,
                bottom=ESPACAMENTO_SM,
            ),
        )

        return ft.Column(
            controls=[cabecalho, area_grafico],
            spacing=ESPACAMENTO_SM,
            tight=True,
        )


__all__ = [
    "ALTURA_MAXIMA_BARRAS_PX",
    "MAXIMO_COMPRAS_GRAFICO",
    "GraficoOrcamento",
    "calcular_alturas_grafico",
    "formatar_data_curta_br",
]
