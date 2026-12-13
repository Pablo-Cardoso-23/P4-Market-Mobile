"""Componente de card de item no carrinho com ajuste rapido de quantidade."""

from __future__ import annotations

from collections.abc import Callable

import flet as ft

from models.item import ItemCompra, TipoPromocao, TipoUnidadeItem
from services.calculadora import formatar_brl, formatar_peso
from ui.theme import (
    ALTURA_ALVO_TOQUE_MINIMA,
    BORDA_SUTIL,
    ESPACAMENTO_SM,
    ESPACAMENTO_XS,
    RAIO_CHIP,
    ROXO_NEON,
    STATUS_ECONOMIA,
    STATUS_LIMITE,
    SUPERFICIE_ELEVADA,
    TAMANHO_CORPO,
    TAMANHO_LEGENDA,
    TAMANHO_SUBTITULO,
    TEXTO_PRIMARIO,
    TEXTO_SECUNDARIO,
    obter_decoracao_card,
)


def formatar_rotulo_promocao(item: ItemCompra) -> str | None:
    """Retorna texto curto descrevendo a promocao ativa do item, se houver."""
    if item.tipo_promocao == TipoPromocao.NENHUMA:
        return None

    if item.tipo_promocao == TipoPromocao.DESCONTO_PERCENTUAL:
        param = (item.parametro_promocao or "").replace(".", ",")
        return f"{param}% OFF"

    if item.tipo_promocao == TipoPromocao.PRECO_PROMOCIONAL:
        if item.parametro_promocao and item.parametro_promocao.isdigit():
            sufixo = (
                "/kg" if item.unidade == TipoUnidadeItem.QUILOGRAMA else ""
            )
            return f"Promo {formatar_brl(int(item.parametro_promocao))}{sufixo}"
        return "Preço promocional"

    if item.tipo_promocao == TipoPromocao.LEVE_X_PAGUE_Y:
        partes = (item.parametro_promocao or "").split(":")
        if len(partes) == 2:
            return f"Leve {partes[0]} Pague {partes[1]}"
        return "Leve X Pague Y"

    return None


class CardItemCarrinho(ft.Container):
    """Card padronizado exibindo dados do item, promocao e acoes ergonomicas."""

    def __init__(
        self,
        item: ItemCompra,
        on_alterar_quantidade: Callable[[ItemCompra, int], None],
        on_editar: Callable[[ItemCompra], None],
        on_excluir: Callable[[ItemCompra], None],
    ) -> None:
        """Constroi o card visual de um item registrado na sessao ativa.

        Args:
            item: Instancia de ItemCompra persistida na sessao.
            on_alterar_quantidade: Callback acionado com (item, nova_quantidade).
            on_editar: Callback acionado ao tocar no botao de edicao.
            on_excluir: Callback acionado ao tocar no botao de exclusao.
        """
        super().__init__(**obter_decoracao_card())
        self._item: ItemCompra = item

        rotulo_promo = formatar_rotulo_promocao(item)
        controles_badges: list[ft.Control] = []
        if rotulo_promo is not None:
            controles_badges.append(
                ft.Container(
                    content=ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.LOCAL_OFFER_OUTLINED,
                                size=13,
                                color=ROXO_NEON,
                            ),
                            ft.Text(
                                rotulo_promo,
                                size=TAMANHO_LEGENDA,
                                weight=ft.FontWeight.W_600,
                                color=TEXTO_PRIMARIO,
                            ),
                        ],
                        spacing=4,
                        tight=True,
                    ),
                    bgcolor=SUPERFICIE_ELEVADA,
                    border=ft.Border.all(1, BORDA_SUTIL),
                    border_radius=ft.BorderRadius.all(RAIO_CHIP),
                    padding=ft.Padding.symmetric(horizontal=8, vertical=4),
                )
            )

        if item.economia_centavos > 0:
            controles_badges.append(
                ft.Container(
                    content=ft.Text(
                        f"Economia {formatar_brl(item.economia_centavos)}",
                        size=TAMANHO_LEGENDA,
                        weight=ft.FontWeight.W_600,
                        color=STATUS_ECONOMIA,
                    ),
                    bgcolor=SUPERFICIE_ELEVADA,
                    border=ft.Border.all(1, STATUS_ECONOMIA),
                    border_radius=ft.BorderRadius.all(RAIO_CHIP),
                    padding=ft.Padding.symmetric(horizontal=8, vertical=4),
                )
            )

        por_peso = (
            item.unidade == TipoUnidadeItem.QUILOGRAMA
            and item.peso_gramas is not None
        )
        texto_preco_base = (
            f"Preço: {formatar_brl(item.preco_unitario_centavos)}/kg"
            if por_peso
            else f"Unitário: {formatar_brl(item.preco_unitario_centavos)}"
        )
        texto_volume = (
            formatar_peso(item.peso_gramas)
            if por_peso and item.peso_gramas is not None
            else f"{item.quantidade} un."
        )

        linha_superior = ft.Row(
            controls=[
                ft.Column(
                    controls=[
                        ft.Text(
                            item.nome,
                            size=TAMANHO_SUBTITULO,
                            weight=ft.FontWeight.W_600,
                            color=TEXTO_PRIMARIO,
                            max_lines=2,
                            overflow=ft.TextOverflow.ELLIPSIS,
                        ),
                        ft.Text(
                            texto_preco_base,
                            size=TAMANHO_LEGENDA,
                            color=TEXTO_SECUNDARIO,
                        ),
                    ],
                    spacing=2,
                    expand=True,
                ),
                ft.Column(
                    controls=[
                        ft.Text(
                            formatar_brl(item.subtotal_centavos),
                            size=TAMANHO_SUBTITULO + 1,
                            weight=ft.FontWeight.BOLD,
                            color=TEXTO_PRIMARIO,
                        ),
                        ft.Text(
                            texto_volume,
                            size=TAMANHO_LEGENDA,
                            color=TEXTO_SECUNDARIO,
                        ),
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.END,
                    spacing=2,
                ),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.START,
            spacing=ESPACAMENTO_SM,
        )

        controle_volume_inferior: ft.Control
        if por_peso and item.peso_gramas is not None:
            controle_volume_inferior = ft.Container(
                content=ft.Row(
                    controls=[
                        ft.Icon(
                            ft.Icons.SCALE_ROUNDED,
                            size=15,
                            color=ROXO_NEON,
                        ),
                        ft.Text(
                            formatar_peso(item.peso_gramas),
                            size=TAMANHO_CORPO - 1,
                            weight=ft.FontWeight.W_600,
                            color=TEXTO_PRIMARIO,
                        ),
                    ],
                    spacing=6,
                    tight=True,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                data="badge_peso_item",
                bgcolor=SUPERFICIE_ELEVADA,
                border=ft.Border.all(1, BORDA_SUTIL),
                border_radius=ft.BorderRadius.all(RAIO_CHIP),
                padding=ft.Padding.symmetric(horizontal=12, vertical=8),
            )
        else:
            botao_menos = ft.IconButton(
                icon=ft.Icons.REMOVE,
                icon_color=(
                    TEXTO_PRIMARIO if item.quantidade > 1 else TEXTO_SECUNDARIO
                ),
                disabled=item.quantidade <= 1,
                tooltip="Diminuir quantidade",
                width=ALTURA_ALVO_TOQUE_MINIMA,
                height=ALTURA_ALVO_TOQUE_MINIMA,
                on_click=lambda _e: on_alterar_quantidade(
                    item, item.quantidade - 1
                ),
            )
            botao_mais = ft.IconButton(
                icon=ft.Icons.ADD,
                icon_color=ROXO_NEON,
                tooltip="Aumentar quantidade",
                width=ALTURA_ALVO_TOQUE_MINIMA,
                height=ALTURA_ALVO_TOQUE_MINIMA,
                on_click=lambda _e: on_alterar_quantidade(
                    item, item.quantidade + 1
                ),
            )

            controle_volume_inferior = ft.Container(
                content=ft.Row(
                    controls=[
                        botao_menos,
                        ft.Text(
                            str(item.quantidade),
                            size=TAMANHO_CORPO,
                            weight=ft.FontWeight.BOLD,
                            color=TEXTO_PRIMARIO,
                            text_align=ft.TextAlign.CENTER,
                            width=28,
                        ),
                        botao_mais,
                    ],
                    spacing=0,
                    tight=True,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                bgcolor=SUPERFICIE_ELEVADA,
                border=ft.Border.all(1, BORDA_SUTIL),
                border_radius=ft.BorderRadius.all(RAIO_CHIP),
            )

        acoes_item = ft.Row(
            controls=[
                ft.IconButton(
                    icon=ft.Icons.EDIT_OUTLINED,
                    icon_color=TEXTO_SECUNDARIO,
                    tooltip="Editar item",
                    width=ALTURA_ALVO_TOQUE_MINIMA,
                    height=ALTURA_ALVO_TOQUE_MINIMA,
                    on_click=lambda _e: on_editar(item),
                ),
                ft.IconButton(
                    icon=ft.Icons.DELETE_OUTLINE,
                    icon_color=STATUS_LIMITE,
                    tooltip="Excluir item",
                    width=ALTURA_ALVO_TOQUE_MINIMA,
                    height=ALTURA_ALVO_TOQUE_MINIMA,
                    on_click=lambda _e: on_excluir(item),
                ),
            ],
            spacing=ESPACAMENTO_XS,
            tight=True,
        )

        linha_controles = ft.Row(
            controls=[controle_volume_inferior, acoes_item],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

        conteudo_coluna: list[ft.Control] = [linha_superior]
        if controles_badges:
            conteudo_coluna.append(
                ft.Row(
                    controls=controles_badges,
                    spacing=ESPACAMENTO_SM,
                    wrap=True,
                )
            )
        conteudo_coluna.append(linha_controles)

        self.content = ft.Column(
            controls=conteudo_coluna,
            spacing=ESPACAMENTO_SM,
            tight=True,
        )


__all__ = [
    "CardItemCarrinho",
    "formatar_rotulo_promocao",
]
