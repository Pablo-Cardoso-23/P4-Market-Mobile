"""Modal interativo de Evolucao de Precos por Produto (Inflacao Pessoal)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Final

import flet as ft

from models.item import RegistroPrecoProduto, SugestaoProduto, TipoUnidadeItem
from services.calculadora import formatar_brl
from services.historico_precos import (
    PontoEvolucaoPreco,
    ResumoEvolucaoPreco,
    TendenciaPreco,
    analisar_evolucao_preco,
    formatar_inflacao_acumulada,
)
from ui.theme import (
    ALTURA_ALVO_TOQUE_MINIMA,
    ALTURA_BOTAO_PRIMARIO,
    ESPACAMENTO_MD,
    ESPACAMENTO_SM,
    ESPACAMENTO_XS,
    PaletaTema,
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

MAXIMO_PONTOS_GRAFICO_EVOLUCAO: Final[int] = 6
MAXIMO_CHIPS_PRODUTOS: Final[int] = 8
ALTURA_MAXIMA_BARRA_EVOLUCAO_PX: Final[int] = 84
ALTURA_MINIMA_BARRA_EVOLUCAO_PX: Final[int] = 12
ALTURA_MODAL_EVOLUCAO_PX: Final[int] = 540
RESPIRO_INFERIOR_ROLAGEM_PX: Final[int] = 24
_UNIDADE_INTEIRA: Final[Decimal] = Decimal("1")


def _controle_montado(controle: ft.Control) -> bool:
    """Verifica defensivamente se o controle esta anexado a uma pagina ativa."""
    try:
        return controle.page is not None
    except RuntimeError:
        return False


def formatar_data_completa_br(data_iso: str) -> str:
    """Converte string ISO-8601 em data brasileira 'DD/MM/YYYY'."""
    try:
        return datetime.fromisoformat(data_iso).strftime("%d/%m/%Y")
    except ValueError:
        return data_iso[:10]


def formatar_data_dia_mes_br(data_iso: str) -> str:
    """Converte string ISO-8601 em rotulo compacto 'DD/MM'."""
    try:
        return datetime.fromisoformat(data_iso).strftime("%d/%m")
    except ValueError:
        return data_iso[:5]


def calcular_altura_barra_evolucao_px(
    proporcao_barra: Decimal,
    altura_maxima_px: int = ALTURA_MAXIMA_BARRA_EVOLUCAO_PX,
) -> int:
    """Converte proporcao Decimal [0, 1] em altura inteira de pixels sem float."""
    if proporcao_barra <= Decimal("0") or altura_maxima_px <= 0:
        return ALTURA_MINIMA_BARRA_EVOLUCAO_PX
    pixels_dec = (proporcao_barra * Decimal(altura_maxima_px)).quantize(
        _UNIDADE_INTEIRA, rounding=ROUND_HALF_UP
    )
    pixels = int(pixels_dec)
    return max(ALTURA_MINIMA_BARRA_EVOLUCAO_PX, min(pixels, altura_maxima_px))


def _formatar_preco_com_unidade(
    preco_centavos: int,
    unidade: TipoUnidadeItem,
) -> str:
    """Formata valor em BRL adicionando '/kg' quando a unidade for QUILOGRAMA."""
    sufixo = "/kg" if unidade == TipoUnidadeItem.QUILOGRAMA else ""
    return f"{formatar_brl(preco_centavos)}{sufixo}"


def _formatar_variacao_ponto(
    ponto: PontoEvolucaoPreco,
    paleta: PaletaTema,
) -> tuple[str, str]:
    """Retorna (texto_curto, cor_hex) descrevendo a variacao frente ao registro anterior."""
    if ponto.variacao_anterior is None:
        return "1º registro salvo", paleta.texto_secundario

    var = ponto.variacao_anterior
    perc_fmt = f"{var.percentual_variacao:.1f}".replace(".", ",")
    if var.tendencia == TendenciaPreco.MAIS_BARATO:
        return f"-{perc_fmt}% vs. anterior", paleta.status_economia
    if var.tendencia == TendenciaPreco.MAIS_CARO:
        return f"+{perc_fmt}% vs. anterior", paleta.status_alerta
    return "0,0% vs. anterior", paleta.cor_neutra


def _criar_card_metrica_preco(
    titulo: str,
    valor: str,
    paleta: PaletaTema,
    cor_valor: str | None = None,
) -> ft.Container:
    """Cria celula compacta da grade 2x2 de metricas de preco."""
    return ft.Container(
        content=ft.Column(
            controls=[
                ft.Text(
                    titulo,
                    size=TAMANHO_LEGENDA,
                    color=paleta.texto_secundario,
                ),
                ft.Text(
                    valor,
                    size=TAMANHO_SUBTITULO,
                    weight=ft.FontWeight.BOLD,
                    color=cor_valor or paleta.texto_principal,
                ),
            ],
            spacing=2,
            tight=True,
        ),
        bgcolor=paleta.superficie_elevada,
        border=ft.Border.all(1, paleta.borda_sutil),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.symmetric(horizontal=12, vertical=10),
        expand=True,
    )


def _construir_grafico_barras_evolucao(
    resumo: ResumoEvolucaoPreco,
    paleta: PaletaTema,
) -> ft.Container:
    """Constroi mini-grafico nativo de barras verticais para ate os ultimos 6 registros."""
    pontos_recentes = resumo.pontos[-MAXIMO_PONTOS_GRAFICO_EVOLUCAO:]
    total_exibido = len(pontos_recentes)
    subtitulo_grafico = (
        "1 compra registrada"
        if total_exibido == 1
        else f"Últimos {total_exibido} registros em ordem cronológica"
    )

    colunas_barras: list[ft.Control] = []
    for indice, ponto in enumerate(pontos_recentes):
        reg = ponto.registro
        altura_px = calcular_altura_barra_evolucao_px(ponto.proporcao_barra)
        eh_menor = (
            reg.preco_unitario_centavos == resumo.menor_preco_centavos
            and resumo.total_registros >= 2
        )
        eh_ultimo = indice == total_exibido - 1

        usar_gradiente = eh_ultimo and not eh_menor
        cor_barra = (
            paleta.status_economia
            if eh_menor
            else (None if usar_gradiente else paleta.roxo_neon)
        )

        barra_vertical = ft.Container(
            width=26,
            height=altura_px,
            bgcolor=cor_barra,
            gradient=gradiente_primario(paleta) if usar_gradiente else None,
            border_radius=ft.BorderRadius.only(top_left=6, top_right=6),
            data=f"barra_evolucao:{indice}",
        )

        area_ancorada = ft.Container(
            content=ft.Column(
                controls=[barra_vertical],
                alignment=ft.MainAxisAlignment.END,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            height=ALTURA_MAXIMA_BARRA_EVOLUCAO_PX,
            alignment=ft.Alignment.BOTTOM_CENTER,
        )

        colunas_barras.append(
            ft.Column(
                controls=[
                    ft.Text(
                        formatar_brl(reg.preco_unitario_centavos),
                        size=TAMANHO_LEGENDA - 2,
                        weight=(
                            ft.FontWeight.BOLD
                            if (eh_menor or eh_ultimo)
                            else ft.FontWeight.W_500
                        ),
                        color=(
                            paleta.status_economia
                            if eh_menor
                            else paleta.texto_secundario
                        ),
                        text_align=ft.TextAlign.CENTER,
                        max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    ),
                    area_ancorada,
                    ft.Text(
                        formatar_data_dia_mes_br(reg.data_iso),
                        size=TAMANHO_LEGENDA - 1,
                        color=paleta.texto_secundario,
                        text_align=ft.TextAlign.CENTER,
                    ),
                ],
                spacing=4,
                tight=True,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                expand=True,
            )
        )

    return ft.Container(
        content=ft.Column(
            controls=[
                ft.Row(
                    controls=[
                        ft.Text(
                            "Curva de preços",
                            size=TAMANHO_CORPO,
                            weight=ft.FontWeight.BOLD,
                            color=paleta.texto_principal,
                        ),
                        ft.Text(
                            subtitulo_grafico,
                            size=TAMANHO_LEGENDA - 1,
                            color=paleta.texto_secundario,
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Row(
                    controls=colunas_barras,
                    alignment=ft.MainAxisAlignment.SPACE_AROUND,
                    vertical_alignment=ft.CrossAxisAlignment.END,
                    spacing=6,
                ),
            ],
            spacing=ESPACAMENTO_SM,
            tight=True,
        ),
        bgcolor=paleta.superficie_elevada,
        border=ft.Border.all(1, paleta.borda_sutil),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.all(ESPACAMENTO_MD),
        data="grafico_evolucao_barras",
    )


def _construir_painel_analise(
    resumo: ResumoEvolucaoPreco,
    paleta: PaletaTema,
) -> ft.Column:
    """Monta banner de inflacao, grade 2x2, melhor estabelecimento, grafico e timeline."""
    titulo_inflacao, subtitulo_inflacao = formatar_inflacao_acumulada(resumo)
    if resumo.variacao_acumulada is None:
        cor_banner = paleta.roxo_neon
        icone_banner = ft.Icons.INSIGHTS_ROUNDED
    elif resumo.variacao_acumulada.tendencia == TendenciaPreco.MAIS_BARATO:
        cor_banner = paleta.status_economia
        icone_banner = ft.Icons.TRENDING_DOWN_ROUNDED
    elif resumo.variacao_acumulada.tendencia == TendenciaPreco.MAIS_CARO:
        cor_banner = paleta.status_alerta
        icone_banner = ft.Icons.TRENDING_UP_ROUNDED
    else:
        cor_banner = paleta.cor_neutra
        icone_banner = ft.Icons.TRENDING_FLAT_ROUNDED

    banner_inflacao = ft.Container(
        content=ft.Row(
            controls=[
                ft.Icon(icone_banner, color=cor_banner, size=24),
                ft.Column(
                    controls=[
                        ft.Text(
                            titulo_inflacao,
                            size=TAMANHO_CORPO,
                            weight=ft.FontWeight.BOLD,
                            color=cor_banner,
                        ),
                        ft.Text(
                            subtitulo_inflacao,
                            size=TAMANHO_LEGENDA,
                            color=paleta.texto_secundario,
                        ),
                    ],
                    spacing=2,
                    tight=True,
                    expand=True,
                ),
            ],
            spacing=ESPACAMENTO_SM,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        bgcolor=ft.Colors.with_opacity(
            0.12 if paleta.eh_escuro else 0.09,
            cor_banner,
        ),
        border=ft.Border.all(1, cor_banner),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.all(ESPACAMENTO_SM + 2),
        data="banner_inflacao_pessoal",
    )

    un_pred = resumo.unidade_predominante
    cor_maior = (
        paleta.status_alerta
        if resumo.maior_preco_centavos > resumo.menor_preco_centavos
        else paleta.texto_principal
    )
    grade_metricas = ft.Column(
        controls=[
            ft.Row(
                controls=[
                    _criar_card_metrica_preco(
                        titulo="Menor preço",
                        valor=_formatar_preco_com_unidade(
                            resumo.menor_preco_centavos, un_pred
                        ),
                        paleta=paleta,
                        cor_valor=paleta.status_economia,
                    ),
                    _criar_card_metrica_preco(
                        titulo="Maior preço",
                        valor=_formatar_preco_com_unidade(
                            resumo.maior_preco_centavos, un_pred
                        ),
                        paleta=paleta,
                        cor_valor=cor_maior,
                    ),
                ],
                spacing=ESPACAMENTO_SM,
            ),
            ft.Row(
                controls=[
                    _criar_card_metrica_preco(
                        titulo="Preço médio",
                        valor=_formatar_preco_com_unidade(
                            resumo.preco_medio_centavos, un_pred
                        ),
                        paleta=paleta,
                    ),
                    _criar_card_metrica_preco(
                        titulo="Último preço",
                        valor=_formatar_preco_com_unidade(
                            resumo.ultimo_preco_centavos, un_pred
                        ),
                        paleta=paleta,
                        cor_valor=paleta.roxo_neon,
                    ),
                ],
                spacing=ESPACAMENTO_SM,
            ),
        ],
        spacing=ESPACAMENTO_SM,
        tight=True,
    )

    controles_painel: list[ft.Control] = [
        ft.Row(
            controls=[
                ft.Text(
                    resumo.nome_produto,
                    size=TAMANHO_SUBTITULO + 1,
                    weight=ft.FontWeight.BOLD,
                    color=paleta.texto_principal,
                    expand=True,
                ),
                ft.Text(
                    (
                        "1 compra salva"
                        if resumo.total_registros == 1
                        else f"{resumo.total_registros} compras salvas"
                    ),
                    size=TAMANHO_LEGENDA,
                    color=paleta.texto_secundario,
                ),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        banner_inflacao,
        grade_metricas,
    ]

    if resumo.melhor_estabelecimento is not None:
        badge_estabelecimento = ft.Container(
            content=ft.Row(
                controls=[
                    ft.Icon(
                        ft.Icons.STOREFRONT_ROUNDED,
                        size=18,
                        color=paleta.status_economia,
                    ),
                    ft.Text(
                        f"Menor preço encontrado em: {resumo.melhor_estabelecimento}",
                        size=TAMANHO_LEGENDA,
                        weight=ft.FontWeight.W_600,
                        color=paleta.status_economia,
                        expand=True,
                    ),
                ],
                spacing=6,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            bgcolor=ft.Colors.with_opacity(
                0.10 if paleta.eh_escuro else 0.08,
                paleta.status_economia,
            ),
            border=ft.Border.all(1, paleta.status_economia),
            border_radius=ft.BorderRadius.all(RAIO_CHIP),
            padding=ft.Padding.symmetric(horizontal=12, vertical=8),
            data="badge_melhor_estabelecimento",
        )
        controles_painel.append(badge_estabelecimento)

    controles_painel.append(_construir_grafico_barras_evolucao(resumo, paleta))

    linhas_timeline: list[ft.Control] = []
    for ponto in reversed(resumo.pontos):
        reg = ponto.registro
        texto_var, cor_var = _formatar_variacao_ponto(ponto, paleta)
        texto_local = (
            reg.estabelecimento
            if reg.estabelecimento is not None
            else "Estabelecimento não informado"
        )
        linhas_timeline.append(
            ft.Container(
                content=ft.Row(
                    controls=[
                        ft.Column(
                            controls=[
                                ft.Text(
                                    formatar_data_completa_br(reg.data_iso),
                                    size=TAMANHO_CORPO,
                                    weight=ft.FontWeight.W_600,
                                    color=paleta.texto_principal,
                                ),
                                ft.Text(
                                    texto_local,
                                    size=TAMANHO_LEGENDA,
                                    color=paleta.texto_secundario,
                                ),
                            ],
                            spacing=2,
                            tight=True,
                            expand=True,
                        ),
                        ft.Column(
                            controls=[
                                ft.Text(
                                    _formatar_preco_com_unidade(
                                        reg.preco_unitario_centavos,
                                        reg.unidade,
                                    ),
                                    size=TAMANHO_CORPO,
                                    weight=ft.FontWeight.BOLD,
                                    color=paleta.texto_principal,
                                ),
                                ft.Text(
                                    texto_var,
                                    size=TAMANHO_LEGENDA - 1,
                                    weight=ft.FontWeight.W_600,
                                    color=cor_var,
                                ),
                            ],
                            spacing=2,
                            tight=True,
                            horizontal_alignment=ft.CrossAxisAlignment.END,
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
        )

    controles_painel.append(
        ft.Column(
            controls=[
                ft.Text(
                    "Linha do tempo de compras",
                    size=TAMANHO_CORPO,
                    weight=ft.FontWeight.BOLD,
                    color=paleta.texto_principal,
                ),
                *linhas_timeline,
            ],
            spacing=ESPACAMENTO_XS + 2,
            tight=True,
            data="lista_timeline_evolucao",
        )
    )

    return ft.Column(
        controls=controles_painel,
        spacing=ESPACAMENTO_SM + 2,
        tight=True,
    )


def criar_bottom_sheet_evolucao_preco(
    listar_produtos: Callable[[str], list[SugestaoProduto]],
    listar_historico_produto: Callable[[str], list[RegistroPrecoProduto]],
    on_fechar: Callable[[], None],
    paleta: PaletaTema | None = None,
    produto_inicial: str | None = None,
) -> ft.BottomSheet:
    """Cria BottomSheet de Evolucao de Precos por Produto (Inflacao Pessoal).

    Args:
        listar_produtos: Callback que lista produtos com historico filtrados por termo.
        listar_historico_produto: Callback que retorna a serie cronologica de um produto.
        on_fechar: Callback acionado para fechar o modal.
        paleta: PaletaTema opcional (usa obter_paleta_ativa() quando omitida).
        produto_inicial: Nome opcional de produto para pre-selecao imediata.

    Returns:
        Instancia de ft.BottomSheet pronta para page.show_dialog.
    """
    paleta_efetiva = paleta if paleta is not None else obter_paleta_ativa()
    produtos_base = listar_produtos("")

    cabecalho = ft.Row(
        controls=[
            ft.Row(
                controls=[
                    ft.Icon(
                        ft.Icons.SHOW_CHART_ROUNDED,
                        color=paleta_efetiva.roxo_neon,
                        size=24,
                    ),
                    ft.Column(
                        controls=[
                            ft.Text(
                                "Evolução de Preços",
                                size=TAMANHO_TITULO_SECAO,
                                weight=ft.FontWeight.BOLD,
                                color=paleta_efetiva.texto_principal,
                            ),
                            ft.Text(
                                "Inflação pessoal por produto",
                                size=TAMANHO_LEGENDA,
                                color=paleta_efetiva.texto_secundario,
                            ),
                        ],
                        spacing=1,
                        tight=True,
                    ),
                ],
                spacing=ESPACAMENTO_SM,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                expand=True,
            ),
            ft.IconButton(
                icon=ft.Icons.CLOSE_ROUNDED,
                icon_color=paleta_efetiva.texto_secundario,
                tooltip="Fechar evolução de preços",
                width=ALTURA_ALVO_TOQUE_MINIMA,
                height=ALTURA_ALVO_TOQUE_MINIMA,
                on_click=lambda _e: on_fechar(),
                data="botao_fechar_evolucao",
            ),
        ],
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )

    if not produtos_base:
        estado_vazio = ft.Container(
            content=ft.Column(
                controls=[
                    ft.Icon(
                        ft.Icons.TIMELINE_ROUNDED,
                        size=40,
                        color=paleta_efetiva.roxo_neon,
                    ),
                    ft.Text(
                        "Nenhum histórico de preços ainda",
                        size=TAMANHO_SUBTITULO,
                        weight=ft.FontWeight.BOLD,
                        color=paleta_efetiva.texto_principal,
                        text_align=ft.TextAlign.CENTER,
                    ),
                    ft.Text(
                        "Finalize e salve compras no Carrinho para acompanhar "
                        "a evolução de preços e sua inflação pessoal por produto.",
                        size=TAMANHO_CORPO,
                        color=paleta_efetiva.texto_secundario,
                        text_align=ft.TextAlign.CENTER,
                    ),
                    ft.FilledButton(
                        content="Fechar",
                        height=ALTURA_BOTAO_PRIMARIO,
                        on_click=lambda _e: on_fechar(),
                        style=ft.ButtonStyle(
                            bgcolor=paleta_efetiva.roxo_neon,
                            color=paleta_efetiva.texto_sobre_primaria,
                            shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
                        ),
                    ),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=ESPACAMENTO_SM,
                tight=True,
            ),
            bgcolor=paleta_efetiva.superficie_elevada,
            border=ft.Border.all(1, paleta_efetiva.borda_sutil),
            border_radius=ft.BorderRadius.all(RAIO_CARD),
            padding=ft.Padding.all(ESPACAMENTO_MD + 4),
            data="estado_vazio_evolucao",
        )
        conteudo_vazio = ft.Container(
            content=ft.Column(
                controls=[cabecalho, estado_vazio],
                spacing=ESPACAMENTO_MD,
                tight=True,
            ),
            padding=ft.Padding.only(
                left=ESPACAMENTO_MD,
                right=ESPACAMENTO_MD,
                top=ESPACAMENTO_SM,
                bottom=ESPACAMENTO_MD + 8,
            ),
            bgcolor=paleta_efetiva.superficie_card,
            border_radius=ft.BorderRadius.only(
                top_left=RAIO_CARD,
                top_right=RAIO_CARD,
            ),
        )
        return ft.BottomSheet(
            content=conteudo_vazio,
            show_drag_handle=True,
            scrollable=True,
            use_safe_area=True,
            bgcolor=paleta_efetiva.superficie_card,
        )

    nome_inicial_selecionado = (
        produto_inicial.strip()
        if isinstance(produto_inicial, str) and produto_inicial.strip()
        else produtos_base[0].nome
    )
    produto_selecionado: list[str] = [nome_inicial_selecionado]
    produtos_filtrados: list[list[SugestaoProduto]] = [list(produtos_base)]

    linha_chips_produtos = ft.Row(
        wrap=True,
        spacing=6,
        run_spacing=6,
        data="chips_produtos_evolucao",
    )
    container_analise = ft.Container(
        padding=ft.Padding.only(bottom=RESPIRO_INFERIOR_ROLAGEM_PX),
        data="container_analise_evolucao",
    )

    campo_busca = ft.TextField(
        hint_text="Buscar produto comprado...",
        prefix_icon=ft.Icons.SEARCH_ROUNDED,
        border=obter_borda_campo_texto(paleta=paleta_efetiva),
        color=paleta_efetiva.texto_principal,
        dense=True,
        expand=True,
        data="campo_busca_evolucao",
    )
    botao_limpar_busca = ft.IconButton(
        icon=ft.Icons.CLOSE_ROUNDED,
        icon_color=paleta_efetiva.texto_secundario,
        tooltip="Limpar filtro de produto",
        width=ALTURA_ALVO_TOQUE_MINIMA,
        height=ALTURA_ALVO_TOQUE_MINIMA,
        visible=False,
        data="botao_limpar_busca_evolucao",
    )

    def renderizar_chips() -> None:
        lista_atual = produtos_filtrados[0]
        if not lista_atual:
            termo_txt = (campo_busca.value or "").strip()
            linha_chips_produtos.controls = [
                ft.Text(
                    f"Nenhum produto encontrado para '{termo_txt}'.",
                    size=TAMANHO_LEGENDA,
                    color=paleta_efetiva.texto_secundario,
                )
            ]
            return

        nome_ativo_lower = produto_selecionado[0].lower()
        chips: list[ft.Control] = []
        for prod in lista_atual[:MAXIMO_CHIPS_PRODUTOS]:
            ativo = prod.nome.lower() == nome_ativo_lower
            chips.append(
                ft.Container(
                    content=ft.Row(
                        controls=[
                            ft.Text(
                                prod.nome,
                                size=TAMANHO_LEGENDA,
                                weight=(
                                    ft.FontWeight.BOLD
                                    if ativo
                                    else ft.FontWeight.W_500
                                ),
                                color=(
                                    paleta_efetiva.texto_sobre_primaria
                                    if ativo
                                    else paleta_efetiva.texto_principal
                                ),
                            ),
                            ft.Text(
                                f"{prod.vezes_comprado}x",
                                size=TAMANHO_LEGENDA - 1,
                                color=(
                                    paleta_efetiva.texto_sobre_primaria
                                    if ativo
                                    else paleta_efetiva.texto_secundario
                                ),
                            ),
                        ],
                        spacing=4,
                        tight=True,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    gradient=gradiente_primario(paleta_efetiva) if ativo else None,
                    bgcolor=None if ativo else paleta_efetiva.superficie_elevada,
                    border=(
                        None
                        if ativo
                        else ft.Border.all(1, paleta_efetiva.borda_sutil)
                    ),
                    border_radius=ft.BorderRadius.all(RAIO_CHIP),
                    padding=ft.Padding.symmetric(horizontal=12, vertical=8),
                    on_click=lambda _e, n=prod.nome: selecionar_produto(n),
                    data=f"chip_produto_evolucao:{prod.nome}",
                )
            )
        linha_chips_produtos.controls = chips

    def renderizar_analise() -> None:
        registros = listar_historico_produto(produto_selecionado[0])
        resumo = analisar_evolucao_preco(registros)
        if resumo is None:
            container_analise.content = ft.Text(
                "Selecione um produto com compras salvas para visualizar a análise.",
                size=TAMANHO_CORPO,
                color=paleta_efetiva.texto_secundario,
            )
            return
        container_analise.content = _construir_painel_analise(
            resumo=resumo,
            paleta=paleta_efetiva,
        )

    def selecionar_produto(nome_escolhido: str) -> None:
        produto_selecionado[0] = nome_escolhido
        renderizar_chips()
        renderizar_analise()
        if _controle_montado(sheet):
            sheet.update()

    def ao_alterar_busca(_evento: ft.ControlEvent) -> None:
        termo = (campo_busca.value or "").strip()
        botao_limpar_busca.visible = bool(termo)
        resultados = listar_produtos(termo)
        produtos_filtrados[0] = resultados
        if resultados and not any(
            p.nome.lower() == produto_selecionado[0].lower() for p in resultados
        ):
            produto_selecionado[0] = resultados[0].nome
            renderizar_analise()
        renderizar_chips()
        if _controle_montado(sheet):
            sheet.update()

    def limpar_busca(_evento: ft.ControlEvent) -> None:
        campo_busca.value = ""
        botao_limpar_busca.visible = False
        produtos_filtrados[0] = list(produtos_base)
        renderizar_chips()
        if _controle_montado(sheet):
            sheet.update()

    campo_busca.on_change = ao_alterar_busca
    botao_limpar_busca.on_click = limpar_busca

    renderizar_chips()
    renderizar_analise()

    bloco_selecao = ft.Column(
        controls=[
            ft.Row(
                controls=[campo_busca, botao_limpar_busca],
                spacing=4,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            ft.Text(
                "Produtos mais comprados",
                size=TAMANHO_LEGENDA,
                weight=ft.FontWeight.W_600,
                color=paleta_efetiva.texto_secundario,
            ),
            linha_chips_produtos,
        ],
        spacing=ESPACAMENTO_XS + 2,
        tight=True,
    )

    corpo_rolavel = ft.Column(
        controls=[
            bloco_selecao,
            ft.Divider(height=1, color=paleta_efetiva.borda_sutil),
            container_analise,
        ],
        spacing=ESPACAMENTO_MD,
        scroll=ft.ScrollMode.AUTO,
        expand=True,
        data="corpo_rolavel_evolucao",
    )

    conteudo = ft.Container(
        content=ft.Column(
            controls=[
                cabecalho,
                ft.Divider(height=1, color=paleta_efetiva.borda_sutil),
                corpo_rolavel,
            ],
            spacing=ESPACAMENTO_SM,
            expand=True,
        ),
        height=ALTURA_MODAL_EVOLUCAO_PX,
        padding=ft.Padding.only(
            left=ESPACAMENTO_MD,
            right=ESPACAMENTO_MD,
            top=ESPACAMENTO_SM,
            bottom=0,
        ),
        bgcolor=paleta_efetiva.superficie_card,
        border_radius=ft.BorderRadius.only(
            top_left=RAIO_CARD,
            top_right=RAIO_CARD,
        ),
    )

    sheet = ft.BottomSheet(
        content=conteudo,
        show_drag_handle=True,
        scrollable=True,
        use_safe_area=True,
        size_constraints=ft.BoxConstraints(
            max_height=ALTURA_MODAL_EVOLUCAO_PX + 40,
        ),
        bgcolor=paleta_efetiva.superficie_card,
    )
    return sheet


__all__ = [
    "ALTURA_MAXIMA_BARRA_EVOLUCAO_PX",
    "ALTURA_MINIMA_BARRA_EVOLUCAO_PX",
    "ALTURA_MODAL_EVOLUCAO_PX",
    "MAXIMO_CHIPS_PRODUTOS",
    "MAXIMO_PONTOS_GRAFICO_EVOLUCAO",
    "RESPIRO_INFERIOR_ROLAGEM_PX",
    "calcular_altura_barra_evolucao_px",
    "criar_bottom_sheet_evolucao_preco",
    "formatar_data_completa_br",
    "formatar_data_dia_mes_br",
]
