"""Modais de fechamento de compra e exibicao de feedback gamificado."""

from __future__ import annotations

from collections.abc import Callable

import flet as ft

from models.item import ItemCompra
from models.sessao import SessaoCompra
from services.calculadora import formatar_brl
from services.exportacao import gerar_resumo_texto_compra
from services.gamificacao import FeedbackGamificacao, StatusOrcamento
from ui.theme import (
    ALTURA_ALVO_TOQUE_MINIMA,
    ALTURA_BOTAO_PRIMARIO,
    BORDA_SUTIL,
    ESPACAMENTO_MD,
    ESPACAMENTO_SM,
    RAIO_BOTAO,
    RAIO_CARD,
    RAIO_CHIP,
    ROXO_NEON,
    STATUS_ECONOMIA,
    STATUS_LIMITE,
    SUPERFICIE_CARD,
    SUPERFICIE_ELEVADA,
    TAMANHO_CORPO,
    TAMANHO_LEGENDA,
    TAMANHO_SUBTITULO,
    TAMANHO_TITULO_SECAO,
    TEXTO_PRIMARIO,
    TEXTO_SECUNDARIO,
    gradiente_primario,
    mapear_icone_gamificacao,
)


def _linha_resumo(rotulo: str, valor: str, cor_valor: str = TEXTO_PRIMARIO) -> ft.Row:
    """Constroi uma linha rotulo-valor alinhada para o resumo de fechamento."""
    return ft.Row(
        controls=[
            ft.Text(rotulo, size=TAMANHO_CORPO, color=TEXTO_SECUNDARIO),
            ft.Text(
                valor,
                size=TAMANHO_CORPO,
                weight=ft.FontWeight.BOLD,
                color=cor_valor,
            ),
        ],
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
    )


def criar_dialogo_fechamento(
    sessao: SessaoCompra,
    itens: list[ItemCompra],
    status_orcamento: StatusOrcamento,
    on_confirmar: Callable[[bool], None],
    on_cancelar: Callable[[], None],
) -> ft.AlertDialog:
    """Cria dialogo de confirmacao para salvar ou descartar a compra atual.

    Args:
        sessao: Sessao ativa em andamento.
        itens: Lista de itens registrados na sessao.
        status_orcamento: Avaliacao de orcamento calculada pelo servico.
        on_confirmar: Callback recebendo True (salvar) ou False (descartar).
        on_cancelar: Callback para fechar o dialogo sem finalizar.

    Returns:
        Instancia de ft.AlertDialog pronta para page.show_dialog.
    """
    qtd_itens = len(itens)
    qtd_unidades = sum(item.quantidade for item in itens)

    card_resumo = ft.Container(
        content=ft.Column(
            controls=[
                _linha_resumo("Itens registrados", f"{qtd_itens} ({qtd_unidades} un.)"),
                _linha_resumo(
                    "Total gasto",
                    formatar_brl(sessao.total_gasto_centavos),
                ),
                _linha_resumo(
                    "Economia em promocoes",
                    formatar_brl(sessao.total_economizado_centavos),
                    cor_valor=(
                        STATUS_ECONOMIA
                        if sessao.total_economizado_centavos > 0
                        else TEXTO_SECUNDARIO
                    ),
                ),
                ft.Divider(height=8, color=BORDA_SUTIL),
                ft.Text(
                    status_orcamento.mensagem_curta,
                    size=TAMANHO_LEGENDA,
                    weight=ft.FontWeight.W_600,
                    color=status_orcamento.cor_hex,
                ),
            ],
            spacing=ESPACAMENTO_SM,
            tight=True,
        ),
        bgcolor=SUPERFICIE_ELEVADA,
        border=ft.Border.all(1, BORDA_SUTIL),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.all(ESPACAMENTO_MD),
    )

    botao_salvar = ft.Container(
        content=ft.Text(
            "Salvar no historico analitico",
            size=TAMANHO_CORPO,
            weight=ft.FontWeight.BOLD,
            color=TEXTO_PRIMARIO,
            text_align=ft.TextAlign.CENTER,
        ),
        gradient=gradiente_primario(),
        border_radius=ft.BorderRadius.all(RAIO_BOTAO),
        height=ALTURA_BOTAO_PRIMARIO,
        alignment=ft.Alignment.CENTER,
        on_click=lambda _e: on_confirmar(True),
    )

    botao_descartar = ft.Row(
        controls=[
            ft.OutlinedButton(
                content=ft.Text(
                    "Descartar e limpar carrinho",
                    color=STATUS_LIMITE,
                    weight=ft.FontWeight.W_600,
                ),
                height=ALTURA_ALVO_TOQUE_MINIMA,
                expand=True,
                on_click=lambda _e: on_confirmar(False),
                style=ft.ButtonStyle(
                    side=ft.BorderSide(1, STATUS_LIMITE),
                    shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
                ),
            )
        ]
    )

    botao_voltar = ft.TextButton(
        content="Voltar ao carrinho",
        height=ALTURA_ALVO_TOQUE_MINIMA,
        on_click=lambda _e: on_cancelar(),
    )

    return ft.AlertDialog(
        modal=True,
        bgcolor=SUPERFICIE_CARD,
        shape=ft.RoundedRectangleBorder(radius=RAIO_CARD),
        title=ft.Text(
            "Finalizar compra",
            size=TAMANHO_TITULO_SECAO,
            weight=ft.FontWeight.BOLD,
            color=TEXTO_PRIMARIO,
        ),
        content=ft.Column(
            controls=[
                card_resumo,
                ft.Text(
                    "Deseja salvar esta compra no seu historico analitico ou "
                    "descartar os registros atuais?",
                    size=TAMANHO_CORPO,
                    color=TEXTO_SECUNDARIO,
                ),
                botao_salvar,
                botao_descartar,
            ],
            spacing=ESPACAMENTO_MD,
            tight=True,
        ),
        actions=[botao_voltar],
        actions_alignment=ft.MainAxisAlignment.CENTER,
    )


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


def criar_dialogo_feedback_gamificacao(
    feedback: FeedbackGamificacao,
    on_concluir: Callable[[], None],
    sessao: SessaoCompra | None = None,
    itens: list[ItemCompra] | None = None,
) -> ft.AlertDialog:
    """Cria modal de conclusao gamificado exibido apos salvar a compra.

    Args:
        feedback: Resultado retornado por gerar_feedback_compra.
        on_concluir: Callback executado ao encerrar o modal e iniciar nova sessao.
        sessao: Sessao salva opcional para habilitar copia do resumo textual.
        itens: Itens da compra salva para compor o resumo compartilhavel.

    Returns:
        Instancia de ft.AlertDialog estilizada com icone, selo e mensagem.
    """
    icone_nativo = mapear_icone_gamificacao(feedback.icone_chave)

    emblema = ft.Container(
        content=ft.Icon(
            icone_nativo,
            size=38,
            color=feedback.cor_hex,
        ),
        width=72,
        height=72,
        border_radius=ft.BorderRadius.all(36),
        bgcolor=SUPERFICIE_ELEVADA,
        border=ft.Border.all(2, feedback.cor_hex),
        alignment=ft.Alignment.CENTER,
    )

    chip_selo = ft.Container(
        content=ft.Text(
            feedback.selo,
            size=TAMANHO_LEGENDA,
            weight=ft.FontWeight.BOLD,
            color=feedback.cor_hex,
        ),
        bgcolor=SUPERFICIE_ELEVADA,
        border=ft.Border.all(1, feedback.cor_hex),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.symmetric(horizontal=12, vertical=6),
    )

    controles_acoes_extras: list[ft.Control] = []
    if sessao is not None:
        itens_resumo = list(itens) if itens is not None else []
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
            bgcolor=SUPERFICIE_ELEVADA,
            border=ft.Border.all(1, ROXO_NEON),
            border_radius=ft.BorderRadius.all(RAIO_BOTAO),
            height=ALTURA_ALVO_TOQUE_MINIMA,
            alignment=ft.Alignment.CENTER,
        )

        def ao_copiar_resumo(_evento: ft.ControlEvent) -> None:
            resumo = gerar_resumo_texto_compra(sessao, itens_resumo)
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
        controles_acoes_extras.append(botao_copiar)

    botao_nova_compra = ft.Container(
        content=ft.Text(
            "Iniciar nova compra",
            size=TAMANHO_CORPO + 1,
            weight=ft.FontWeight.BOLD,
            color=TEXTO_PRIMARIO,
        ),
        gradient=gradiente_primario(),
        border_radius=ft.BorderRadius.all(RAIO_BOTAO),
        height=ALTURA_BOTAO_PRIMARIO,
        alignment=ft.Alignment.CENTER,
        on_click=lambda _e: on_concluir(),
    )

    return ft.AlertDialog(
        modal=True,
        bgcolor=SUPERFICIE_CARD,
        shape=ft.RoundedRectangleBorder(radius=RAIO_CARD),
        content=ft.Column(
            controls=[
                emblema,
                chip_selo,
                ft.Text(
                    feedback.titulo,
                    size=TAMANHO_SUBTITULO + 3,
                    weight=ft.FontWeight.BOLD,
                    color=TEXTO_PRIMARIO,
                    text_align=ft.TextAlign.CENTER,
                ),
                ft.Text(
                    feedback.mensagem,
                    size=TAMANHO_CORPO,
                    color=TEXTO_SECUNDARIO,
                    text_align=ft.TextAlign.CENTER,
                ),
                *controles_acoes_extras,
                botao_nova_compra,
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=ESPACAMENTO_MD,
            tight=True,
        ),
    )


__all__ = [
    "criar_dialogo_fechamento",
    "criar_dialogo_feedback_gamificacao",
]
