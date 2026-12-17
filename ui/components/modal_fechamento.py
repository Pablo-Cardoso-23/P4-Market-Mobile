"""Modais de fechamento de compra com ajuste de caixa e feedback gamificado."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal, InvalidOperation
import inspect

import flet as ft

from core.config import LIMIAR_ALERTA_ORCAMENTO
from models.item import ItemCompra
from models.sessao import (
    ErroValidacaoSessao,
    SessaoCompra,
    TAMANHO_MAXIMO_ESTABELECIMENTO,
    normalizar_estabelecimento,
)
from services.calculadora import (
    AjusteFechamentoInvalidoError,
    ResultadoAjusteFechamento,
    TipoAjusteFechamento,
    ValorMonetarioInvalidoError,
    calcular_ajuste_fechamento,
    formatar_brl,
    reais_para_centavos,
)
from services.exportacao import gerar_resumo_texto_compra
from services.gamificacao import (
    FeedbackGamificacao,
    StatusOrcamento,
    avaliar_orcamento_atual,
)
from ui.theme import (
    ALTURA_ALVO_TOQUE_MINIMA,
    ALTURA_BOTAO_PRIMARIO,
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
    gradiente_primario,
    mapear_icone_gamificacao,
    obter_borda_campo_texto,
    obter_paleta_ativa,
)


def _linha_resumo(
    rotulo: str,
    valor: str,
    paleta: PaletaTema,
    cor_valor: str | None = None,
) -> ft.Row:
    """Constroi uma linha rotulo-valor alinhada para o resumo de fechamento."""
    cor_efetiva = cor_valor if cor_valor is not None else paleta.texto_principal
    return ft.Row(
        controls=[
            ft.Text(rotulo, size=TAMANHO_CORPO, color=paleta.texto_secundario),
            ft.Text(
                valor,
                size=TAMANHO_CORPO,
                weight=ft.FontWeight.BOLD,
                color=cor_efetiva,
            ),
        ],
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
    )


def _converter_percentual_ajuste_ui(texto: str) -> Decimal:
    """Converte entrada textual de percentual em PT-BR para Decimal (0 a 100)."""
    limpo = texto.strip().replace("%", "").strip()
    if not limpo:
        raise AjusteFechamentoInvalidoError("Informe o percentual de desconto.")
    if "," in limpo and "." in limpo:
        raise AjusteFechamentoInvalidoError(
            "Formato de percentual inválido. Ex.: 5 ou 12,5."
        )
    try:
        valor = Decimal(limpo.replace(",", "."))
    except InvalidOperation as erro:
        raise AjusteFechamentoInvalidoError(
            "Percentual inválido. Use apenas números."
        ) from erro
    if not valor.is_finite() or valor < Decimal("0") or valor > Decimal("100"):
        raise AjusteFechamentoInvalidoError(
            "O percentual deve estar entre 0% e 100%."
        )
    return valor


def _converter_valor_reais_ajuste_ui(texto: str, mensagem_vazio: str) -> int:
    """Converte entrada monetaria PT-BR para centavos inteiros nao negativos."""
    limpo = texto.strip()
    if not limpo:
        raise AjusteFechamentoInvalidoError(mensagem_vazio)
    try:
        return reais_para_centavos(limpo)
    except ValorMonetarioInvalidoError as erro:
        raise AjusteFechamentoInvalidoError(
            "Valor inválido. Use formato como 12,50."
        ) from erro


def criar_dialogo_fechamento(
    sessao: SessaoCompra,
    itens: list[ItemCompra],
    status_orcamento: StatusOrcamento,
    on_confirmar: Callable[..., None],
    on_cancelar: Callable[[], None],
    estabelecimentos_sugeridos: list[str] | None = None,
    limiar_alerta: Decimal = LIMIAR_ALERTA_ORCAMENTO,
) -> ft.AlertDialog:
    """Cria o modal de confirmacao ao finalizar uma compra no carrinho.

    Permite informar estabelecimento opcional e conciliar o total do app com
    o valor real do caixa (Sem ajuste, Conferir caixa, Desconto ou Acrescimo).

    Args:
        sessao: Sessao de compra ativa.
        itens: Itens registrados na sessao ativa.
        status_orcamento: Avaliacao de orcamento atual da sessao.
        on_confirmar: Callback recebendo (salvar), (salvar, estabelecimento)
            ou (salvar, estabelecimento, ajuste_caixa_centavos).
        on_cancelar: Callback para fechar o dialogo sem finalizar.
        estabelecimentos_sugeridos: Lista opcional de locais frequentes para
            selecao rapida em 1 toque.
        limiar_alerta: Limiar Decimal de alerta configurado pelo usuario.

    Returns:
        Instancia de ft.AlertDialog pronta para page.show_dialog.
    """
    paleta = obter_paleta_ativa()
    qtd_itens = len(itens)
    qtd_unidades = sum(item.quantidade for item in itens)
    subtotal_base = sessao.total_gasto_centavos
    economia_base = sessao.total_economizado_centavos

    modo_ui: list[str] = ["nenhum"]
    desconto_em_percentual: list[bool] = [False]
    resultado_atual: list[ResultadoAjusteFechamento] = [
        calcular_ajuste_fechamento(
            subtotal_itens_centavos=subtotal_base,
            economia_itens_centavos=economia_base,
            tipo_ajuste=TipoAjusteFechamento.NENHUM,
        )
    ]

    campo_estabelecimento = ft.TextField(
        label="Estabelecimento (opcional)",
        hint_text="Ex.: Atacadão, Assaí",
        value=sessao.estabelecimento or "",
        max_length=TAMANHO_MAXIMO_ESTABELECIMENTO,
        border=obter_borda_campo_texto(paleta=paleta),
        color=paleta.texto_principal,
        data="campo_estabelecimento",
    )

    campo_total_app_leitura = ft.Container(
        content=ft.Row(
            controls=[
                ft.Text(
                    "Total no app",
                    size=TAMANHO_LEGENDA,
                    color=paleta.texto_secundario,
                ),
                ft.Text(
                    formatar_brl(subtotal_base),
                    size=TAMANHO_SUBTITULO,
                    weight=ft.FontWeight.BOLD,
                    color=paleta.texto_principal,
                ),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        data="campo_total_app_conferencia",
        bgcolor=paleta.superficie_card,
        border=ft.Border.all(1, paleta.borda_sutil),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.symmetric(horizontal=12, vertical=10),
    )

    campo_valor_caixa = ft.TextField(
        label="Valor no caixa (R$)",
        hint_text="Ex.: 95,50",
        prefix="R$ ",
        keyboard_type=ft.KeyboardType.NUMBER,
        border=obter_borda_campo_texto(paleta=paleta),
        color=paleta.texto_principal,
        data="campo_valor_caixa",
    )

    campo_valor_desconto = ft.TextField(
        label="Desconto em reais (R$)",
        hint_text="Ex.: 5,00",
        prefix="R$ ",
        keyboard_type=ft.KeyboardType.NUMBER,
        border=obter_borda_campo_texto(paleta=paleta),
        color=paleta.texto_principal,
        data="campo_valor_desconto",
    )

    campo_valor_acrescimo = ft.TextField(
        label="Acréscimo no caixa (R$)",
        hint_text="Ex.: 2,50",
        prefix="R$ ",
        keyboard_type=ft.KeyboardType.NUMBER,
        border=obter_borda_campo_texto(paleta=paleta),
        color=paleta.texto_principal,
        data="campo_valor_acrescimo",
    )

    texto_badge_diferenca = ft.Text(
        "",
        size=TAMANHO_LEGENDA,
        weight=ft.FontWeight.BOLD,
        color=paleta.texto_secundario,
    )
    badge_diferenca = ft.Container(
        content=texto_badge_diferenca,
        data="badge_diferenca_caixa",
        bgcolor=paleta.superficie_card,
        border=ft.Border.all(1, paleta.borda_sutil),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.symmetric(horizontal=10, vertical=8),
        visible=False,
    )

    texto_resumo_total = ft.Text(
        formatar_brl(subtotal_base),
        size=TAMANHO_CORPO,
        weight=ft.FontWeight.BOLD,
        color=paleta.texto_principal,
        data="resumo_total_final",
    )
    texto_resumo_economia = ft.Text(
        formatar_brl(economia_base),
        size=TAMANHO_CORPO,
        weight=ft.FontWeight.BOLD,
        color=(
            paleta.status_economia
            if economia_base > 0
            else paleta.texto_secundario
        ),
        data="resumo_economia_total",
    )
    texto_rotulo_ajuste_resumo = ft.Text(
        "Ajuste no caixa",
        size=TAMANHO_CORPO,
        color=paleta.texto_secundario,
    )
    texto_valor_ajuste_resumo = ft.Text(
        "",
        size=TAMANHO_CORPO,
        weight=ft.FontWeight.BOLD,
        color=paleta.texto_principal,
    )
    linha_ajuste_resumo = ft.Row(
        controls=[texto_rotulo_ajuste_resumo, texto_valor_ajuste_resumo],
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        visible=False,
        data="linha_ajuste_resumo",
    )
    texto_status_orcamento = ft.Text(
        status_orcamento.mensagem_curta,
        size=TAMANHO_LEGENDA,
        weight=ft.FontWeight.W_600,
        color=adaptar_cor_status(status_orcamento.cor_hex, paleta),
    )

    pills_modo: dict[str, tuple[ft.Container, ft.Text]] = {}
    pills_subtipo_desconto: dict[bool, tuple[ft.Container, ft.Text]] = {}

    bloco_conferir_caixa = ft.Column(
        controls=[campo_total_app_leitura, campo_valor_caixa],
        spacing=ESPACAMENTO_SM,
        tight=True,
        visible=False,
    )
    linha_subtipo_desconto = ft.Row(spacing=ESPACAMENTO_SM)
    bloco_desconto = ft.Column(
        controls=[linha_subtipo_desconto, campo_valor_desconto],
        spacing=ESPACAMENTO_SM,
        tight=True,
        visible=False,
    )
    bloco_acrescimo = ft.Column(
        controls=[campo_valor_acrescimo],
        spacing=ESPACAMENTO_SM,
        tight=True,
        visible=False,
    )

    container_campos_ajuste = ft.Container(
        content=ft.Column(
            controls=[
                bloco_conferir_caixa,
                bloco_desconto,
                bloco_acrescimo,
                badge_diferenca,
            ],
            spacing=ESPACAMENTO_SM,
            tight=True,
        ),
        bgcolor=paleta.superficie_elevada,
        border=ft.Border.all(1, paleta.borda_sutil),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.all(12),
        visible=False,
    )

    def _limpar_erros_ajuste() -> None:
        campo_valor_caixa.error = None
        campo_valor_desconto.error = None
        campo_valor_acrescimo.error = None

    def _calcular_ajuste_atual(
        exigir_preenchimento: bool,
    ) -> tuple[ResultadoAjusteFechamento | None, ft.TextField | None, str | None]:
        """Calcula o ajuste atual retornando (resultado, campo_erro, msg_erro)."""
        modo = modo_ui[0]
        if modo == "nenhum":
            return (
                calcular_ajuste_fechamento(
                    subtotal_itens_centavos=subtotal_base,
                    economia_itens_centavos=economia_base,
                    tipo_ajuste=TipoAjusteFechamento.NENHUM,
                ),
                None,
                None,
            )

        if modo == "conferir_caixa":
            texto = (campo_valor_caixa.value or "").strip()
            if not texto and not exigir_preenchimento:
                return None, None, None
            try:
                valor_c = _converter_valor_reais_ajuste_ui(
                    texto, "Informe o valor que deu no caixa."
                )
                return (
                    calcular_ajuste_fechamento(
                        subtotal_itens_centavos=subtotal_base,
                        economia_itens_centavos=economia_base,
                        tipo_ajuste=TipoAjusteFechamento.CONFERIR_CAIXA,
                        valor_centavos=valor_c,
                    ),
                    None,
                    None,
                )
            except AjusteFechamentoInvalidoError as erro:
                return None, campo_valor_caixa, str(erro)

        if modo == "desconto":
            texto = (campo_valor_desconto.value or "").strip()
            if not texto and not exigir_preenchimento:
                return None, None, None
            try:
                if desconto_em_percentual[0]:
                    perc = _converter_percentual_ajuste_ui(texto)
                    res = calcular_ajuste_fechamento(
                        subtotal_itens_centavos=subtotal_base,
                        economia_itens_centavos=economia_base,
                        tipo_ajuste=TipoAjusteFechamento.DESCONTO_PERCENTUAL,
                        percentual=perc,
                    )
                else:
                    valor_d = _converter_valor_reais_ajuste_ui(
                        texto, "Informe o valor do desconto."
                    )
                    res = calcular_ajuste_fechamento(
                        subtotal_itens_centavos=subtotal_base,
                        economia_itens_centavos=economia_base,
                        tipo_ajuste=TipoAjusteFechamento.DESCONTO_VALOR,
                        valor_centavos=valor_d,
                    )
                return res, None, None
            except AjusteFechamentoInvalidoError as erro:
                return None, campo_valor_desconto, str(erro)

        if modo == "acrescimo":
            texto = (campo_valor_acrescimo.value or "").strip()
            if not texto and not exigir_preenchimento:
                return None, None, None
            try:
                valor_a = _converter_valor_reais_ajuste_ui(
                    texto, "Informe o valor do acréscimo."
                )
                res = calcular_ajuste_fechamento(
                    subtotal_itens_centavos=subtotal_base,
                    economia_itens_centavos=economia_base,
                    tipo_ajuste=TipoAjusteFechamento.ACRESCIMO_VALOR,
                    valor_centavos=valor_a,
                )
                return res, None, None
            except AjusteFechamentoInvalidoError as erro:
                return None, campo_valor_acrescimo, str(erro)

        return (
            calcular_ajuste_fechamento(
                subtotal_itens_centavos=subtotal_base,
                economia_itens_centavos=economia_base,
                tipo_ajuste=TipoAjusteFechamento.NENHUM,
            ),
            None,
            None,
        )

    def _atualizar_estilos_pills() -> None:
        for chave, (pill, txt) in pills_modo.items():
            ativo = chave == modo_ui[0]
            pill.bgcolor = (
                paleta.roxo_suave_fundo if ativo else paleta.superficie_elevada
            )
            pill.border = ft.Border.all(
                1.5 if ativo else 1,
                paleta.roxo_neon if ativo else paleta.borda_sutil,
            )
            txt.color = (
                paleta.texto_principal if ativo else paleta.texto_secundario
            )
            txt.weight = ft.FontWeight.BOLD if ativo else ft.FontWeight.W_500

        for eh_perc, (pill_sub, txt_sub) in pills_subtipo_desconto.items():
            ativo = eh_perc == desconto_em_percentual[0]
            pill_sub.bgcolor = (
                paleta.roxo_suave_fundo if ativo else paleta.superficie_card
            )
            pill_sub.border = ft.Border.all(
                1.5 if ativo else 1,
                paleta.roxo_neon if ativo else paleta.borda_sutil,
            )
            txt_sub.color = (
                paleta.texto_principal if ativo else paleta.texto_secundario
            )
            txt_sub.weight = (
                ft.FontWeight.BOLD if ativo else ft.FontWeight.W_500
            )

    def _atualizar_previa_ajuste(atualizar_tela: bool = True) -> None:
        _limpar_erros_ajuste()
        modo = modo_ui[0]
        bloco_conferir_caixa.visible = modo == "conferir_caixa"
        bloco_desconto.visible = modo == "desconto"
        bloco_acrescimo.visible = modo == "acrescimo"
        container_campos_ajuste.visible = modo != "nenhum"

        res, campo_erro, msg_erro = _calcular_ajuste_atual(
            exigir_preenchimento=False
        )
        if campo_erro is not None and msg_erro is not None:
            campo_erro.error = msg_erro

        if res is None:
            res_exibido = calcular_ajuste_fechamento(
                subtotal_itens_centavos=subtotal_base,
                economia_itens_centavos=economia_base,
                tipo_ajuste=TipoAjusteFechamento.NENHUM,
            )
            badge_diferenca.visible = False
        else:
            res_exibido = res
            if modo != "nenhum":
                badge_diferenca.visible = True
                texto_badge_diferenca.value = res.descricao_diferenca
                if res.ajuste_caixa_centavos < 0:
                    cor_badge = paleta.status_economia
                elif res.ajuste_caixa_centavos > 0:
                    cor_badge = paleta.status_alerta
                else:
                    cor_badge = paleta.texto_secundario
                texto_badge_diferenca.color = cor_badge
                badge_diferenca.border = ft.Border.all(1, cor_badge)
            else:
                badge_diferenca.visible = False

        resultado_atual[0] = res_exibido

        texto_resumo_total.value = formatar_brl(res_exibido.total_final_centavos)
        texto_resumo_economia.value = formatar_brl(
            res_exibido.economia_total_centavos
        )
        texto_resumo_economia.color = (
            paleta.status_economia
            if res_exibido.economia_total_centavos > 0
            else paleta.texto_secundario
        )

        if res_exibido.ajuste_caixa_centavos < 0:
            linha_ajuste_resumo.visible = True
            texto_rotulo_ajuste_resumo.value = "Desconto no caixa"
            texto_valor_ajuste_resumo.value = (
                f"-{formatar_brl(abs(res_exibido.ajuste_caixa_centavos))}"
            )
            texto_valor_ajuste_resumo.color = paleta.status_economia
        elif res_exibido.ajuste_caixa_centavos > 0:
            linha_ajuste_resumo.visible = True
            texto_rotulo_ajuste_resumo.value = "Acréscimo no caixa"
            texto_valor_ajuste_resumo.value = (
                f"+{formatar_brl(res_exibido.ajuste_caixa_centavos)}"
            )
            texto_valor_ajuste_resumo.color = paleta.status_alerta
        else:
            linha_ajuste_resumo.visible = False

        status_recalculado = avaliar_orcamento_atual(
            total_gasto_centavos=res_exibido.total_final_centavos,
            limite_centavos=sessao.limite_centavos,
            limiar_alerta=limiar_alerta,
        )
        texto_status_orcamento.value = status_recalculado.mensagem_curta
        texto_status_orcamento.color = adaptar_cor_status(
            status_recalculado.cor_hex, paleta
        )

        _atualizar_estilos_pills()
        if atualizar_tela and _obter_pagina_controle(dialogo) is not None:
            dialogo.update()

    def _selecionar_modo(novo_modo: str) -> None:
        modo_ui[0] = novo_modo
        _atualizar_previa_ajuste(atualizar_tela=True)

    def _selecionar_subtipo_desconto(eh_percentual: bool) -> None:
        desconto_em_percentual[0] = eh_percentual
        campo_valor_desconto.value = ""
        campo_valor_desconto.error = None
        if eh_percentual:
            campo_valor_desconto.label = "Desconto percentual (%)"
            campo_valor_desconto.hint_text = "Ex.: 5 ou 10"
            campo_valor_desconto.prefix = None
            campo_valor_desconto.suffix = "%"
        else:
            campo_valor_desconto.label = "Desconto em reais (R$)"
            campo_valor_desconto.hint_text = "Ex.: 5,00"
            campo_valor_desconto.prefix = "R$ "
            campo_valor_desconto.suffix = None
        _atualizar_previa_ajuste(atualizar_tela=True)

    campo_valor_caixa.on_change = lambda _e: _atualizar_previa_ajuste(True)
    campo_valor_desconto.on_change = lambda _e: _atualizar_previa_ajuste(True)
    campo_valor_acrescimo.on_change = lambda _e: _atualizar_previa_ajuste(True)

    opcoes_modo: list[tuple[str, str]] = [
        ("nenhum", "Sem ajuste"),
        ("conferir_caixa", "Conferir caixa"),
        ("desconto", "Desconto"),
        ("acrescimo", "Acréscimo"),
    ]
    for chave_modo, rotulo_modo in opcoes_modo:
        txt_pill = ft.Text(
            rotulo_modo,
            size=TAMANHO_LEGENDA,
            text_align=ft.TextAlign.CENTER,
        )
        pill_ctrl = ft.Container(
            content=txt_pill,
            data=f"pill_ajuste:{chave_modo}",
            height=44,
            border_radius=ft.BorderRadius.all(RAIO_CHIP),
            alignment=ft.Alignment.CENTER,
            expand=True,
            ink=True,
            on_click=lambda _e, m=chave_modo: _selecionar_modo(m),
        )
        pills_modo[chave_modo] = (pill_ctrl, txt_pill)

    for eh_perc, rotulo_sub, tag_sub in (
        (False, "Em R$", "subtoggle_desconto:valor"),
        (True, "Em %", "subtoggle_desconto:percentual"),
    ):
        txt_sub = ft.Text(
            rotulo_sub,
            size=TAMANHO_LEGENDA,
            text_align=ft.TextAlign.CENTER,
        )
        pill_sub = ft.Container(
            content=txt_sub,
            data=tag_sub,
            height=38,
            border_radius=ft.BorderRadius.all(RAIO_CHIP),
            alignment=ft.Alignment.CENTER,
            expand=True,
            ink=True,
            on_click=lambda _e, ep=eh_perc: _selecionar_subtipo_desconto(ep),
        )
        pills_subtipo_desconto[eh_perc] = (pill_sub, txt_sub)
        linha_subtipo_desconto.controls.append(pill_sub)

    grade_pills_ajuste = ft.Column(
        controls=[
            ft.Text(
                "Ajuste de caixa (opcional)",
                size=TAMANHO_LEGENDA,
                weight=ft.FontWeight.W_600,
                color=paleta.texto_secundario,
            ),
            ft.Row(
                controls=[
                    pills_modo["nenhum"][0],
                    pills_modo["conferir_caixa"][0],
                ],
                spacing=ESPACAMENTO_SM,
            ),
            ft.Row(
                controls=[
                    pills_modo["desconto"][0],
                    pills_modo["acrescimo"][0],
                ],
                spacing=ESPACAMENTO_SM,
            ),
            container_campos_ajuste,
        ],
        spacing=ESPACAMENTO_SM,
        tight=True,
    )

    def _invocar_confirmacao(salvar: bool) -> None:
        ajuste_final = 0
        estabelecimento_norm: str | None = None

        if salvar:
            try:
                estabelecimento_norm = normalizar_estabelecimento(
                    campo_estabelecimento.value
                )
            except ErroValidacaoSessao as erro:
                campo_estabelecimento.error = str(erro)
                if _obter_pagina_controle(campo_estabelecimento) is not None:
                    campo_estabelecimento.update()
                return

            res_valido, campo_erro, msg_erro = _calcular_ajuste_atual(
                exigir_preenchimento=True
            )
            if campo_erro is not None and msg_erro is not None:
                campo_erro.error = msg_erro
                if _obter_pagina_controle(campo_erro) is not None:
                    campo_erro.update()
                return
            if res_valido is not None:
                ajuste_final = res_valido.ajuste_caixa_centavos

        parametros = list(inspect.signature(on_confirmar).parameters.values())
        tem_varargs = any(
            p.kind == inspect.Parameter.VAR_POSITIONAL for p in parametros
        )
        if tem_varargs or len(parametros) >= 3:
            on_confirmar(salvar, estabelecimento_norm, ajuste_final)
        elif len(parametros) >= 2:
            on_confirmar(salvar, estabelecimento_norm)
        else:
            on_confirmar(salvar)

    def _selecionar_chip(nome_local: str) -> None:
        campo_estabelecimento.value = nome_local
        campo_estabelecimento.error = None
        if _obter_pagina_controle(campo_estabelecimento) is not None:
            campo_estabelecimento.update()

    controles_estabelecimento: list[ft.Control] = [campo_estabelecimento]
    if estabelecimentos_sugeridos:
        chips = [
            ft.Container(
                content=ft.Text(
                    nome_local,
                    size=TAMANHO_LEGENDA,
                    weight=ft.FontWeight.W_600,
                    color=paleta.texto_principal,
                ),
                data=f"chip_estabelecimento:{nome_local}",
                bgcolor=paleta.superficie_elevada,
                border=ft.Border.all(1, paleta.borda_sutil),
                border_radius=ft.BorderRadius.all(RAIO_CHIP),
                padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                on_click=lambda _e, n=nome_local: _selecionar_chip(n),
            )
            for nome_local in estabelecimentos_sugeridos
        ]
        controles_estabelecimento.append(
            ft.Row(controls=chips, wrap=True, spacing=6, run_spacing=6)
        )

    card_resumo = ft.Container(
        content=ft.Column(
            controls=[
                _linha_resumo(
                    "Itens registrados",
                    f"{qtd_itens} ({qtd_unidades} un.)",
                    paleta,
                ),
                linha_ajuste_resumo,
                ft.Row(
                    controls=[
                        ft.Text(
                            "Total final",
                            size=TAMANHO_CORPO,
                            color=paleta.texto_secundario,
                        ),
                        texto_resumo_total,
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                ),
                ft.Row(
                    controls=[
                        ft.Text(
                            "Economia total",
                            size=TAMANHO_CORPO,
                            color=paleta.texto_secundario,
                        ),
                        texto_resumo_economia,
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                ),
                ft.Divider(height=8, color=paleta.borda_sutil),
                texto_status_orcamento,
            ],
            spacing=ESPACAMENTO_SM,
            tight=True,
        ),
        bgcolor=paleta.superficie_elevada,
        border=ft.Border.all(1, paleta.borda_sutil),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.all(ESPACAMENTO_MD),
    )

    botao_salvar = ft.Container(
        content=ft.Text(
            "Salvar no histórico analítico",
            size=TAMANHO_CORPO,
            weight=ft.FontWeight.BOLD,
            color=paleta.texto_sobre_primaria,
            text_align=ft.TextAlign.CENTER,
        ),
        data="botao_salvar_fechamento",
        gradient=gradiente_primario(paleta),
        border_radius=ft.BorderRadius.all(RAIO_BOTAO),
        height=ALTURA_BOTAO_PRIMARIO,
        alignment=ft.Alignment.CENTER,
        on_click=lambda _e: _invocar_confirmacao(True),
    )

    botao_descartar = ft.Row(
        controls=[
            ft.OutlinedButton(
                content=ft.Text(
                    "Descartar e limpar carrinho",
                    color=paleta.status_limite,
                    weight=ft.FontWeight.W_600,
                ),
                height=ALTURA_ALVO_TOQUE_MINIMA,
                expand=True,
                on_click=lambda _e: _invocar_confirmacao(False),
                style=ft.ButtonStyle(
                    side=ft.BorderSide(1, paleta.status_limite),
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

    dialogo = ft.AlertDialog(
        modal=True,
        scrollable=True,
        bgcolor=paleta.superficie_card,
        shape=ft.RoundedRectangleBorder(radius=RAIO_CARD),
        title=ft.Text(
            "Finalizar compra",
            size=TAMANHO_TITULO_SECAO,
            weight=ft.FontWeight.BOLD,
            color=paleta.texto_principal,
        ),
        content=ft.Column(
            controls=[
                card_resumo,
                grade_pills_ajuste,
                *controles_estabelecimento,
                ft.Text(
                    "Deseja salvar esta compra no seu histórico analítico ou "
                    "descartar os registros atuais?",
                    size=TAMANHO_CORPO,
                    color=paleta.texto_secundario,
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
    _atualizar_previa_ajuste(atualizar_tela=False)
    return dialogo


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
    paleta = obter_paleta_ativa()
    cor_feedback = adaptar_cor_status(feedback.cor_hex, paleta)
    icone_nativo = mapear_icone_gamificacao(feedback.icone_chave)

    emblema = ft.Container(
        content=ft.Icon(
            icone_nativo,
            size=38,
            color=cor_feedback,
        ),
        width=72,
        height=72,
        border_radius=ft.BorderRadius.all(36),
        bgcolor=paleta.superficie_elevada,
        border=ft.Border.all(2, cor_feedback),
        alignment=ft.Alignment.CENTER,
    )

    chip_selo = ft.Container(
        content=ft.Text(
            feedback.selo,
            size=TAMANHO_LEGENDA,
            weight=ft.FontWeight.BOLD,
            color=cor_feedback,
        ),
        bgcolor=paleta.superficie_elevada,
        border=ft.Border.all(1, cor_feedback),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.symmetric(horizontal=12, vertical=6),
    )

    controles_acoes_extras: list[ft.Control] = []
    if sessao is not None:
        itens_resumo = list(itens) if itens is not None else []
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
            bgcolor=paleta.superficie_elevada,
            border=ft.Border.all(1, paleta.roxo_neon),
            border_radius=ft.BorderRadius.all(RAIO_BOTAO),
            height=ALTURA_ALVO_TOQUE_MINIMA,
            alignment=ft.Alignment.CENTER,
        )

        def ao_copiar_resumo(_evento: ft.ControlEvent) -> None:
            resumo = gerar_resumo_texto_compra(sessao, itens_resumo)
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
        controles_acoes_extras.append(botao_copiar)

    botao_nova_compra = ft.Container(
        content=ft.Text(
            "Iniciar nova compra",
            size=TAMANHO_CORPO + 1,
            weight=ft.FontWeight.BOLD,
            color=paleta.texto_sobre_primaria,
        ),
        gradient=gradiente_primario(paleta),
        border_radius=ft.BorderRadius.all(RAIO_BOTAO),
        height=ALTURA_BOTAO_PRIMARIO,
        alignment=ft.Alignment.CENTER,
        on_click=lambda _e: on_concluir(),
    )

    return ft.AlertDialog(
        modal=True,
        bgcolor=paleta.superficie_card,
        shape=ft.RoundedRectangleBorder(radius=RAIO_CARD),
        content=ft.Column(
            controls=[
                emblema,
                chip_selo,
                ft.Text(
                    feedback.titulo,
                    size=TAMANHO_SUBTITULO + 3,
                    weight=ft.FontWeight.BOLD,
                    color=paleta.texto_principal,
                    text_align=ft.TextAlign.CENTER,
                ),
                ft.Text(
                    feedback.mensagem,
                    size=TAMANHO_CORPO,
                    color=paleta.texto_secundario,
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
