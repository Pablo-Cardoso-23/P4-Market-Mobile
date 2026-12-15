"""Modal responsivo para inclusao e edicao de itens com previa financeira em tempo real."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

import flet as ft

from models.item import (
    CategoriaItem,
    ErroValidacaoItem,
    ItemCompra,
    ResultadoCalculoItem,
    SugestaoProduto,
    TipoPromocao,
    TipoUnidadeItem,
)
from services.calculadora import (
    ErroCalculoFinanceiro,
    PesoInvalidoError,
    ValorMonetarioInvalidoError,
    calcular_item,
    centavos_para_reais,
    converter_entrada_peso_para_gramas,
    formatar_brl,
    reais_para_centavos,
)
from services.categorias import obter_rotulo_categoria
from services.historico_precos import ErroHistoricoPreco, avaliar_variacao_preco
from ui.theme import (
    ALTURA_ALVO_TOQUE_MINIMA,
    ALTURA_BOTAO_PRIMARIO,
    ESPACAMENTO_MD,
    ESPACAMENTO_SM,
    RAIO_BOTAO,
    RAIO_CARD,
    RAIO_CHIP,
    TAMANHO_CORPO,
    TAMANHO_LEGENDA,
    TAMANHO_SUBTITULO,
    TAMANHO_TITULO_SECAO,
    adaptar_cor_status,
    gradiente_primario,
    obter_borda_campo_texto,
    obter_paleta_ativa,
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
    unidade: TipoUnidadeItem = TipoUnidadeItem.UNIDADE,
    peso_texto: str = "",
    peso_em_kg: bool = True,
    categoria: CategoriaItem = CategoriaItem.OUTROS,
) -> tuple[ItemCompra, ResultadoCalculoItem]:
    """Valida todas as entradas do formulario e calcula subtotal/economia via servico.

    Returns:
        Tupla contendo (ItemCompra validado, ResultadoCalculoItem).
    """
    nome_limpo = nome_texto.strip()
    if not nome_limpo:
        raise ErroFormularioItem("Informe o nome do produto.", campo="nome")

    preco_centavos = converter_preco_brl_ui(preco_texto, campo="preco")

    peso_gramas: int | None = None
    if unidade == TipoUnidadeItem.QUILOGRAMA:
        quantidade = 1
        try:
            peso_gramas = converter_entrada_peso_para_gramas(
                peso_texto,
                em_quilogramas=peso_em_kg,
            )
        except PesoInvalidoError as erro:
            raise ErroFormularioItem(str(erro), campo="peso") from erro
    else:
        quantidade = converter_quantidade_ui(
            quantidade_texto,
            campo="quantidade",
        )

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
            unidade=unidade,
            peso_gramas=peso_gramas,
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
            unidade=unidade,
            peso_gramas=peso_gramas,
            categoria=categoria,
        )
    except (ErroCalculoFinanceiro, ErroValidacaoItem) as erro:
        raise ErroFormularioItem(str(erro), campo=campo_erro_promo) from erro

    return item, resultado


def _formatar_centavos_para_input(centavos: int) -> str:
    """Converte centavos inteiros para string PT-BR sem simbolo monetario."""
    return f"{centavos_para_reais(centavos):.2f}".replace(".", ",")


def _formatar_peso_para_input(peso_gramas: int) -> tuple[str, bool]:
    """Formata gramas para preenchimento inicial do campo (texto, em_quilogramas)."""
    if peso_gramas < 1000:
        return str(peso_gramas), False
    em_kg = Decimal(peso_gramas) / Decimal("1000")
    texto = f"{em_kg:.3f}".rstrip("0").rstrip(".").replace(".", ",")
    return texto, True


def criar_bottom_sheet_item(
    on_salvar: Callable[[ItemCompra], None],
    on_cancelar: Callable[[], None],
    item_existente: ItemCompra | None = None,
    sessao_id: int | None = None,
    buscar_sugestoes: Callable[[str], list[SugestaoProduto]] | None = None,
    nome_inicial: str | None = None,
) -> ft.BottomSheet:
    """Cria o BottomSheet responsivo para adicionar ou editar um item do carrinho.

    Args:
        on_salvar: Callback invocado com o ItemCompra validado ao confirmar.
        on_cancelar: Callback invocado ao fechar sem salvar.
        item_existente: Item preenchido em modo edicao, ou None para inclusao.
        sessao_id: ID da sessao ativa para associacao ao item.
        buscar_sugestoes: Callback opcional para autocomplete de produtos ja comprados.
        nome_inicial: Nome pre-preenchido opcional (ex.: vindo da Lista de Compras).

    Returns:
        Instancia de ft.BottomSheet pronta para exibicao via page.show_dialog.
    """
    paleta = obter_paleta_ativa()
    em_edicao = item_existente is not None
    unidade_inicial = (
        item_existente.unidade if item_existente else TipoUnidadeItem.UNIDADE
    )
    tipo_inicial = (
        item_existente.tipo_promocao if item_existente else TipoPromocao.NENHUMA
    )

    valor_peso_inicial = ""
    peso_em_kg_inicial = True
    if (
        item_existente
        and item_existente.unidade == TipoUnidadeItem.QUILOGRAMA
        and item_existente.peso_gramas is not None
    ):
        valor_peso_inicial, peso_em_kg_inicial = _formatar_peso_para_input(
            item_existente.peso_gramas
        )

    unidade_selecionada: list[TipoUnidadeItem] = [unidade_inicial]
    peso_em_kg: list[bool] = [peso_em_kg_inicial]
    categoria_inicial = (
        item_existente.categoria if item_existente else CategoriaItem.OUTROS
    )
    categoria_selecionada: list[CategoriaItem] = [categoria_inicial]
    categoria_alterada_manualmente: list[bool] = [em_edicao]
    pills_categoria: dict[CategoriaItem, tuple[ft.Container, ft.Text]] = {}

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

    nome_pre_preenchido = (
        nome_inicial.strip()
        if (item_existente is None and isinstance(nome_inicial, str))
        else ""
    )

    campo_nome = ft.TextField(
        label="Nome do produto",
        hint_text="Ex.: Arroz 5kg",
        value=(
            item_existente.nome
            if item_existente
            else nome_pre_preenchido
        ),
        border=obter_borda_campo_texto(paleta=paleta),
        color=paleta.texto_principal,
        autofocus=(not em_edicao) and (not bool(nome_pre_preenchido)),
    )
    campo_preco = ft.TextField(
        label=(
            "Preço por kg (R$)"
            if unidade_inicial == TipoUnidadeItem.QUILOGRAMA
            else "Preço unitário"
        ),
        hint_text="0,00",
        prefix="R$ ",
        value=(
            _formatar_centavos_para_input(item_existente.preco_unitario_centavos)
            if item_existente
            else ""
        ),
        keyboard_type=ft.KeyboardType.NUMBER,
        border=obter_borda_campo_texto(paleta=paleta),
        color=paleta.texto_principal,
        autofocus=bool(nome_pre_preenchido),
        expand=True,
    )
    campo_qtd = ft.TextField(
        label="Qtd",
        value=str(item_existente.quantidade if item_existente else 1),
        keyboard_type=ft.KeyboardType.NUMBER,
        text_align=ft.TextAlign.CENTER,
        border=obter_borda_campo_texto(paleta=paleta),
        color=paleta.texto_principal,
        width=76,
    )
    campo_peso = ft.TextField(
        label="Peso",
        hint_text="Ex.: 0,650" if peso_em_kg_inicial else "Ex.: 650",
        value=valor_peso_inicial,
        keyboard_type=ft.KeyboardType.NUMBER,
        border=obter_borda_campo_texto(paleta=paleta),
        color=paleta.texto_principal,
        width=110,
        data="campo_peso",
    )

    opcoes_promocao: list[tuple[TipoPromocao, str, ft.IconData]] = [
        (
            TipoPromocao.NENHUMA,
            "Nenhuma",
            ft.Icons.REMOVE_CIRCLE_OUTLINE_ROUNDED,
        ),
        (
            TipoPromocao.DESCONTO_PERCENTUAL,
            "Desconto (%)",
            ft.Icons.PERCENT_ROUNDED,
        ),
        (
            TipoPromocao.PRECO_PROMOCIONAL,
            "Preço promo",
            ft.Icons.LOCAL_OFFER_ROUNDED,
        ),
        (
            TipoPromocao.LEVE_X_PAGUE_Y,
            "Leve X Pague Y",
            ft.Icons.LAYERS_ROUNDED,
        ),
    ]

    tipo_selecionado: list[TipoPromocao] = [tipo_inicial]
    cards_promocao: dict[TipoPromocao, tuple[ft.Container, ft.Icon, ft.Text]] = {}
    sombra_card_ativo = ft.BoxShadow(
        spread_radius=0,
        blur_radius=12,
        color=ft.Colors.with_opacity(0.28, paleta.roxo_neon),
        offset=ft.Offset(0, 0),
    )

    campo_percentual = ft.TextField(
        label="Percentual de desconto",
        hint_text="Ex.: 15",
        suffix="%",
        value=valor_percentual_inicial,
        keyboard_type=ft.KeyboardType.NUMBER,
        border=obter_borda_campo_texto(paleta=paleta),
        color=paleta.texto_principal,
        visible=tipo_inicial == TipoPromocao.DESCONTO_PERCENTUAL,
    )
    campo_preco_promo = ft.TextField(
        label=(
            "Preço promocional por kg"
            if unidade_inicial == TipoUnidadeItem.QUILOGRAMA
            else "Preço promocional unitário"
        ),
        hint_text="0,00",
        prefix="R$ ",
        value=valor_preco_promo_inicial,
        keyboard_type=ft.KeyboardType.NUMBER,
        border=obter_borda_campo_texto(paleta=paleta),
        color=paleta.texto_principal,
        visible=tipo_inicial == TipoPromocao.PRECO_PROMOCIONAL,
    )
    campo_leve_x = ft.TextField(
        label="Leve",
        value=valor_leve_inicial,
        keyboard_type=ft.KeyboardType.NUMBER,
        border=obter_borda_campo_texto(paleta=paleta),
        color=paleta.texto_principal,
        expand=True,
    )
    campo_pague_y = ft.TextField(
        label="Pague",
        value=valor_pague_inicial,
        keyboard_type=ft.KeyboardType.NUMBER,
        border=obter_borda_campo_texto(paleta=paleta),
        color=paleta.texto_principal,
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
        color=paleta.texto_principal,
    )
    texto_previa_economia = ft.Text(
        "Economia: R$ 0,00",
        size=TAMANHO_LEGENDA,
        weight=ft.FontWeight.W_600,
        color=paleta.status_economia,
    )
    texto_erro_geral = ft.Text(
        "",
        size=TAMANHO_LEGENDA,
        color=paleta.status_limite,
        visible=False,
    )

    sugestao_ativa: list[SugestaoProduto | None] = [None]
    coluna_sugestoes = ft.Column(spacing=4, tight=True)
    painel_sugestoes = ft.Container(
        content=coluna_sugestoes,
        visible=False,
        bgcolor=paleta.superficie_card,
        border=ft.Border.all(1, paleta.borda_sutil),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.all(6),
        data="painel_sugestoes",
    )

    texto_variacao = ft.Text(
        "",
        size=TAMANHO_LEGENDA,
        weight=ft.FontWeight.W_600,
        color=paleta.texto_secundario,
    )
    badge_variacao = ft.Container(
        content=texto_variacao,
        visible=False,
        bgcolor=paleta.superficie_elevada,
        border=ft.Border.all(1, paleta.borda_sutil),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.symmetric(horizontal=10, vertical=6),
        data="badge_variacao_preco",
    )

    mapa_campos: dict[str, ft.TextField] = {
        "nome": campo_nome,
        "preco": campo_preco,
        "quantidade": campo_qtd,
        "peso": campo_peso,
        "percentual": campo_percentual,
        "preco_promocional": campo_preco_promo,
        "leve_x": campo_leve_x,
        "pague_y": campo_pague_y,
    }

    pills_modo_unidade: dict[TipoUnidadeItem, tuple[ft.Container, ft.Text]] = {}
    pills_escala_peso: dict[bool, tuple[ft.Container, ft.Text]] = {}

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
        return tipo_selecionado[0]

    def obter_unidade_selecionada() -> TipoUnidadeItem:
        return unidade_selecionada[0]

    def aplicar_estilo_cards_promocao() -> None:
        atual = obter_tipo_selecionado()
        por_peso = obter_unidade_selecionada() == TipoUnidadeItem.QUILOGRAMA
        for tipo_card, (card, icone, rotulo) in cards_promocao.items():
            desabilitado = (
                por_peso and tipo_card == TipoPromocao.LEVE_X_PAGUE_Y
            )
            ativo = (not desabilitado) and (tipo_card == atual)
            card.opacity = 0.38 if desabilitado else 1.0
            card.bgcolor = paleta.roxo_suave_fundo if ativo else paleta.superficie_card
            card.border = ft.Border.all(
                1.5 if ativo else 1,
                paleta.roxo_neon if ativo else paleta.borda_sutil,
            )
            card.shadow = sombra_card_ativo if ativo else None
            icone.color = paleta.roxo_neon if ativo else paleta.texto_secundario
            rotulo.color = (
                paleta.texto_principal if ativo else paleta.texto_secundario
            )
            rotulo.weight = ft.FontWeight.BOLD if ativo else ft.FontWeight.W_500

    def atualizar_previa(atualizar_controles: bool = True) -> None:
        tipo_atual = obter_tipo_selecionado()
        un_atual = obter_unidade_selecionada()
        try:
            preco_c = converter_preco_brl_ui(campo_preco.value or "")
            if un_atual == TipoUnidadeItem.QUILOGRAMA:
                qtd_atual = 1
                peso_g: int | None = converter_entrada_peso_para_gramas(
                    campo_peso.value or "",
                    em_quilogramas=peso_em_kg[0],
                )
            else:
                qtd_atual = converter_quantidade_ui(campo_qtd.value or "")
                peso_g = None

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
                unidade=un_atual,
                peso_gramas=peso_g,
            )
            texto_previa_subtotal.value = formatar_brl(calc.subtotal_centavos)
            texto_previa_economia.value = (
                f"Economia: {formatar_brl(calc.economia_centavos)}"
            )
            texto_previa_economia.color = (
                paleta.status_economia
                if calc.economia_centavos > 0
                else paleta.texto_secundario
            )
        except (
            ErroFormularioItem,
            ErroCalculoFinanceiro,
            ErroValidacaoItem,
        ):
            texto_previa_subtotal.value = "--"
            texto_previa_economia.value = "Preencha os campos para calcular"
            texto_previa_economia.color = paleta.texto_secundario

        if atualizar_controles and _controle_montado(texto_previa_subtotal):
            texto_previa_subtotal.update()
            texto_previa_economia.update()

    def ao_trocar_promocao(novo_tipo: TipoPromocao) -> None:
        if (
            obter_unidade_selecionada() == TipoUnidadeItem.QUILOGRAMA
            and novo_tipo == TipoPromocao.LEVE_X_PAGUE_Y
        ):
            return
        limpar_erros()
        tipo_selecionado[0] = novo_tipo
        aplicar_estilo_cards_promocao()
        campo_percentual.visible = novo_tipo == TipoPromocao.DESCONTO_PERCENTUAL
        campo_preco_promo.visible = novo_tipo == TipoPromocao.PRECO_PROMOCIONAL
        linha_leve_pague.visible = novo_tipo == TipoPromocao.LEVE_X_PAGUE_Y
        atualizar_previa(atualizar_controles=False)
        if _controle_montado(sheet):
            sheet.update()

    def atualizar_variacao_preco(atualizar_controles: bool = True) -> None:
        sug = sugestao_ativa[0]
        if sug is None or sug.ultimo_preco_centavos <= 0:
            badge_variacao.visible = False
            if atualizar_controles and _controle_montado(badge_variacao):
                badge_variacao.update()
            return

        try:
            preco_atual = converter_preco_brl_ui(campo_preco.value or "")
            variacao = avaliar_variacao_preco(
                preco_atual_centavos=preco_atual,
                ultimo_preco_centavos=sug.ultimo_preco_centavos,
            )
        except (ErroFormularioItem, ErroHistoricoPreco):
            badge_variacao.visible = False
            if atualizar_controles and _controle_montado(badge_variacao):
                badge_variacao.update()
            return

        cor_var = adaptar_cor_status(variacao.cor_hex, paleta)
        texto_variacao.value = variacao.mensagem
        texto_variacao.color = cor_var
        badge_variacao.border = ft.Border.all(1, cor_var)
        badge_variacao.visible = True
        if atualizar_controles and _controle_montado(badge_variacao):
            badge_variacao.update()

    def aplicar_estilo_pills_categoria() -> None:
        cat_atual = categoria_selecionada[0]
        for cat_op, (pill_cat, txt_cat) in pills_categoria.items():
            ativo = cat_op == cat_atual
            pill_cat.bgcolor = (
                paleta.roxo_suave_fundo if ativo else paleta.superficie_card
            )
            pill_cat.border = ft.Border.all(
                1.5 if ativo else 1,
                paleta.roxo_neon if ativo else paleta.borda_sutil,
            )
            txt_cat.color = (
                paleta.texto_principal if ativo else paleta.texto_secundario
            )
            txt_cat.weight = (
                ft.FontWeight.BOLD if ativo else ft.FontWeight.W_500
            )

    def ao_selecionar_categoria(nova_cat: CategoriaItem) -> None:
        categoria_selecionada[0] = nova_cat
        categoria_alterada_manualmente[0] = True
        aplicar_estilo_pills_categoria()
        if _controle_montado(sheet):
            sheet.update()

    def selecionar_sugestao(sug: SugestaoProduto) -> None:
        sugestao_ativa[0] = sug
        campo_nome.value = sug.nome
        campo_nome.error = None
        painel_sugestoes.visible = False

        if not (campo_preco.value or "").strip():
            campo_preco.value = _formatar_centavos_para_input(
                sug.ultimo_preco_centavos
            )
            campo_preco.error = None

        if not categoria_alterada_manualmente[0]:
            categoria_selecionada[0] = sug.categoria
            aplicar_estilo_pills_categoria()

        atualizar_previa(atualizar_controles=False)
        atualizar_variacao_preco(atualizar_controles=False)
        if _controle_montado(sheet):
            sheet.update()

    def ao_alterar_nome(_evento: ft.ControlEvent) -> None:
        texto_atual = (campo_nome.value or "").strip()
        sug = sugestao_ativa[0]
        if sug is not None and texto_atual.lower() != sug.nome.lower():
            sugestao_ativa[0] = None

        if buscar_sugestoes is None or len(texto_atual) < 2:
            coluna_sugestoes.controls = []
            painel_sugestoes.visible = False
        else:
            resultados = buscar_sugestoes(texto_atual)[:4]
            if not resultados:
                coluna_sugestoes.controls = []
                painel_sugestoes.visible = False
            else:
                coluna_sugestoes.controls = [
                    ft.Container(
                        content=ft.Row(
                            controls=[
                                ft.Text(
                                    item_sug.nome,
                                    size=TAMANHO_CORPO - 1,
                                    weight=ft.FontWeight.W_600,
                                    color=paleta.texto_principal,
                                    max_lines=1,
                                    overflow=ft.TextOverflow.ELLIPSIS,
                                    expand=True,
                                ),
                                ft.Text(
                                    f"Último: {formatar_brl(item_sug.ultimo_preco_centavos)}",
                                    size=TAMANHO_LEGENDA,
                                    color=paleta.texto_secundario,
                                ),
                            ],
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            spacing=ESPACAMENTO_SM,
                        ),
                        data=f"sugestao:{item_sug.nome}",
                        bgcolor=paleta.superficie_elevada,
                        border_radius=ft.BorderRadius.all(10),
                        padding=ft.Padding.symmetric(horizontal=10, vertical=10),
                        on_click=lambda _e, s=item_sug: selecionar_sugestao(s),
                    )
                    for item_sug in resultados
                ]
                painel_sugestoes.visible = True

        atualizar_variacao_preco(atualizar_controles=False)
        if _controle_montado(sheet):
            sheet.update()

    def ao_alterar_campo(_evento: ft.ControlEvent) -> None:
        atualizar_previa(atualizar_controles=True)
        atualizar_variacao_preco(atualizar_controles=True)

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
                unidade=obter_unidade_selecionada(),
                peso_texto=campo_peso.value or "",
                peso_em_kg=peso_em_kg[0],
                categoria=categoria_selecionada[0],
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

    for tipo_op, texto_op, icone_op in opcoes_promocao:
        icone_ctrl = ft.Icon(icone_op, size=18, color=paleta.texto_secundario)
        texto_ctrl = ft.Text(
            texto_op,
            size=TAMANHO_CORPO - 1,
            color=paleta.texto_secundario,
            max_lines=1,
            overflow=ft.TextOverflow.ELLIPSIS,
            expand=True,
        )
        card_ctrl = ft.Container(
            content=ft.Row(
                controls=[icone_ctrl, texto_ctrl],
                spacing=8,
                alignment=ft.MainAxisAlignment.START,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            data=tipo_op.value,
            height=52,
            border_radius=ft.BorderRadius.all(14),
            padding=ft.Padding.symmetric(horizontal=12, vertical=8),
            animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT),
            expand=True,
            on_click=lambda _e, t=tipo_op: ao_trocar_promocao(t),
        )
        cards_promocao[tipo_op] = (card_ctrl, icone_ctrl, texto_ctrl)

    aplicar_estilo_cards_promocao()

    grade_promocao = ft.Column(
        controls=[
            ft.Text(
                "Promoção (opcional)",
                size=TAMANHO_LEGENDA,
                weight=ft.FontWeight.W_600,
                color=paleta.texto_secundario,
            ),
            ft.Row(
                controls=[
                    cards_promocao[TipoPromocao.NENHUMA][0],
                    cards_promocao[TipoPromocao.DESCONTO_PERCENTUAL][0],
                ],
                spacing=10,
            ),
            ft.Row(
                controls=[
                    cards_promocao[TipoPromocao.PRECO_PROMOCIONAL][0],
                    cards_promocao[TipoPromocao.LEVE_X_PAGUE_Y][0],
                ],
                spacing=10,
            ),
        ],
        spacing=8,
        tight=True,
    )

    campo_nome.on_change = ao_alterar_nome
    campo_preco.on_change = ao_alterar_campo
    campo_qtd.on_change = ao_alterar_campo
    campo_peso.on_change = ao_alterar_campo
    campo_percentual.on_change = ao_alterar_campo
    campo_preco_promo.on_change = ao_alterar_campo
    campo_leve_x.on_change = ao_alterar_campo
    campo_pague_y.on_change = ao_alterar_campo

    bloco_qtd_un = ft.Row(
        controls=[
            ft.IconButton(
                icon=ft.Icons.REMOVE,
                icon_color=paleta.texto_principal,
                width=ALTURA_ALVO_TOQUE_MINIMA,
                height=ALTURA_ALVO_TOQUE_MINIMA,
                on_click=lambda _e: ajustar_qtd(-1),
            ),
            campo_qtd,
            ft.IconButton(
                icon=ft.Icons.ADD,
                icon_color=paleta.roxo_neon,
                width=ALTURA_ALVO_TOQUE_MINIMA,
                height=ALTURA_ALVO_TOQUE_MINIMA,
                on_click=lambda _e: ajustar_qtd(1),
            ),
        ],
        spacing=2,
        tight=True,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        visible=unidade_inicial == TipoUnidadeItem.UNIDADE,
    )

    def aplicar_estilo_escala_peso() -> None:
        for chave_kg, (pill, txt) in pills_escala_peso.items():
            ativo = peso_em_kg[0] == chave_kg
            pill.bgcolor = paleta.roxo_suave_fundo if ativo else paleta.superficie_card
            pill.border = ft.Border.all(
                1.5 if ativo else 1,
                paleta.roxo_neon if ativo else paleta.borda_sutil,
            )
            txt.color = paleta.texto_principal if ativo else paleta.texto_secundario
            txt.weight = ft.FontWeight.BOLD if ativo else ft.FontWeight.W_500

    def alternar_escala_peso(usar_kg: bool) -> None:
        peso_em_kg[0] = usar_kg
        campo_peso.hint_text = "Ex.: 0,650" if usar_kg else "Ex.: 650"
        campo_peso.error = None
        aplicar_estilo_escala_peso()
        atualizar_previa(atualizar_controles=False)
        if _controle_montado(sheet):
            sheet.update()

    controles_toggle_peso: list[ft.Control] = []
    for usar_kg, rotulo_escala, tag_data in (
        (True, "kg", "toggle_peso:KG"),
        (False, "g", "toggle_peso:G"),
    ):
        txt_escala = ft.Text(
            rotulo_escala,
            size=TAMANHO_LEGENDA,
            text_align=ft.TextAlign.CENTER,
        )
        pill_escala = ft.Container(
            content=txt_escala,
            data=tag_data,
            width=44,
            height=44,
            border_radius=ft.BorderRadius.all(10),
            alignment=ft.Alignment.CENTER,
            animate=ft.Animation(160, ft.AnimationCurve.EASE_OUT),
            on_click=lambda _e, k=usar_kg: alternar_escala_peso(k),
        )
        pills_escala_peso[usar_kg] = (pill_escala, txt_escala)
        controles_toggle_peso.append(pill_escala)

    aplicar_estilo_escala_peso()

    bloco_peso_kg = ft.Row(
        controls=[campo_peso, *controles_toggle_peso],
        spacing=6,
        tight=True,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        visible=unidade_inicial == TipoUnidadeItem.QUILOGRAMA,
    )

    def aplicar_estilo_modo_unidade() -> None:
        un_atual = obter_unidade_selecionada()
        for modo_un, (pill, txt) in pills_modo_unidade.items():
            ativo = modo_un == un_atual
            pill.bgcolor = paleta.roxo_suave_fundo if ativo else paleta.superficie_card
            pill.border = ft.Border.all(
                1.5 if ativo else 1,
                paleta.roxo_neon if ativo else paleta.borda_sutil,
            )
            pill.shadow = sombra_card_ativo if ativo else None
            txt.color = paleta.texto_principal if ativo else paleta.texto_secundario
            txt.weight = ft.FontWeight.BOLD if ativo else ft.FontWeight.W_500

    def ao_trocar_modo_unidade(nova_unidade: TipoUnidadeItem) -> None:
        limpar_erros()
        unidade_selecionada[0] = nova_unidade
        por_peso = nova_unidade == TipoUnidadeItem.QUILOGRAMA

        campo_preco.label = "Preço por kg (R$)" if por_peso else "Preço unitário"
        campo_preco_promo.label = (
            "Preço promocional por kg"
            if por_peso
            else "Preço promocional unitário"
        )
        bloco_qtd_un.visible = not por_peso
        bloco_peso_kg.visible = por_peso

        if por_peso and tipo_selecionado[0] == TipoPromocao.LEVE_X_PAGUE_Y:
            tipo_selecionado[0] = TipoPromocao.NENHUMA
            linha_leve_pague.visible = False

        aplicar_estilo_modo_unidade()
        aplicar_estilo_cards_promocao()
        atualizar_previa(atualizar_controles=False)
        if _controle_montado(sheet):
            sheet.update()

    controles_modo_unidade: list[ft.Control] = []
    for modo_un, rotulo_modo in (
        (TipoUnidadeItem.UNIDADE, "Unidade (un)"),
        (TipoUnidadeItem.QUILOGRAMA, "Por peso (kg / g)"),
    ):
        txt_modo = ft.Text(
            rotulo_modo,
            size=TAMANHO_CORPO - 1,
            text_align=ft.TextAlign.CENTER,
        )
        pill_modo = ft.Container(
            content=txt_modo,
            data=f"modo_unidade:{modo_un.value}",
            height=48,
            border_radius=ft.BorderRadius.all(12),
            alignment=ft.Alignment.CENTER,
            animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT),
            expand=True,
            on_click=lambda _e, u=modo_un: ao_trocar_modo_unidade(u),
        )
        pills_modo_unidade[modo_un] = (pill_modo, txt_modo)
        controles_modo_unidade.append(pill_modo)

    aplicar_estilo_modo_unidade()

    linha_modo_unidade = ft.Row(
        controls=controles_modo_unidade,
        spacing=10,
    )

    linha_preco_qtd = ft.Row(
        controls=[
            campo_preco,
            bloco_qtd_un,
            bloco_peso_kg,
        ],
        spacing=6,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )

    card_previa = ft.Container(
        content=ft.Row(
            controls=[
                ft.Column(
                    controls=[
                        ft.Text(
                            "Prévia do item",
                            size=TAMANHO_LEGENDA,
                            color=paleta.texto_secundario,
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
        bgcolor=paleta.superficie_elevada,
        border=ft.Border.all(1, paleta.borda_sutil),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.all(ESPACAMENTO_MD),
    )

    botao_salvar = ft.Container(
        content=ft.Row(
            controls=[
                ft.Text(
                    "Salvar alterações" if em_edicao else "Adicionar ao carrinho",
                    size=TAMANHO_CORPO + 1,
                    weight=ft.FontWeight.BOLD,
                    color=paleta.texto_sobre_primaria,
                )
            ],
            alignment=ft.MainAxisAlignment.CENTER,
        ),
        gradient=gradiente_primario(paleta),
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
            color=paleta.texto_secundario,
            side=ft.BorderSide(1, paleta.borda_sutil),
            shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
        ),
    )

    if (
        nome_pre_preenchido
        and buscar_sugestoes is not None
        and len(nome_pre_preenchido) >= 2
    ):
        correspondencia = next(
            (
                s
                for s in buscar_sugestoes(nome_pre_preenchido)
                if s.nome.lower() == nome_pre_preenchido.lower()
            ),
            None,
        )
        if correspondencia is not None:
            sugestao_ativa[0] = correspondencia
            if not (campo_preco.value or "").strip():
                campo_preco.value = _formatar_centavos_para_input(
                    correspondencia.ultimo_preco_centavos
                )
            if not categoria_alterada_manualmente[0]:
                categoria_selecionada[0] = correspondencia.categoria

    controles_pills_categoria: list[ft.Control] = []
    for cat_item in (
        CategoriaItem.MERCEARIA,
        CategoriaItem.ACOUGUE,
        CategoriaItem.HORTIFRUTI,
        CategoriaItem.LATICINIOS,
        CategoriaItem.PADARIA,
        CategoriaItem.BEBIDAS,
        CategoriaItem.LIMPEZA,
        CategoriaItem.HIGIENE,
        CategoriaItem.OUTROS,
    ):
        txt_cat = ft.Text(
            obter_rotulo_categoria(cat_item),
            size=TAMANHO_LEGENDA,
        )
        pill_cat = ft.Container(
            content=txt_cat,
            data=f"pill_categoria:{cat_item.value}",
            border_radius=ft.BorderRadius.all(RAIO_CHIP),
            padding=ft.Padding.symmetric(horizontal=10, vertical=7),
            on_click=lambda _e, c=cat_item: ao_selecionar_categoria(c),
        )
        pills_categoria[cat_item] = (pill_cat, txt_cat)
        controles_pills_categoria.append(pill_cat)

    aplicar_estilo_pills_categoria()

    bloco_categoria = ft.Column(
        controls=[
            ft.Text(
                "Categoria",
                size=TAMANHO_LEGENDA,
                weight=ft.FontWeight.W_600,
                color=paleta.texto_secundario,
            ),
            ft.Row(
                controls=controles_pills_categoria,
                wrap=True,
                spacing=6,
                run_spacing=6,
            ),
        ],
        spacing=6,
        tight=True,
    )

    atualizar_previa(atualizar_controles=False)
    atualizar_variacao_preco(atualizar_controles=False)

    conteudo_sheet = ft.Container(
        content=ft.Column(
            controls=[
                ft.Text(
                    "Editar item" if em_edicao else "Novo item",
                    size=TAMANHO_TITULO_SECAO,
                    weight=ft.FontWeight.BOLD,
                    color=paleta.texto_principal,
                ),
                linha_modo_unidade,
                campo_nome,
                painel_sugestoes,
                linha_preco_qtd,
                badge_variacao,
                bloco_categoria,
                grade_promocao,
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
    "ErroFormularioItem",
    "construir_item_do_formulario",
    "converter_preco_brl_ui",
    "converter_quantidade_ui",
    "criar_bottom_sheet_item",
    "montar_parametro_promocao_ui",
]
