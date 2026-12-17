"""Modal responsivo para comparacao rapida de embalagens ('Qual Compensa Mais?')."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from typing import Final

import flet as ft

from services.calculadora import (
    ValorMonetarioInvalidoError,
    formatar_brl,
    reais_para_centavos,
)
from services.comparador import (
    ErroComparacaoInvalida,
    OpcaoProduto,
    ResultadoComparacao,
    UnidadeMedida,
    comparar_opcoes,
)
from ui.theme import (
    ALTURA_ALVO_TOQUE_MINIMA,
    ESPACAMENTO_MD,
    ESPACAMENTO_SM,
    RAIO_BOTAO,
    RAIO_CARD,
    RAIO_CHIP,
    TAMANHO_CORPO,
    TAMANHO_LEGENDA,
    TAMANHO_SUBTITULO,
    TAMANHO_TITULO_SECAO,
    gradiente_primario,
    obter_borda_campo_texto,
    obter_paleta_ativa,
)

_FAMILIAS_UNIDADES: Final[dict[str, tuple[str, list[UnidadeMedida]]]] = {
    "MASSA": ("Massa (g / kg)", [UnidadeMedida.G, UnidadeMedida.KG]),
    "VOLUME": ("Volume (ml / L)", [UnidadeMedida.ML, UnidadeMedida.L]),
    "CONTAGEM": ("Unidade (un)", [UnidadeMedida.UN]),
}

_ROTULO_UNIDADE_CURTO: Final[dict[UnidadeMedida, str]] = {
    UnidadeMedida.G: "g",
    UnidadeMedida.KG: "kg",
    UnidadeMedida.ML: "ml",
    UnidadeMedida.L: "L",
    UnidadeMedida.UN: "un",
}


def converter_quantidade_decimal_ui(texto: str) -> Decimal:
    """Converte entrada textual de quantidade/peso em PT-BR para Decimal positivo.

    Args:
        texto: Texto digitado pelo usuario (ex.: '800', '1,2' ou '1.2').

    Returns:
        Instancia de Decimal finita e maior que zero.
    """
    limpo = texto.strip()
    if not limpo:
        raise ErroComparacaoInvalida("Informe a quantidade ou peso.")

    if "," in limpo and "." in limpo:
        raise ErroComparacaoInvalida("Formato numerico invalido para quantidade.")

    normalizado = limpo.replace(",", ".")
    try:
        valor = Decimal(normalizado)
    except InvalidOperation as erro:
        raise ErroComparacaoInvalida(
            "Informe um numero valido para quantidade."
        ) from erro

    if not valor.is_finite() or valor <= Decimal("0"):
        raise ErroComparacaoInvalida("A quantidade deve ser maior que zero.")

    return valor


def _converter_preco_positivo_ui(texto: str) -> int:
    """Converte entrada textual de preco em PT-BR para centavos inteiros (> 0)."""
    limpo = texto.strip()
    if not limpo:
        raise ErroComparacaoInvalida("Informe o preco em reais.")

    try:
        centavos = reais_para_centavos(limpo)
    except ValorMonetarioInvalidoError as erro:
        raise ErroComparacaoInvalida(
            "Preco invalido. Use formato como 14,90."
        ) from erro

    if centavos <= 0:
        raise ErroComparacaoInvalida("O preco deve ser maior que R$ 0,00.")

    return centavos


def criar_bottom_sheet_comparador(
    on_fechar: Callable[[], None],
) -> ft.BottomSheet:
    """Cria o BottomSheet do comparador de embalagens com calculo em tempo real.

    Args:
        on_fechar: Callback executado ao clicar no botao Fechar.

    Returns:
        Instancia de ft.BottomSheet pronta para page.show_dialog.
    """
    paleta = obter_paleta_ativa()
    familia_atual: list[str] = ["MASSA"]
    unidade_a: list[UnidadeMedida] = [UnidadeMedida.G]
    unidade_b: list[UnidadeMedida] = [UnidadeMedida.KG]

    sombra_pill_ativa = ft.BoxShadow(
        spread_radius=0,
        blur_radius=10,
        color=ft.Colors.with_opacity(0.28, paleta.roxo_neon),
        offset=ft.Offset(0, 0),
    )

    pills_familia: dict[str, tuple[ft.Container, ft.Text]] = {}
    linha_unidades_a = ft.Row(spacing=6, tight=True)
    linha_unidades_b = ft.Row(spacing=6, tight=True)

    campo_preco_a = ft.TextField(
        label="Preço",
        hint_text="0,00",
        prefix="R$ ",
        keyboard_type=ft.KeyboardType.NUMBER,
        border=obter_borda_campo_texto(paleta=paleta),
        color=paleta.texto_principal,
        expand=True,
    )
    campo_qtd_a = ft.TextField(
        label="Quantidade",
        hint_text="Ex.: 800",
        keyboard_type=ft.KeyboardType.NUMBER,
        border=obter_borda_campo_texto(paleta=paleta),
        color=paleta.texto_principal,
        expand=True,
    )

    campo_preco_b = ft.TextField(
        label="Preço",
        hint_text="0,00",
        prefix="R$ ",
        keyboard_type=ft.KeyboardType.NUMBER,
        border=obter_borda_campo_texto(paleta=paleta),
        color=paleta.texto_principal,
        expand=True,
    )
    campo_qtd_b = ft.TextField(
        label="Quantidade",
        hint_text="Ex.: 1,2",
        keyboard_type=ft.KeyboardType.NUMBER,
        border=obter_borda_campo_texto(paleta=paleta),
        color=paleta.texto_principal,
        expand=True,
    )

    badge_vencedora_a = ft.Container(
        content=ft.Text(
            "Mais econômica",
            size=TAMANHO_LEGENDA - 1,
            weight=ft.FontWeight.BOLD,
            color=paleta.status_economia,
        ),
        bgcolor=paleta.superficie_card,
        border=ft.Border.all(1, paleta.status_economia),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.symmetric(horizontal=8, vertical=3),
        visible=False,
    )
    badge_vencedora_b = ft.Container(
        content=ft.Text(
            "Mais econômica",
            size=TAMANHO_LEGENDA - 1,
            weight=ft.FontWeight.BOLD,
            color=paleta.status_economia,
        ),
        bgcolor=paleta.superficie_card,
        border=ft.Border.all(1, paleta.status_economia),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.symmetric(horizontal=8, vertical=3),
        visible=False,
    )

    card_opcao_a = ft.Container(
        content=ft.Column(
            controls=[
                ft.Row(
                    controls=[
                        ft.Row(
                            controls=[
                                ft.Text(
                                    "Opção A",
                                    size=TAMANHO_SUBTITULO,
                                    weight=ft.FontWeight.BOLD,
                                    color=paleta.texto_principal,
                                ),
                                badge_vencedora_a,
                            ],
                            spacing=ESPACAMENTO_SM,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        linha_unidades_a,
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Row(
                    controls=[campo_preco_a, campo_qtd_a],
                    spacing=ESPACAMENTO_SM,
                ),
            ],
            spacing=ESPACAMENTO_SM,
            tight=True,
        ),
        bgcolor=paleta.superficie_elevada,
        border=ft.Border.all(1, paleta.borda_sutil),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.all(12),
        animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT),
    )

    card_opcao_b = ft.Container(
        content=ft.Column(
            controls=[
                ft.Row(
                    controls=[
                        ft.Row(
                            controls=[
                                ft.Text(
                                    "Opção B",
                                    size=TAMANHO_SUBTITULO,
                                    weight=ft.FontWeight.BOLD,
                                    color=paleta.texto_principal,
                                ),
                                badge_vencedora_b,
                            ],
                            spacing=ESPACAMENTO_SM,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        linha_unidades_b,
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Row(
                    controls=[campo_preco_b, campo_qtd_b],
                    spacing=ESPACAMENTO_SM,
                ),
            ],
            spacing=ESPACAMENTO_SM,
            tight=True,
        ),
        bgcolor=paleta.superficie_elevada,
        border=ft.Border.all(1, paleta.borda_sutil),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.all(12),
        animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT),
    )

    texto_resumo = ft.Text(
        "Preencha preço e quantidade das duas opções para comparar.",
        size=TAMANHO_CORPO,
        weight=ft.FontWeight.W_600,
        color=paleta.texto_secundario,
    )
    texto_detalhe_precos = ft.Text(
        "",
        size=TAMANHO_LEGENDA,
        color=paleta.texto_secundario,
        visible=False,
    )
    card_resultado = ft.Container(
        content=ft.Column(
            controls=[texto_resumo, texto_detalhe_precos],
            spacing=4,
            tight=True,
        ),
        bgcolor=paleta.superficie_elevada,
        border=ft.Border.all(1, paleta.borda_sutil),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.all(ESPACAMENTO_MD),
        animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT),
    )

    def _controle_montado(controle: ft.Control) -> bool:
        try:
            return controle.page is not None
        except RuntimeError:
            return False

    def _aplicar_resultado_visual(resultado: ResultadoComparacao | None) -> None:
        if resultado is None:
            badge_vencedora_a.visible = False
            badge_vencedora_b.visible = False
            card_opcao_a.border = ft.Border.all(1, paleta.borda_sutil)
            card_opcao_b.border = ft.Border.all(1, paleta.borda_sutil)
            card_resultado.border = ft.Border.all(1, paleta.borda_sutil)
            texto_resumo.value = (
                "Preencha preço e quantidade das duas opções para comparar."
            )
            texto_resumo.color = paleta.texto_secundario
            texto_detalhe_precos.value = ""
            texto_detalhe_precos.visible = False
            return

        venceu_a = resultado.vencedora == "A"
        venceu_b = resultado.vencedora == "B"
        badge_vencedora_a.visible = venceu_a
        badge_vencedora_b.visible = venceu_b
        card_opcao_a.border = ft.Border.all(
            1.5 if venceu_a else 1,
            paleta.status_economia if venceu_a else paleta.borda_sutil,
        )
        card_opcao_b.border = ft.Border.all(
            1.5 if venceu_b else 1,
            paleta.status_economia if venceu_b else paleta.borda_sutil,
        )

        cor_destaque = (
            paleta.status_economia
            if resultado.vencedora is not None
            else paleta.roxo_neon
        )
        card_resultado.border = ft.Border.all(1.5, cor_destaque)
        texto_resumo.value = resultado.resumo_texto
        texto_resumo.color = cor_destaque
        texto_detalhe_precos.value = (
            f"Opção A: {formatar_brl(resultado.preco_base_a)} / "
            f"{resultado.rotulo_unidade_base}   |   "
            f"Opção B: {formatar_brl(resultado.preco_base_b)} / "
            f"{resultado.rotulo_unidade_base}"
        )
        texto_detalhe_precos.visible = True

    def recalcular(atualizar_tela: bool = True) -> None:
        for campo in (campo_preco_a, campo_qtd_a, campo_preco_b, campo_qtd_b):
            campo.error = None

        textos = (
            (campo_preco_a.value or "").strip(),
            (campo_qtd_a.value or "").strip(),
            (campo_preco_b.value or "").strip(),
            (campo_qtd_b.value or "").strip(),
        )
        if not all(textos):
            _aplicar_resultado_visual(None)
            if atualizar_tela and _controle_montado(sheet):
                sheet.update()
            return

        try:
            preco_a = _converter_preco_positivo_ui(campo_preco_a.value or "")
        except ErroComparacaoInvalida as erro:
            campo_preco_a.error = str(erro)
            _aplicar_resultado_visual(None)
            if atualizar_tela and _controle_montado(sheet):
                sheet.update()
            return

        try:
            qtd_a = converter_quantidade_decimal_ui(campo_qtd_a.value or "")
        except ErroComparacaoInvalida as erro:
            campo_qtd_a.error = str(erro)
            _aplicar_resultado_visual(None)
            if atualizar_tela and _controle_montado(sheet):
                sheet.update()
            return

        try:
            preco_b = _converter_preco_positivo_ui(campo_preco_b.value or "")
        except ErroComparacaoInvalida as erro:
            campo_preco_b.error = str(erro)
            _aplicar_resultado_visual(None)
            if atualizar_tela and _controle_montado(sheet):
                sheet.update()
            return

        try:
            qtd_b = converter_quantidade_decimal_ui(campo_qtd_b.value or "")
        except ErroComparacaoInvalida as erro:
            campo_qtd_b.error = str(erro)
            _aplicar_resultado_visual(None)
            if atualizar_tela and _controle_montado(sheet):
                sheet.update()
            return

        try:
            resultado = comparar_opcoes(
                OpcaoProduto(
                    rotulo="Opção A",
                    preco_centavos=preco_a,
                    quantidade=qtd_a,
                    unidade=unidade_a[0],
                ),
                OpcaoProduto(
                    rotulo="Opção B",
                    preco_centavos=preco_b,
                    quantidade=qtd_b,
                    unidade=unidade_b[0],
                ),
            )
            _aplicar_resultado_visual(resultado)
        except ErroComparacaoInvalida:
            _aplicar_resultado_visual(None)

        if atualizar_tela and _controle_montado(sheet):
            sheet.update()

    def _construir_pills_unidade(
        alvo_unidade: list[UnidadeMedida],
        linha_destino: ft.Row,
        prefixo_data: str,
    ) -> None:
        _, unidades_disponiveis = _FAMILIAS_UNIDADES[familia_atual[0]]
        controles: list[ft.Control] = []

        def selecionar_unidade(nova_un: UnidadeMedida) -> None:
            alvo_unidade[0] = nova_un
            _construir_pills_unidade(alvo_unidade, linha_destino, prefixo_data)
            recalcular(atualizar_tela=True)

        for un in unidades_disponiveis:
            ativa = alvo_unidade[0] == un
            pill = ft.Container(
                content=ft.Text(
                    _ROTULO_UNIDADE_CURTO[un],
                    size=TAMANHO_LEGENDA,
                    weight=ft.FontWeight.BOLD if ativa else ft.FontWeight.W_500,
                    color=paleta.texto_principal if ativa else paleta.texto_secundario,
                ),
                data=f"{prefixo_data}:{un.value}",
                bgcolor=paleta.roxo_suave_fundo if ativa else paleta.superficie_card,
                border=ft.Border.all(
                    1.5 if ativa else 1,
                    paleta.roxo_neon if ativa else paleta.borda_sutil,
                ),
                border_radius=ft.BorderRadius.all(10),
                padding=ft.Padding.symmetric(horizontal=12, vertical=6),
                animate=ft.Animation(160, ft.AnimationCurve.EASE_OUT),
                on_click=lambda _e, u=un: selecionar_unidade(u),
            )
            controles.append(pill)

        linha_destino.controls = controles

    def _atualizar_estilos_familia() -> None:
        for chave, (pill, texto) in pills_familia.items():
            ativa = chave == familia_atual[0]
            pill.bgcolor = paleta.roxo_suave_fundo if ativa else paleta.superficie_card
            pill.border = ft.Border.all(
                1.5 if ativa else 1,
                paleta.roxo_neon if ativa else paleta.borda_sutil,
            )
            pill.shadow = sombra_pill_ativa if ativa else None
            texto.color = (
                paleta.texto_principal if ativa else paleta.texto_secundario
            )
            texto.weight = ft.FontWeight.BOLD if ativa else ft.FontWeight.W_500

    def selecionar_familia(nova_familia: str) -> None:
        familia_atual[0] = nova_familia
        _, unidades = _FAMILIAS_UNIDADES[nova_familia]
        unidade_a[0] = unidades[0]
        unidade_b[0] = unidades[-1]
        _atualizar_estilos_familia()
        _construir_pills_unidade(unidade_a, linha_unidades_a, "A")
        _construir_pills_unidade(unidade_b, linha_unidades_b, "B")
        recalcular(atualizar_tela=True)

    def limpar_campos(_evento: ft.ControlEvent) -> None:
        for campo in (campo_preco_a, campo_qtd_a, campo_preco_b, campo_qtd_b):
            campo.value = ""
            campo.error = None
        _aplicar_resultado_visual(None)
        if _controle_montado(sheet):
            sheet.update()

    controles_familia: list[ft.Control] = []
    for chave_fam, (rotulo_fam, _uns) in _FAMILIAS_UNIDADES.items():
        texto_fam = ft.Text(
            rotulo_fam,
            size=TAMANHO_LEGENDA,
            color=paleta.texto_secundario,
            text_align=ft.TextAlign.CENTER,
            max_lines=1,
            overflow=ft.TextOverflow.ELLIPSIS,
        )
        pill_fam = ft.Container(
            content=texto_fam,
            data=f"FAMILIA:{chave_fam}",
            height=44,
            border_radius=ft.BorderRadius.all(12),
            padding=ft.Padding.symmetric(horizontal=8, vertical=6),
            alignment=ft.Alignment.CENTER,
            animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT),
            expand=True,
            on_click=lambda _e, f=chave_fam: selecionar_familia(f),
        )
        pills_familia[chave_fam] = (pill_fam, texto_fam)
        controles_familia.append(pill_fam)

    _atualizar_estilos_familia()
    _construir_pills_unidade(unidade_a, linha_unidades_a, "A")
    _construir_pills_unidade(unidade_b, linha_unidades_b, "B")

    for campo in (campo_preco_a, campo_qtd_a, campo_preco_b, campo_qtd_b):
        campo.on_change = lambda _e: recalcular(atualizar_tela=True)

    botao_limpar = ft.OutlinedButton(
        content="Limpar",
        height=ALTURA_ALVO_TOQUE_MINIMA,
        on_click=limpar_campos,
        style=ft.ButtonStyle(
            color=paleta.texto_secundario,
            side=ft.BorderSide(1, paleta.borda_sutil),
            shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
        ),
    )

    botao_fechar = ft.Container(
        content=ft.Text(
            "Fechar",
            size=TAMANHO_CORPO,
            weight=ft.FontWeight.BOLD,
            color=paleta.texto_sobre_primaria,
            text_align=ft.TextAlign.CENTER,
        ),
        gradient=gradiente_primario(paleta),
        border_radius=ft.BorderRadius.all(RAIO_BOTAO),
        height=ALTURA_ALVO_TOQUE_MINIMA,
        alignment=ft.Alignment.CENTER,
        on_click=lambda _e: on_fechar(),
        expand=True,
    )

    conteudo_sheet = ft.Container(
        content=ft.Column(
            controls=[
                ft.Column(
                    controls=[
                        ft.Text(
                            "Qual compensa mais?",
                            size=TAMANHO_TITULO_SECAO,
                            weight=ft.FontWeight.BOLD,
                            color=paleta.texto_principal,
                        ),
                        ft.Text(
                            "Compare duas embalagens pelo preço unitário equivalente",
                            size=TAMANHO_LEGENDA,
                            color=paleta.texto_secundario,
                        ),
                    ],
                    spacing=2,
                    tight=True,
                ),
                ft.Row(controls=controles_familia, spacing=ESPACAMENTO_SM),
                card_opcao_a,
                card_opcao_b,
                card_resultado,
                ft.Row(
                    controls=[botao_limpar, botao_fechar],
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
        bgcolor=paleta.superficie_card,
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
        bgcolor=paleta.superficie_card,
    )
    return sheet


__all__ = [
    "converter_quantidade_decimal_ui",
    "criar_bottom_sheet_comparador",
]
