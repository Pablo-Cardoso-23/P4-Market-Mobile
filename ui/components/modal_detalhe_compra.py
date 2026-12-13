"""Modal somente leitura exibindo detalhes e itens de uma compra salva."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import flet as ft

from models.item import ItemCompra, TipoUnidadeItem
from models.sessao import SessaoCompra
from services.calculadora import formatar_brl, formatar_peso
from services.exportacao import gerar_resumo_texto_compra
from services.gamificacao import FeedbackGamificacao
from ui.components.card_item import formatar_rotulo_promocao
from ui.theme import (
    ALTURA_ALVO_TOQUE_MINIMA,
    BORDA_SUTIL,
    ESPACAMENTO_MD,
    ESPACAMENTO_SM,
    RAIO_BOTAO,
    RAIO_CARD,
    RAIO_CHIP,
    ROXO_NEON,
    STATUS_ECONOMIA,
    SUPERFICIE_CARD,
    SUPERFICIE_ELEVADA,
    TAMANHO_CORPO,
    TAMANHO_LEGENDA,
    TAMANHO_SUBTITULO,
    TAMANHO_TITULO_SECAO,
    TEXTO_PRIMARIO,
    TEXTO_SECUNDARIO,
    mapear_icone_gamificacao,
)


def formatar_data_hora_br(data_iso: str) -> str:
    """Formata timestamp ISO-8601 no padrao brasileiro 'DD/MM/YYYY HH:MM'."""
    instante = datetime.fromisoformat(data_iso)
    return instante.strftime("%d/%m/%Y %H:%M")


def _obter_pagina_controle(controle: ft.Control) -> ft.Page | None:
    """Retorna a pagina anexada ou None se o controle ainda estiver desanexado."""
    try:
        return controle.page
    except RuntimeError:
        return None


def _copiar_texto_clipboard(pagina: ft.Page | None, texto: str) -> None:
    """Envia texto para a area de transferencia usando ft.Clipboard do Flet 1.1.4."""
    if pagina is None or not hasattr(pagina, "run_task"):
        return

    async def _executar_copia() -> None:
        clipboard = ft.Clipboard()
        try:
            if clipboard.page is None:
                return
        except RuntimeError:
            return
        await clipboard.set(texto)

    pagina.run_task(_executar_copia)


def _linha_detalhe(
    rotulo: str,
    valor: str,
    cor_valor: str = TEXTO_PRIMARIO,
) -> ft.Row:
    """Constroi uma linha rotulo-valor para o cabecalho do modal."""
    return ft.Row(
        controls=[
            ft.Text(rotulo, size=TAMANHO_CORPO - 1, color=TEXTO_SECUNDARIO),
            ft.Text(
                valor,
                size=TAMANHO_CORPO - 1,
                weight=ft.FontWeight.BOLD,
                color=cor_valor,
            ),
        ],
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
    )


def _linha_item_comprado(item: ItemCompra) -> ft.Container:
    """Constroi card compacto somente leitura para um item do historico."""
    rotulo_promo = formatar_rotulo_promocao(item)
    if (
        item.unidade == TipoUnidadeItem.QUILOGRAMA
        and item.peso_gramas is not None
    ):
        subtitulo = (
            f"{formatar_peso(item.peso_gramas)} x "
            f"{formatar_brl(item.preco_unitario_centavos)}/kg"
        )
    else:
        subtitulo = (
            f"{item.quantidade}x {formatar_brl(item.preco_unitario_centavos)}"
        )
    if rotulo_promo:
        subtitulo = f"{subtitulo} | {rotulo_promo}"

    coluna_valores: list[ft.Control] = [
        ft.Text(
            formatar_brl(item.subtotal_centavos),
            size=TAMANHO_CORPO,
            weight=ft.FontWeight.BOLD,
            color=TEXTO_PRIMARIO,
        )
    ]
    if item.economia_centavos > 0:
        coluna_valores.append(
            ft.Text(
                f"-{formatar_brl(item.economia_centavos)}",
                size=TAMANHO_LEGENDA - 1,
                weight=ft.FontWeight.W_600,
                color=STATUS_ECONOMIA,
            )
        )

    return ft.Container(
        content=ft.Row(
            controls=[
                ft.Column(
                    controls=[
                        ft.Text(
                            item.nome,
                            size=TAMANHO_CORPO,
                            weight=ft.FontWeight.W_600,
                            color=TEXTO_PRIMARIO,
                            max_lines=2,
                            overflow=ft.TextOverflow.ELLIPSIS,
                        ),
                        ft.Text(
                            subtitulo,
                            size=TAMANHO_LEGENDA,
                            color=TEXTO_SECUNDARIO,
                        ),
                    ],
                    spacing=2,
                    expand=True,
                ),
                ft.Column(
                    controls=coluna_valores,
                    horizontal_alignment=ft.CrossAxisAlignment.END,
                    spacing=2,
                ),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=ESPACAMENTO_SM,
        ),
        bgcolor=SUPERFICIE_ELEVADA,
        border=ft.Border.all(1, BORDA_SUTIL),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.symmetric(horizontal=12, vertical=10),
    )


def criar_dialogo_detalhe_compra(
    sessao: SessaoCompra,
    itens: list[ItemCompra],
    feedback: FeedbackGamificacao,
    on_fechar: Callable[[], None],
) -> ft.AlertDialog:
    """Cria modal somente leitura com resumo, gamificacao e itens de uma compra.

    Args:
        sessao: Sessao salva selecionada no historico.
        itens: Itens da sessao carregados via CompraRepository.listar_itens_sessao.
        feedback: FeedbackGamificacao correspondente a sessao.
        on_fechar: Callback para fechar o modal.

    Returns:
        Instancia de ft.AlertDialog pronta para page.show_dialog.
    """
    data_ref = sessao.data_fim or sessao.data_inicio
    data_formatada = formatar_data_hora_br(data_ref)
    limite_texto = (
        formatar_brl(sessao.limite_centavos)
        if sessao.limite_centavos is not None
        else "Sem limite definido"
    )

    linhas_resumo: list[ft.Control] = [_linha_detalhe("Data", data_formatada)]
    if sessao.estabelecimento:
        linhas_resumo.append(
            _linha_detalhe("Estabelecimento", sessao.estabelecimento)
        )
    linhas_resumo.extend(
        [
            _linha_detalhe("Limite definido", limite_texto),
            _linha_detalhe(
                "Total gasto",
                formatar_brl(sessao.total_gasto_centavos),
            ),
            _linha_detalhe(
                "Economia em promoções",
                formatar_brl(sessao.total_economizado_centavos),
                cor_valor=(
                    STATUS_ECONOMIA
                    if sessao.total_economizado_centavos > 0
                    else TEXTO_SECUNDARIO
                ),
            ),
        ]
    )

    bloco_resumo = ft.Container(
        content=ft.Column(
            controls=linhas_resumo,
            spacing=6,
            tight=True,
        ),
        bgcolor=SUPERFICIE_ELEVADA,
        border=ft.Border.all(1, BORDA_SUTIL),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.all(12),
    )

    bloco_gamificacao = ft.Container(
        content=ft.Row(
            controls=[
                ft.Icon(
                    mapear_icone_gamificacao(feedback.icone_chave),
                    size=26,
                    color=feedback.cor_hex,
                ),
                ft.Column(
                    controls=[
                        ft.Text(
                            feedback.selo,
                            size=TAMANHO_LEGENDA,
                            weight=ft.FontWeight.BOLD,
                            color=feedback.cor_hex,
                        ),
                        ft.Text(
                            feedback.mensagem,
                            size=TAMANHO_LEGENDA,
                            color=TEXTO_SECUNDARIO,
                        ),
                    ],
                    spacing=2,
                    expand=True,
                ),
            ],
            spacing=ESPACAMENTO_SM,
            vertical_alignment=ft.CrossAxisAlignment.START,
        ),
        bgcolor=SUPERFICIE_ELEVADA,
        border=ft.Border.all(1, feedback.cor_hex),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.all(12),
    )

    controles_itens: list[ft.Control]
    if itens:
        controles_itens = [_linha_item_comprado(item) for item in itens]
    else:
        controles_itens = [
            ft.Text(
                "Nenhum item registrado nesta compra.",
                size=TAMANHO_CORPO - 1,
                color=TEXTO_SECUNDARIO,
            )
        ]

    icone_copiar = ft.Icon(
        ft.Icons.CONTENT_COPY_ROUNDED,
        size=18,
        color=ROXO_NEON,
    )
    texto_copiar = ft.Text(
        "Copiar resumo",
        size=TAMANHO_CORPO,
        weight=ft.FontWeight.W_600,
        color=TEXTO_PRIMARIO,
    )
    botao_copiar = ft.Container(
        content=ft.Row(
            controls=[icone_copiar, texto_copiar],
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=6,
        ),
        data="botao_copiar_resumo",
        height=ALTURA_ALVO_TOQUE_MINIMA,
        bgcolor=SUPERFICIE_ELEVADA,
        border=ft.Border.all(1, ROXO_NEON),
        border_radius=ft.BorderRadius.all(RAIO_BOTAO),
        padding=ft.Padding.symmetric(horizontal=ESPACAMENTO_MD),
        alignment=ft.Alignment.CENTER,
    )

    def ao_copiar_resumo(_evento: ft.ControlEvent) -> None:
        resumo = gerar_resumo_texto_compra(sessao, itens)
        pagina = _obter_pagina_controle(botao_copiar)
        _copiar_texto_clipboard(pagina, resumo)

        icone_copiar.name = ft.Icons.CHECK_ROUNDED
        icone_copiar.color = STATUS_ECONOMIA
        texto_copiar.value = "Resumo copiado"
        texto_copiar.color = STATUS_ECONOMIA
        botao_copiar.border = ft.Border.all(1, STATUS_ECONOMIA)
        if pagina is not None:
            botao_copiar.update()

    botao_copiar.on_click = ao_copiar_resumo

    botao_fechar = ft.FilledButton(
        content="Fechar",
        height=ALTURA_ALVO_TOQUE_MINIMA,
        on_click=lambda _e: on_fechar(),
        style=ft.ButtonStyle(bgcolor=ROXO_NEON, color=TEXTO_PRIMARIO),
    )

    return ft.AlertDialog(
        modal=False,
        scrollable=True,
        bgcolor=SUPERFICIE_CARD,
        shape=ft.RoundedRectangleBorder(radius=RAIO_CARD),
        title=ft.Text(
            "Detalhes da compra",
            size=TAMANHO_TITULO_SECAO,
            weight=ft.FontWeight.BOLD,
            color=TEXTO_PRIMARIO,
        ),
        content=ft.Column(
            controls=[
                bloco_resumo,
                bloco_gamificacao,
                ft.Text(
                    f"Itens comprados ({len(itens)})",
                    size=TAMANHO_SUBTITULO,
                    weight=ft.FontWeight.BOLD,
                    color=TEXTO_PRIMARIO,
                ),
                *controles_itens,
            ],
            spacing=ESPACAMENTO_SM,
            tight=True,
        ),
        actions=[botao_copiar, botao_fechar],
        actions_alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
    )


__all__ = [
    "criar_dialogo_detalhe_compra",
    "formatar_data_hora_br",
]
