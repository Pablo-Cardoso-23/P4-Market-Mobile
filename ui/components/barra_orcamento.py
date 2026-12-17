"""Componente reativo de barra de orcamento e edicao rapida de limite."""

from __future__ import annotations

from collections.abc import Callable

import flet as ft

from services.calculadora import (
    ValorMonetarioInvalidoError,
    centavos_para_reais,
    formatar_brl,
    reais_para_centavos,
)
from services.gamificacao import (
    NivelAlertaOrcamento,
    StatusOrcamento,
    formatar_percentual_pt_br,
)
from ui.theme import (
    ALTURA_ALVO_TOQUE_MINIMA,
    ESPACAMENTO_MD,
    ESPACAMENTO_SM,
    ESPACAMENTO_XS,
    RAIO_CARD,
    RAIO_CHIP,
    TAMANHO_CORPO,
    TAMANHO_LEGENDA,
    TAMANHO_SUBTITULO,
    adaptar_cor_status,
    obter_borda_campo_texto,
    obter_decoracao_card,
    obter_paleta_ativa,
)


class ErroEntradaOrcamento(ValueError):
    """Excecao lancada quando o valor de limite digitado na UI e invalido."""


def converter_entrada_limite_brl(texto: str) -> int | None:
    """Converte texto de limite em Reais (PT-BR) para centavos inteiros ou None.

    Args:
        texto: Texto digitado pelo usuario (ex.: '250,00', '250.00' ou vazio).

    Returns:
        Valor inteiro em centavos (> 0) ou None quando o campo estiver vazio.
    """
    texto_limpo = texto.strip()
    if not texto_limpo:
        return None

    try:
        centavos = reais_para_centavos(texto_limpo)
    except ValorMonetarioInvalidoError as erro:
        raise ErroEntradaOrcamento(
            "Informe um valor valido em reais (ex.: 250,00)."
        ) from erro

    if centavos <= 0:
        raise ErroEntradaOrcamento(
            "O limite de orcamento deve ser maior que R$ 0,00."
        )

    return centavos


def _formatar_limite_para_campo(limite_centavos: int | None) -> str:
    """Formata centavos para preenchimento inicial do campo de edicao em PT-BR."""
    if limite_centavos is None:
        return ""
    reais = centavos_para_reais(limite_centavos)
    return f"{reais:.2f}".replace(".", ",")


class BarraOrcamento(ft.Container):
    """Card superior reativo com progresso do orcamento e edicao rapida do limite."""

    def __init__(
        self,
        total_gasto_centavos: int,
        limite_centavos: int | None,
        status: StatusOrcamento,
        on_alterar_limite: Callable[[int | None], None],
    ) -> None:
        """Inicializa o componente com o estado financeiro atual da sessao.

        Args:
            total_gasto_centavos: Total gasto atual em centavos.
            limite_centavos: Limite configurado em centavos ou None.
            status: Classificacao de orcamento gerada por avaliar_orcamento_atual.
            on_alterar_limite: Callback chamado com o novo limite em centavos ou None.
        """
        paleta = obter_paleta_ativa()
        super().__init__(**obter_decoracao_card(paleta=paleta))
        self._total_gasto_centavos: int = total_gasto_centavos
        self._limite_centavos: int | None = limite_centavos
        self._status: StatusOrcamento = status
        self._on_alterar_limite: Callable[[int | None], None] = on_alterar_limite

        self._titulo_orcamento = ft.Text(
            "Orçamento da compra",
            size=TAMANHO_LEGENDA,
            color=paleta.texto_secundario,
        )
        self._texto_gasto_vs_limite = ft.Text(
            size=TAMANHO_SUBTITULO,
            weight=ft.FontWeight.W_600,
            color=paleta.texto_principal,
        )
        self._texto_percentual = ft.Text(
            size=TAMANHO_LEGENDA,
            weight=ft.FontWeight.BOLD,
            color=paleta.texto_secundario,
        )
        self._barra_progresso = ft.ProgressBar(
            value=0.0,
            bar_height=8,
            bgcolor=paleta.borda_sutil,
            color=paleta.roxo_neon,
            border_radius=ft.BorderRadius.all(8),
        )
        self._icone_aviso = ft.Icon(
            ft.Icons.WARNING_AMBER_ROUNDED,
            size=16,
            color=adaptar_cor_status(status.cor_hex, paleta),
            visible=False,
        )
        self._texto_aviso = ft.Text(
            size=TAMANHO_LEGENDA,
            color=paleta.texto_secundario,
            expand=True,
        )
        self._banner_aviso = ft.Container(
            content=ft.Row(
                controls=[self._icone_aviso, self._texto_aviso],
                spacing=ESPACAMENTO_SM,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.Padding.symmetric(horizontal=ESPACAMENTO_SM, vertical=6),
            border_radius=ft.BorderRadius.all(RAIO_CHIP),
            bgcolor=paleta.superficie_elevada,
        )

        self._botao_editar_limite = ft.IconButton(
            icon=ft.Icons.EDIT_OUTLINED,
            icon_color=paleta.roxo_neon,
            tooltip="Definir ou alterar limite",
            width=ALTURA_ALVO_TOQUE_MINIMA,
            height=ALTURA_ALVO_TOQUE_MINIMA,
            on_click=self._abrir_dialogo_limite,
        )

        cabecalho = ft.Row(
            controls=[
                ft.Column(
                    controls=[
                        self._titulo_orcamento,
                        self._texto_gasto_vs_limite,
                    ],
                    spacing=2,
                    expand=True,
                ),
                self._texto_percentual,
                self._botao_editar_limite,
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=ESPACAMENTO_SM,
        )

        self.content = ft.Column(
            controls=[
                cabecalho,
                self._barra_progresso,
                self._banner_aviso,
            ],
            spacing=ESPACAMENTO_SM,
            tight=True,
        )
        self.atualizar(
            total_gasto_centavos=total_gasto_centavos,
            limite_centavos=limite_centavos,
            status=status,
            atualizar_tela=False,
        )

    def _obter_pagina(self) -> ft.Page | None:
        """Retorna a pagina anexada ou None se o controle ainda nao foi montado."""
        try:
            return self.page
        except RuntimeError:
            return None

    def atualizar(
        self,
        total_gasto_centavos: int,
        limite_centavos: int | None,
        status: StatusOrcamento,
        atualizar_tela: bool = True,
    ) -> None:
        """Atualiza textos, barra de progresso e destaque visual conforme o status."""
        self._total_gasto_centavos = total_gasto_centavos
        self._limite_centavos = limite_centavos
        self._status = status

        gasto_fmt = formatar_brl(total_gasto_centavos)
        if limite_centavos is None:
            self._texto_gasto_vs_limite.value = f"{gasto_fmt} / Sem limite definido"
            self._texto_percentual.value = ""
        else:
            limite_fmt = formatar_brl(limite_centavos)
            self._texto_gasto_vs_limite.value = f"{gasto_fmt} / {limite_fmt}"
            if status.percentual_consumido is not None:
                self._texto_percentual.value = formatar_percentual_pt_br(
                    status.percentual_consumido
                )
            else:
                self._texto_percentual.value = "100%+"

        paleta = obter_paleta_ativa()
        cor_status = adaptar_cor_status(status.cor_hex, paleta)

        self.bgcolor = paleta.superficie_card
        self._titulo_orcamento.color = paleta.texto_secundario
        self._texto_gasto_vs_limite.color = paleta.texto_principal
        self._barra_progresso.bgcolor = paleta.borda_sutil
        self._banner_aviso.bgcolor = paleta.superficie_elevada
        self._botao_editar_limite.icon_color = paleta.roxo_neon

        self._texto_percentual.color = cor_status
        self._barra_progresso.value = float(status.progresso_barra)
        self._barra_progresso.color = cor_status

        em_alerta = status.nivel in (
            NivelAlertaOrcamento.ATENCAO,
            NivelAlertaOrcamento.ATINGIDO,
            NivelAlertaOrcamento.EXCEDIDO,
        )
        self._icone_aviso.visible = em_alerta
        self._icone_aviso.color = cor_status
        self._texto_aviso.value = status.mensagem_curta
        self._texto_aviso.color = cor_status if em_alerta else paleta.texto_secundario
        self.border = ft.Border.all(
            1, cor_status if em_alerta else paleta.borda_sutil
        )

        if atualizar_tela and self._obter_pagina() is not None:
            self.update()

    def _abrir_dialogo_limite(self, _evento: ft.ControlEvent) -> None:
        """Abre dialogo compacto para definir, alterar ou remover o limite."""
        pagina = self._obter_pagina()
        if pagina is None:
            return
        paleta = obter_paleta_ativa()
        campo_limite = ft.TextField(
            label="Limite de gastos",
            hint_text="Ex.: 250,00",
            prefix="R$ ",
            value=_formatar_limite_para_campo(self._limite_centavos),
            keyboard_type=ft.KeyboardType.NUMBER,
            border=obter_borda_campo_texto(paleta=paleta),
            color=paleta.texto_principal,
            autofocus=True,
        )

        def fechar(_e: ft.ControlEvent) -> None:
            pagina.pop_dialog()

        def remover_limite(_e: ft.ControlEvent) -> None:
            pagina.pop_dialog()
            self._on_alterar_limite(None)

        def confirmar(_e: ft.ControlEvent) -> None:
            try:
                novo_limite = converter_entrada_limite_brl(
                    campo_limite.value or ""
                )
            except ErroEntradaOrcamento as erro:
                campo_limite.error = str(erro)
                campo_limite.update()
                return

            pagina.pop_dialog()
            self._on_alterar_limite(novo_limite)

        acoes: list[ft.Control] = [
            ft.TextButton(content="Cancelar", on_click=fechar),
        ]
        if self._limite_centavos is not None:
            acoes.append(
                ft.TextButton(
                    content=ft.Text("Remover limite", color=paleta.status_limite),
                    on_click=remover_limite,
                )
            )
        acoes.append(
            ft.FilledButton(
                content="Salvar",
                on_click=confirmar,
                style=ft.ButtonStyle(
                    bgcolor=paleta.roxo_neon,
                    color=paleta.texto_sobre_primaria,
                ),
            )
        )

        dialogo = ft.AlertDialog(
            modal=True,
            bgcolor=paleta.superficie_card,
            shape=ft.RoundedRectangleBorder(radius=RAIO_CARD),
            title=ft.Text(
                "Limite de orçamento",
                size=TAMANHO_SUBTITULO + 2,
                weight=ft.FontWeight.BOLD,
                color=paleta.texto_principal,
            ),
            content=ft.Column(
                controls=[
                    ft.Text(
                        "Defina um teto para acompanhar seu consumo. "
                        "Deixe vazio para comprar sem limite.",
                        size=TAMANHO_CORPO - 1,
                        color=paleta.texto_secundario,
                    ),
                    campo_limite,
                ],
                spacing=ESPACAMENTO_MD,
                tight=True,
            ),
            actions=acoes,
            actions_alignment=ft.MainAxisAlignment.END,
        )
        pagina.show_dialog(dialogo)


__all__ = [
    "BarraOrcamento",
    "ErroEntradaOrcamento",
    "converter_entrada_limite_brl",
]
