"""Modal responsivo para inclusao e edicao de itens com previa financeira em tempo real."""

from __future__ import annotations

from collections.abc import Callable

import flet as ft

from models.item import (
    ErroValidacaoItem,
    ItemCompra,
    ResultadoCalculoItem,
    TipoPromocao,
)
from services.calculadora import (
    ErroCalculoFinanceiro,
    ValorMonetarioInvalidoError,
    calcular_item,
    centavos_para_reais,
    formatar_brl,
    reais_para_centavos,
)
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
)


class ErroFormularioItem(ValueError):
    """Excecao de validacao de formulario associada a um campo especifico da UI."""

    def __init__(self, mensagem: str, campo: str = "geral") -> None:
        """Inicializa o erro vinculando mensagem amigavel ao campo de origem."""
        super().__init__(mensagem)
        self.campo: str = campo


def converter_preco_brl_ui(texto: str, campo: str = "preco") -> int:
    """Converte entrada textual de preco em PT-BR (virgula ou ponto) para centavos.

    Args:
        texto: Texto digitado no campo monetario (ex.: '12,90' ou '12.90').
        campo: Identificador do campo para exibicao de erro inline.

    Returns:
        Valor inteiro em centavos (>= 0).
    """
    texto_limpo = texto.strip()
    if not texto_limpo:
        raise ErroFormularioItem("Informe o valor em reais.", campo=campo)

    try:
        return reais_para_centavos(texto_limpo)
    except ValorMonetarioInvalidoError as erro:
        raise ErroFormularioItem(
            "Valor monetario invalido. Use formato como 12,90.",
            campo=campo,
        ) from erro


def converter_quantidade_ui(texto: str, campo: str = "quantidade") -> int:
    """Converte entrada textual de quantidade para inteiro estritamente positivo."""
    texto_limpo = texto.strip()
    if not texto_limpo:
        raise ErroFormularioItem("Informe a quantidade.", campo=campo)

    if not texto_limpo.isdigit():
        raise ErroFormularioItem(
            "Informe um numero inteiro maior que zero.",
            campo=campo,
        )

    quantidade = int(texto_limpo)
    if quantidade <= 0:
        raise ErroFormularioItem(
            "A quantidade deve ser maior que zero.",
            campo=campo,
        )
    return quantidade


def montar_parametro_promocao_ui(
    tipo_promocao: TipoPromocao,
    texto_percentual: str = "",
    texto_preco_promocional: str = "",
    texto_leve_x: str = "",
    texto_pague_y: str = "",
) -> str | None:
    """Converte os campos dinamicos de promocao da UI para o formato do dominio."""
    if tipo_promocao == TipoPromocao.NENHUMA:
        return None

    if tipo_promocao == TipoPromocao.DESCONTO_PERCENTUAL:
        perc = texto_percentual.strip()
        if not perc:
            raise ErroFormularioItem(
                "Informe o percentual de desconto (1 a 100).",
                campo="percentual",
            )
        return perc.replace(",", ".")

    if tipo_promocao == TipoPromocao.PRECO_PROMOCIONAL:
        centavos_promo = converter_preco_brl_ui(
            texto_preco_promocional,
            campo="preco_promocional",
        )
        return str(centavos_promo)

    if tipo_promocao == TipoPromocao.LEVE_X_PAGUE_Y:
        leve_txt = texto_leve_x.strip()
        pague_txt = texto_pague_y.strip()
        if not leve_txt or not leve_txt.isdigit():
            raise ErroFormularioItem(
                "Informe um inteiro valido em Leve.",
                campo="leve_x",
            )
        if not pague_txt or not pague_txt.isdigit():
            raise ErroFormularioItem(
                "Informe um inteiro valido em Pague.",
                campo="pague_y",
            )
        return f"{int(leve_txt)}:{int(pague_txt)}"

    raise ErroFormularioItem("Tipo de promocao invalido.", campo="promocao")


def construir_item_do_formulario(
    nome_texto: str,
    preco_texto: str,
    quantidade_texto: str,
    tipo_promocao: TipoPromocao,
    texto_percentual: str = "",
    texto_preco_promocional: str = "",
    texto_leve_x: str = "",
    texto_pague_y: str = "",
    item_id: int | None = None,
    sessao_id: int | None = None,
) -> tuple[ItemCompra, ResultadoCalculoItem]:
    """Valida todas as entradas do formulario e calcula subtotal/economia via servico.

    Returns:
        Tupla contendo (ItemCompra validado, ResultadoCalculoItem).
    """
    nome_limpo = nome_texto.strip()
    if not nome_limpo:
        raise ErroFormularioItem("Informe o nome do produto.", campo="nome")

    preco_centavos = converter_preco_brl_ui(preco_texto, campo="preco")
    quantidade = converter_quantidade_ui(quantidade_texto, campo="quantidade")
    parametro = montar_parametro_promocao_ui(
        tipo_promocao=tipo_promocao,
        texto_percentual=texto_percentual,
        texto_preco_promocional=texto_preco_promocional,
        texto_leve_x=texto_leve_x,
        texto_pague_y=texto_pague_y,
    )

    campo_erro_promo = {
        TipoPromocao.DESCONTO_PERCENTUAL: "percentual",
        TipoPromocao.PRECO_PROMOCIONAL: "preco_promocional",
        TipoPromocao.LEVE_X_PAGUE_Y: "pague_y",
        TipoPromocao.NENHUMA: "geral",
    }[tipo_promocao]

    try:
        resultado = calcular_item(
            preco_unitario_centavos=preco_centavos,
            quantidade=quantidade,
            tipo_promocao=tipo_promocao,
            parametro_promocao=parametro,
        )
        item = ItemCompra(
            id=item_id,
            sessao_id=sessao_id,
            nome=nome_limpo,
            preco_unitario_centavos=preco_centavos,
            quantidade=quantidade,
            tipo_promocao=tipo_promocao,
            parametro_promocao=parametro,
            subtotal_centavos=resultado.subtotal_centavos,
            economia_centavos=resultado.economia_centavos,
        )
    except (ErroCalculoFinanceiro, ErroValidacaoItem) as erro:
        raise ErroFormularioItem(str(erro), campo=campo_erro_promo) from erro

    return item, resultado


def _formatar_centavos_para_input(centavos: int) -> str:
    """Converte centavos inteiros para string PT-BR sem simbolo monetario."""
    return f"{centavos_para_reais(centavos):.2f}".replace(".", ",")


def criar_bottom_sheet_item(
    on_salvar: Callable[[ItemCompra], None],
    on_cancelar: Callable[[], None],
    item_existente: ItemCompra | None = None,
    sessao_id: int | None = None,
) -> ft.BottomSheet:
    """Cria o BottomSheet responsivo para adicionar ou editar um item do carrinho.

    Args:
        on_salvar: Callback invocado com o ItemCompra validado ao confirmar.
        on_cancelar: Callback invocado ao fechar sem salvar.
        item_existente: Item preenchido em modo edicao, ou None para inclusao.
        sessao_id: ID da sessao ativa para associacao ao item.

    Returns:
        Instancia de ft.BottomSheet pronta para exibicao via page.show_dialog.
    """
    em_edicao = item_existente is not None
    tipo_inicial = (
        item_existente.tipo_promocao if item_existente else TipoPromocao.NENHUMA
    )

    valor_percentual_inicial = ""
    valor_preco_promo_inicial = ""
    valor_leve_inicial = "3"
    valor_pague_inicial = "2"

    if item_existente and item_existente.parametro_promocao:
        if tipo_inicial == TipoPromocao.DESCONTO_PERCENTUAL:
            valor_percentual_inicial = item_existente.parametro_promocao.replace(
                ".", ","
            )
        elif tipo_inicial == TipoPromocao.PRECO_PROMOCIONAL:
            if item_existente.parametro_promocao.isdigit():
                valor_preco_promo_inicial = _formatar_centavos_para_input(
                    int(item_existente.parametro_promocao)
                )
        elif tipo_inicial == TipoPromocao.LEVE_X_PAGUE_Y:
            partes = item_existente.parametro_promocao.split(":")
            if len(partes) == 2:
                valor_leve_inicial, valor_pague_inicial = partes[0], partes[1]

    campo_nome = ft.TextField(
        label="Nome do produto",
        hint_text="Ex.: Arroz 5kg",
        value=item_existente.nome if item_existente else "",
        border_color=BORDA_SUTIL,
        focused_border_color=ROXO_NEON,
        color=TEXTO_PRIMARIO,
        autofocus=not em_edicao,
    )
    campo_preco = ft.TextField(
        label="Preco unitario",
        hint_text="0,00",
        prefix="R$ ",
        value=(
            _formatar_centavos_para_input(item_existente.preco_unitario_centavos)
            if item_existente
            else ""
        ),
        keyboard_type=ft.KeyboardType.NUMBER,
        border_color=BORDA_SUTIL,
        focused_border_color=ROXO_NEON,
        color=TEXTO_PRIMARIO,
        expand=True,
    )
    campo_qtd = ft.TextField(
        label="Qtd",
        value=str(item_existente.quantidade if item_existente else 1),
        keyboard_type=ft.KeyboardType.NUMBER,
        text_align=ft.TextAlign.CENTER,
        border_color=BORDA_SUTIL,
        focused_border_color=ROXO_NEON,
        color=TEXTO_PRIMARIO,
        width=76,
    )

    dropdown_promocao = ft.Dropdown(
        label="Promocao (opcional)",
        value=tipo_inicial.value,
        options=[
            ft.dropdown.Option(
                key=TipoPromocao.NENHUMA.value,
                text="Nenhuma promocao",
            ),
            ft.dropdown.Option(
                key=TipoPromocao.DESCONTO_PERCENTUAL.value,
                text="Desconto percentual (%)",
            ),
            ft.dropdown.Option(
                key=TipoPromocao.PRECO_PROMOCIONAL.value,
                text="Preco promocional unitario",
            ),
            ft.dropdown.Option(
                key=TipoPromocao.LEVE_X_PAGUE_Y.value,
                text="Leve X Pague Y",
            ),
        ],
        expanded_insets=ft.Padding.all(0),
        border_color=BORDA_SUTIL,
        focused_border_color=ROXO_NEON,
        expand=True,
    )

    campo_percentual = ft.TextField(
        label="Percentual de desconto",
        hint_text="Ex.: 15",
        suffix="%",
        value=valor_percentual_inicial,
        keyboard_type=ft.KeyboardType.NUMBER,
        border_color=BORDA_SUTIL,
        focused_border_color=ROXO_NEON,
        color=TEXTO_PRIMARIO,
        visible=tipo_inicial == TipoPromocao.DESCONTO_PERCENTUAL,
    )
    campo_preco_promo = ft.TextField(
        label="Preco promocional unitario",
        hint_text="0,00",
        prefix="R$ ",
        value=valor_preco_promo_inicial,
        keyboard_type=ft.KeyboardType.NUMBER,
        border_color=BORDA_SUTIL,
        focused_border_color=ROXO_NEON,
        color=TEXTO_PRIMARIO,
        visible=tipo_inicial == TipoPromocao.PRECO_PROMOCIONAL,
    )
    campo_leve_x = ft.TextField(
        label="Leve",
        value=valor_leve_inicial,
        keyboard_type=ft.KeyboardType.NUMBER,
        border_color=BORDA_SUTIL,
        focused_border_color=ROXO_NEON,
        color=TEXTO_PRIMARIO,
        expand=True,
    )
    campo_pague_y = ft.TextField(
        label="Pague",
        value=valor_pague_inicial,
        keyboard_type=ft.KeyboardType.NUMBER,
        border_color=BORDA_SUTIL,
        focused_border_color=ROXO_NEON,
        color=TEXTO_PRIMARIO,
        expand=True,
    )
    linha_leve_pague = ft.Row(
        controls=[campo_leve_x, campo_pague_y],
        spacing=ESPACAMENTO_SM,
        visible=tipo_inicial == TipoPromocao.LEVE_X_PAGUE_Y,
    )

    texto_previa_subtotal = ft.Text(
        "R$ 0,00",
        size=TAMANHO_SUBTITULO + 2,
        weight=ft.FontWeight.BOLD,
        color=TEXTO_PRIMARIO,
    )
    texto_previa_economia = ft.Text(
        "Economia: R$ 0,00",
        size=TAMANHO_LEGENDA,
        weight=ft.FontWeight.W_600,
        color=STATUS_ECONOMIA,
    )
    texto_erro_geral = ft.Text(
        "",
        size=TAMANHO_LEGENDA,
        color=STATUS_LIMITE,
        visible=False,
    )

    mapa_campos: dict[str, ft.TextField] = {
        "nome": campo_nome,
        "preco": campo_preco,
        "quantidade": campo_qtd,
        "percentual": campo_percentual,
        "preco_promocional": campo_preco_promo,
        "leve_x": campo_leve_x,
        "pague_y": campo_pague_y,
    }

    def _controle_montado(controle: ft.Control) -> bool:
        try:
            return controle.page is not None
        except RuntimeError:
            return False

    def limpar_erros() -> None:
        for campo in mapa_campos.values():
            campo.error = None
        texto_erro_geral.value = ""
        texto_erro_geral.visible = False

    def obter_tipo_selecionado() -> TipoPromocao:
        valor_bruto = dropdown_promocao.value or TipoPromocao.NENHUMA.value
        return TipoPromocao(valor_bruto)

    def atualizar_previa(atualizar_controles: bool = True) -> None:
        tipo_atual = obter_tipo_selecionado()
        try:
            preco_c = converter_preco_brl_ui(campo_preco.value or "")
            qtd_atual = converter_quantidade_ui(campo_qtd.value or "")
            parametro = montar_parametro_promocao_ui(
                tipo_promocao=tipo_atual,
                texto_percentual=campo_percentual.value or "",
                texto_preco_promocional=campo_preco_promo.value or "",
                texto_leve_x=campo_leve_x.value or "",
                texto_pague_y=campo_pague_y.value or "",
            )
            calc = calcular_item(
                preco_unitario_centavos=preco_c,
                quantidade=qtd_atual,
                tipo_promocao=tipo_atual,
                parametro_promocao=parametro,
            )
            texto_previa_subtotal.value = formatar_brl(calc.subtotal_centavos)
            texto_previa_economia.value = (
                f"Economia: {formatar_brl(calc.economia_centavos)}"
            )
            texto_previa_economia.color = (
                STATUS_ECONOMIA if calc.economia_centavos > 0 else TEXTO_SECUNDARIO
            )
        except (ErroFormularioItem, ErroCalculoFinanceiro, ErroValidacaoItem):
            texto_previa_subtotal.value = "--"
            texto_previa_economia.value = "Preencha os campos para calcular"
            texto_previa_economia.color = TEXTO_SECUNDARIO

        if atualizar_controles and _controle_montado(texto_previa_subtotal):
            texto_previa_subtotal.update()
            texto_previa_economia.update()

    def ao_trocar_promocao(_evento: ft.ControlEvent) -> None:
        limpar_erros()
        tipo_atual = obter_tipo_selecionado()
        campo_percentual.visible = tipo_atual == TipoPromocao.DESCONTO_PERCENTUAL
        campo_preco_promo.visible = tipo_atual == TipoPromocao.PRECO_PROMOCIONAL
        linha_leve_pague.visible = tipo_atual == TipoPromocao.LEVE_X_PAGUE_Y
        atualizar_previa(atualizar_controles=False)
        if _controle_montado(sheet):
            sheet.update()

    def ao_alterar_campo(_evento: ft.ControlEvent) -> None:
        atualizar_previa(atualizar_controles=True)

    def ajustar_qtd(delta: int) -> None:
        atual_txt = (campo_qtd.value or "1").strip()
        atual = int(atual_txt) if atual_txt.isdigit() else 1
        novo_valor = max(1, atual + delta)
        campo_qtd.value = str(novo_valor)
        campo_qtd.error = None
        atualizar_previa(atualizar_controles=False)
        if _controle_montado(sheet):
            sheet.update()

    def confirmar_salvamento(_evento: ft.ControlEvent) -> None:
        limpar_erros()
        try:
            item_validado, _calc = construir_item_do_formulario(
                nome_texto=campo_nome.value or "",
                preco_texto=campo_preco.value or "",
                quantidade_texto=campo_qtd.value or "",
                tipo_promocao=obter_tipo_selecionado(),
                texto_percentual=campo_percentual.value or "",
                texto_preco_promocional=campo_preco_promo.value or "",
                texto_leve_x=campo_leve_x.value or "",
                texto_pague_y=campo_pague_y.value or "",
                item_id=item_existente.id if item_existente else None,
                sessao_id=sessao_id,
            )
        except ErroFormularioItem as erro:
            campo_alvo = mapa_campos.get(erro.campo)
            if campo_alvo is not None:
                campo_alvo.error = str(erro)
            else:
                texto_erro_geral.value = str(erro)
                texto_erro_geral.visible = True
            if _controle_montado(sheet):
                sheet.update()
            return

        on_salvar(item_validado)

    dropdown_promocao.on_select = ao_trocar_promocao
    campo_preco.on_change = ao_alterar_campo
    campo_qtd.on_change = ao_alterar_campo
    campo_percentual.on_change = ao_alterar_campo
    campo_preco_promo.on_change = ao_alterar_campo
    campo_leve_x.on_change = ao_alterar_campo
    campo_pague_y.on_change = ao_alterar_campo

    linha_preco_qtd = ft.Row(
        controls=[
            campo_preco,
            ft.IconButton(
                icon=ft.Icons.REMOVE,
                icon_color=TEXTO_PRIMARIO,
                width=ALTURA_ALVO_TOQUE_MINIMA,
                height=ALTURA_ALVO_TOQUE_MINIMA,
                on_click=lambda _e: ajustar_qtd(-1),
            ),
            campo_qtd,
            ft.IconButton(
                icon=ft.Icons.ADD,
                icon_color=ROXO_NEON,
                width=ALTURA_ALVO_TOQUE_MINIMA,
                height=ALTURA_ALVO_TOQUE_MINIMA,
                on_click=lambda _e: ajustar_qtd(1),
            ),
        ],
        spacing=4,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )

    card_previa = ft.Container(
        content=ft.Row(
            controls=[
                ft.Column(
                    controls=[
                        ft.Text(
                            "Previa do item",
                            size=TAMANHO_LEGENDA,
                            color=TEXTO_SECUNDARIO,
                        ),
                        texto_previa_economia,
                    ],
                    spacing=2,
                    expand=True,
                ),
                texto_previa_subtotal,
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        bgcolor=SUPERFICIE_ELEVADA,
        border=ft.Border.all(1, BORDA_SUTIL),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.all(ESPACAMENTO_MD),
    )

    botao_salvar = ft.Container(
        content=ft.Row(
            controls=[
                ft.Text(
                    "Salvar alteracoes" if em_edicao else "Adicionar ao carrinho",
                    size=TAMANHO_CORPO + 1,
                    weight=ft.FontWeight.BOLD,
                    color=TEXTO_PRIMARIO,
                )
            ],
            alignment=ft.MainAxisAlignment.CENTER,
        ),
        gradient=gradiente_primario(),
        border_radius=ft.BorderRadius.all(RAIO_BOTAO),
        height=ALTURA_BOTAO_PRIMARIO,
        alignment=ft.Alignment.CENTER,
        on_click=confirmar_salvamento,
        expand=True,
    )

    botao_cancelar = ft.OutlinedButton(
        content="Cancelar",
        height=ALTURA_BOTAO_PRIMARIO,
        on_click=lambda _e: on_cancelar(),
        style=ft.ButtonStyle(
            color=TEXTO_SECUNDARIO,
            side=ft.BorderSide(1, BORDA_SUTIL),
            shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
        ),
    )

    atualizar_previa(atualizar_controles=False)

    conteudo_sheet = ft.Container(
        content=ft.Column(
            controls=[
                ft.Text(
                    "Editar item" if em_edicao else "Novo item",
                    size=TAMANHO_TITULO_SECAO,
                    weight=ft.FontWeight.BOLD,
                    color=TEXTO_PRIMARIO,
                ),
                campo_nome,
                linha_preco_qtd,
                ft.Row(controls=[dropdown_promocao]),
                campo_percentual,
                campo_preco_promo,
                linha_leve_pague,
                texto_erro_geral,
                card_previa,
                ft.Row(
                    controls=[botao_cancelar, botao_salvar],
                    spacing=ESPACAMENTO_SM,
                ),
            ],
            spacing=ESPACAMENTO_MD,
            tight=True,
        ),
        padding=ft.Padding.only(
            left=ESPACAMENTO_MD,
            right=ESPACAMENTO_MD,
            top=ESPACAMENTO_SM,
            bottom=ESPACAMENTO_MD + 8,
        ),
        bgcolor=SUPERFICIE_CARD,
        border_radius=ft.BorderRadius.only(
            top_left=RAIO_CARD,
            top_right=RAIO_CARD,
        ),
    )

    sheet = ft.BottomSheet(
        content=conteudo_sheet,
        show_drag_handle=True,
        scrollable=True,
        use_safe_area=True,
        bgcolor=SUPERFICIE_CARD,
    )
    return sheet


__all__ = [
    "ErroFormularioItem",
    "construir_item_do_formulario",
    "converter_preco_brl_ui",
    "converter_quantidade_ui",
    "criar_bottom_sheet_item",
    "montar_parametro_promocao_ui",
]
