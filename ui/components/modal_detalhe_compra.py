"""Modal somente leitura exibindo detalhes e itens de uma compra salva."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import flet as ft

from models.item import ItemCompra, TipoUnidadeItem
from models.sessao import SessaoCompra
from services.calculadora import formatar_brl, formatar_peso
from services.categorias import obter_rotulo_categoria
from services.exportacao import gerar_resumo_texto_compra
from services.gamificacao import FeedbackGamificacao
from ui.components.card_item import formatar_rotulo_promocao
from ui.theme import (
    ALTURA_ALVO_TOQUE_MINIMA,
    ESPACAMENTO_MD,
    ESPACAMENTO_SM,
    PaletaTema,
    RAIO_BOTAO,
    RAIO_CARD,
    RAIO_CHIP,
    TAMANHO_CORPO,
    TAMANHO_LEGENDA,
    TAMANHO_SUBTITULO,
    TAMANHO_TITULO_SECAO,
    adaptar_cor_status,
    mapear_icone_gamificacao,
    obter_paleta_ativa,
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
    paleta: PaletaTema,
    cor_valor: str | None = None,
) -> ft.Row:
    """Constroi uma linha rotulo-valor para o cabecalho do modal."""
    cor_efetiva = cor_valor if cor_valor is not None else paleta.texto_principal
    return ft.Row(
        controls=[
            ft.Text(rotulo, size=TAMANHO_CORPO - 1, color=paleta.texto_secundario),
            ft.Text(
                valor,
                size=TAMANHO_CORPO - 1,
                weight=ft.FontWeight.BOLD,
                color=cor_efetiva,
            ),
        ],
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
    )


def _linha_item_comprado(item: ItemCompra, paleta: PaletaTema) -> ft.Container:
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
    rotulo_cat = obter_rotulo_categoria(item.categoria)
    subtitulo = f"{rotulo_cat} | {subtitulo}"
    if rotulo_promo:
        subtitulo = f"{subtitulo} | {rotulo_promo}"

    coluna_valores: list[ft.Control] = [
        ft.Text(
            formatar_brl(item.subtotal_centavos),
            size=TAMANHO_CORPO,
            weight=ft.FontWeight.BOLD,
            color=paleta.texto_principal,
        )
    ]
    if item.economia_centavos > 0:
        coluna_valores.append(
            ft.Text(
                f"-{formatar_brl(item.economia_centavos)}",
                size=TAMANHO_LEGENDA - 1,
                weight=ft.FontWeight.W_600,
                color=paleta.status_economia,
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
                            color=paleta.texto_principal,
                            max_lines=2,
                            overflow=ft.TextOverflow.ELLIPSIS,
                        ),
                        ft.Text(
                            subtitulo,
                            size=TAMANHO_LEGENDA,
                            color=paleta.texto_secundario,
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
        bgcolor=paleta.superficie_elevada,
        border=ft.Border.all(1, paleta.borda_sutil),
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
    paleta = obter_paleta_ativa()
    data_ref = sessao.data_fim or sessao.data_inicio
    data_formatada = formatar_data_hora_br(data_ref)
    limite_texto = (
        formatar_brl(sessao.limite_centavos)
        if sessao.limite_centavos is not None
        else "Sem limite definido"
    )

    linhas_resumo: list[ft.Control] = [_linha_detalhe("Data", data_formatada, paleta)]
    if sessao.estabelecimento:
        linhas_resumo.append(
            _linha_detalhe("Estabelecimento", sessao.estabelecimento, paleta)
        )
    linhas_resumo.extend(
        [
            _linha_detalhe("Limite definido", limite_texto, paleta),
            _linha_detalhe(
                "Total gasto",
                formatar_brl(sessao.total_gasto_centavos),
                paleta,
            ),
            *(
                [
                    _linha_detalhe(
                        (
                            "Desconto no caixa"
                            if sessao.ajuste_caixa_centavos < 0
                            else "Acréscimo no caixa"
                        ),
                        (
                            f"-{formatar_brl(abs(sessao.ajuste_caixa_centavos))}"
                            if sessao.ajuste_caixa_centavos < 0
                            else f"+{formatar_brl(sessao.ajuste_caixa_centavos)}"
                        ),
                        paleta,
                        cor_valor=(
                            paleta.status_economia
                            if sessao.ajuste_caixa_centavos < 0
                            else paleta.status_alerta
                        ),
                    )
                ]
                if sessao.ajuste_caixa_centavos != 0
                else []
            ),
            _linha_detalhe(
                "Economia em promoções",
                formatar_brl(sessao.total_economizado_centavos),
                paleta,
                cor_valor=(
                    paleta.status_economia
                    if sessao.total_economizado_centavos > 0
                    else paleta.texto_secundario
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
        bgcolor=paleta.superficie_elevada,
        border=ft.Border.all(1, paleta.borda_sutil),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.all(12),
    )

    cor_feedback = adaptar_cor_status(feedback.cor_hex, paleta)
    bloco_gamificacao = ft.Container(
        content=ft.Row(
            controls=[
                ft.Icon(
                    mapear_icone_gamificacao(feedback.icone_chave),
                    size=26,
                    color=cor_feedback,
                ),
                ft.Column(
                    controls=[
                        ft.Text(
                            feedback.selo,
                            size=TAMANHO_LEGENDA,
                            weight=ft.FontWeight.BOLD,
                            color=cor_feedback,
                        ),
                        ft.Text(
                            feedback.mensagem,
                            size=TAMANHO_LEGENDA,
                            color=paleta.texto_secundario,
                        ),
                    ],
                    spacing=2,
                    expand=True,
                ),
            ],
            spacing=ESPACAMENTO_SM,
            vertical_alignment=ft.CrossAxisAlignment.START,
        ),
        bgcolor=paleta.superficie_elevada,
        border=ft.Border.all(1, cor_feedback),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.all(12),
    )

    controles_itens: list[ft.Control]
    if itens:
        controles_itens = [_linha_item_comprado(item, paleta) for item in itens]
    else:
        controles_itens = [
            ft.Text(
                "Nenhum item registrado nesta compra.",
                size=TAMANHO_CORPO - 1,
                color=paleta.texto_secundario,
            )
        ]

    icone_copiar = ft.Icon(
        ft.Icons.CONTENT_COPY_ROUNDED,
        size=18,
        color=paleta.roxo_neon,
    )
    texto_copiar = ft.Text(
        "Copiar resumo",
        size=TAMANHO_CORPO,
        weight=ft.FontWeight.W_600,
        color=paleta.texto_principal,
    )
    botao_copiar = ft.Container(
        content=ft.Row(
            controls=[icone_copiar, texto_copiar],
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=6,
        ),
        data="botao_copiar_resumo",
        height=ALTURA_ALVO_TOQUE_MINIMA,
        bgcolor=paleta.superficie_elevada,
        border=ft.Border.all(1, paleta.roxo_neon),
        border_radius=ft.BorderRadius.all(RAIO_BOTAO),
        padding=ft.Padding.symmetric(horizontal=ESPACAMENTO_MD),
        alignment=ft.Alignment.CENTER,
    )

    def ao_copiar_resumo(_evento: ft.ControlEvent) -> None:
        resumo = gerar_resumo_texto_compra(sessao, itens)
        pagina = _obter_pagina_controle(botao_copiar)
        _copiar_texto_clipboard(pagina, resumo)

        icone_copiar.name = ft.Icons.CHECK_ROUNDED
        icone_copiar.color = paleta.status_economia
        texto_copiar.value = "Resumo copiado"
        texto_copiar.color = paleta.status_economia
        botao_copiar.border = ft.Border.all(1, paleta.status_economia)
        if pagina is not None:
            botao_copiar.update()

    botao_copiar.on_click = ao_copiar_resumo

    botao_fechar = ft.FilledButton(
        content="Fechar",
        height=ALTURA_ALVO_TOQUE_MINIMA,
        on_click=lambda _e: on_fechar(),
        style=ft.ButtonStyle(
            bgcolor=paleta.roxo_neon,
            color=paleta.texto_sobre_primaria,
        ),
    )

    return ft.AlertDialog(
        modal=False,
        scrollable=True,
        bgcolor=paleta.superficie_card,
        shape=ft.RoundedRectangleBorder(radius=RAIO_CARD),
        title=ft.Text(
            "Detalhes da compra",
            size=TAMANHO_TITULO_SECAO,
            weight=ft.FontWeight.BOLD,
            color=paleta.texto_principal,
        ),
        content=ft.Column(
            controls=[
                bloco_resumo,
                bloco_gamificacao,
                ft.Text(
                    f"Itens comprados ({len(itens)})",
                    size=TAMANHO_SUBTITULO,
                    weight=ft.FontWeight.BOLD,
                    color=paleta.texto_principal,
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
