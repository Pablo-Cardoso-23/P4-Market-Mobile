"""Tela principal do Carrinho Ativo com auto-save offline em SQLite."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
import unicodedata

import flet as ft

from core.config import LIMIAR_ALERTA_ORCAMENTO

from models.item import ItemCompra
from models.sessao import SessaoCompra
from repositories.compra_repository import CompraRepository
from services.calculadora import formatar_brl
from services.gamificacao import (
    StatusOrcamento,
    avaliar_orcamento_atual,
    calcular_metricas_dashboard,
    gerar_feedback_compra,
)
from ui.components.barra_orcamento import BarraOrcamento
from ui.components.card_item import CardItemCarrinho
from ui.components.modal_comparador import criar_bottom_sheet_comparador
from ui.components.modal_fechamento import (
    criar_dialogo_fechamento,
    criar_dialogo_feedback_gamificacao,
)
from ui.components.modal_item import criar_bottom_sheet_item
from ui.theme import (
    ALTURA_ALVO_TOQUE_MINIMA,
    ALTURA_BOTAO_PRIMARIO,
    ESPACAMENTO_LG,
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
    TAMANHO_TITULO_TELA,
    TAMANHO_VALOR_DESTAQUE,
    definir_paleta_ativa,
    gradiente_primario,
    obter_borda_campo_texto,
    obter_paleta_ativa,
)


def _normalizar_texto_busca(texto: str) -> str:
    """Remove marcas diacriticas (NFKD) e converte para minusculas com casefold."""
    decomposicao = unicodedata.normalize("NFKD", texto)
    sem_acentos = "".join(
        ch for ch in decomposicao if not unicodedata.combining(ch)
    )
    return sem_acentos.casefold()


def filtrar_itens_carrinho(
    itens: list[ItemCompra],
    termo: str,
) -> list[ItemCompra]:
    """Filtra itens em memoria ignorando maiusculas/minusculas e acentuacao.

    Args:
        itens: Lista completa de ItemCompra carregada na sessao ativa.
        termo: Termo digitado pelo usuario na barra de busca.

    Returns:
        Lista filtrada preservando a ordem original dos itens.
    """
    termo_limpo = termo.strip()
    if not termo_limpo:
        return list(itens)
    termo_normalizado = _normalizar_texto_busca(termo_limpo)
    return [
        item
        for item in itens
        if termo_normalizado in _normalizar_texto_busca(item.nome)
    ]


class CarrinhoView(ft.Column):
    """View completa de gerenciamento do carrinho ativo e fechamento de compras."""

    def __init__(
        self,
        repository: CompraRepository,
        on_compra_salva: Callable[[], None] | None = None,
        obter_limiar_alerta: Callable[[], Decimal] | None = None,
        on_abrir_configuracoes: Callable[[], None] | None = None,
    ) -> None:
        """Inicializa a tela do carrinho carregando automaticamente a sessao ativa.

        Args:
            repository: Instancia de CompraRepository para persistencia SQLite.
            on_compra_salva: Callback opcional disparado ao salvar uma compra no
                historico, permitindo sincronizacao futura com o Dashboard.
            obter_limiar_alerta: Callback opcional retornando o limiar Decimal
                de alerta configurado pelo usuario.
            on_abrir_configuracoes: Callback opcional acionado ao tocar no
                botao de configuracoes no cabecalho.
        """
        super().__init__(expand=True, spacing=0)
        self._repository: CompraRepository = repository
        self._on_compra_salva: Callable[[], None] | None = on_compra_salva
        self._obter_limiar_alerta: Callable[[], Decimal] | None = (
            obter_limiar_alerta
        )
        self._on_abrir_configuracoes: Callable[[], None] | None = (
            on_abrir_configuracoes
        )

        paleta = obter_paleta_ativa()

        self._sessao: SessaoCompra = self._repository.obter_ou_criar_sessao_ativa()
        assert self._sessao.id is not None
        self._itens: list[ItemCompra] = self._repository.listar_itens_sessao(
            self._sessao.id
        )
        self._status_orcamento: StatusOrcamento = avaliar_orcamento_atual(
            total_gasto_centavos=self._sessao.total_gasto_centavos,
            limite_centavos=self._sessao.limite_centavos,
            limiar_alerta=self._limiar_alerta_atual(),
        )

        self._barra_orcamento = BarraOrcamento(
            total_gasto_centavos=self._sessao.total_gasto_centavos,
            limite_centavos=self._sessao.limite_centavos,
            status=self._status_orcamento,
            on_alterar_limite=self._alterar_limite,
        )

        self._termo_busca: str = ""
        self._botao_limpar_busca = ft.IconButton(
            icon=ft.Icons.CLOSE_ROUNDED,
            icon_color=paleta.texto_secundario,
            tooltip="Limpar busca",
            visible=False,
            on_click=self._ao_limpar_busca,
            data="botao_limpar_busca",
        )
        self._campo_busca = ft.TextField(
            hint_text="Buscar item no carrinho...",
            prefix_icon=ft.Icons.SEARCH_ROUNDED,
            suffix=self._botao_limpar_busca,
            dense=True,
            content_padding=ft.Padding.symmetric(horizontal=12, vertical=10),
            border=obter_borda_campo_texto(paleta=paleta),
            color=paleta.texto_principal,
            bgcolor=paleta.superficie_card,
            on_change=self._ao_alterar_busca,
            data="campo_busca_carrinho",
        )
        self._texto_contador_busca = ft.Text(
            "",
            size=TAMANHO_LEGENDA,
            color=paleta.texto_secundario,
            visible=False,
            data="contador_busca_carrinho",
        )
        self._barra_busca = ft.Column(
            controls=[self._campo_busca, self._texto_contador_busca],
            spacing=4,
            tight=True,
            visible=False,
            data="barra_busca_carrinho",
        )

        self._lista_itens = ft.ListView(
            expand=True,
            spacing=ESPACAMENTO_SM,
            padding=ft.Padding.symmetric(
                horizontal=ESPACAMENTO_MD,
                vertical=ESPACAMENTO_SM,
            ),
        )

        self._texto_total_rodape = ft.Text(
            formatar_brl(self._sessao.total_gasto_centavos),
            size=TAMANHO_VALOR_DESTAQUE - 4,
            weight=ft.FontWeight.BOLD,
            color=paleta.texto_principal,
        )
        self._texto_economia_rodape = ft.Text(
            formatar_brl(self._sessao.total_economizado_centavos),
            size=TAMANHO_SUBTITULO,
            weight=ft.FontWeight.BOLD,
            color=paleta.status_economia,
        )

        self._botao_finalizar = ft.OutlinedButton(
            content=ft.Text(
                "Finalizar",
                weight=ft.FontWeight.BOLD,
                size=TAMANHO_CORPO,
            ),
            height=ALTURA_BOTAO_PRIMARIO,
            on_click=self._abrir_modal_fechamento,
            style=ft.ButtonStyle(
                color=paleta.texto_principal,
                side=ft.BorderSide(1, paleta.roxo_neon),
                shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
            ),
        )

        self._icone_adicionar = ft.Icon(
            ft.Icons.ADD,
            color=paleta.texto_sobre_primaria,
            size=20,
        )
        self._texto_adicionar = ft.Text(
            "Adicionar Item",
            size=TAMANHO_CORPO + 1,
            weight=ft.FontWeight.BOLD,
            color=paleta.texto_sobre_primaria,
        )
        self._botao_adicionar = ft.Container(
            content=ft.Row(
                controls=[self._icone_adicionar, self._texto_adicionar],
                alignment=ft.MainAxisAlignment.CENTER,
                spacing=6,
            ),
            gradient=gradiente_primario(paleta),
            border_radius=ft.BorderRadius.all(RAIO_BOTAO),
            height=ALTURA_BOTAO_PRIMARIO,
            alignment=ft.Alignment.CENTER,
            on_click=self._abrir_modal_novo_item,
            expand=True,
        )

        self._icone_comparador = ft.IconButton(
            icon=ft.Icons.BALANCE_ROUNDED,
            icon_color=paleta.roxo_neon,
            tooltip="Comparar preços",
            width=ALTURA_ALVO_TOQUE_MINIMA,
            height=ALTURA_ALVO_TOQUE_MINIMA,
            on_click=self._abrir_modal_comparador,
        )
        self._botao_comparador = ft.Container(
            content=self._icone_comparador,
            bgcolor=paleta.superficie_card,
            border=ft.Border.all(1, paleta.borda_sutil),
            border_radius=ft.BorderRadius.all(RAIO_CHIP),
            data="botao_comparador",
        )

        self._icone_configuracoes = ft.IconButton(
            icon=ft.Icons.SETTINGS_ROUNDED,
            icon_color=paleta.texto_secundario,
            tooltip="Configurações",
            width=ALTURA_ALVO_TOQUE_MINIMA,
            height=ALTURA_ALVO_TOQUE_MINIMA,
            on_click=self._ao_clicar_configuracoes,
        )
        self._botao_configuracoes = ft.Container(
            content=self._icone_configuracoes,
            bgcolor=paleta.superficie_card,
            border=ft.Border.all(1, paleta.borda_sutil),
            border_radius=ft.BorderRadius.all(RAIO_CHIP),
            data="botao_configuracoes",
        )

        self._titulo_tela = ft.Text(
            "Carrinho Ativo",
            size=TAMANHO_TITULO_TELA,
            weight=ft.FontWeight.BOLD,
            color=paleta.texto_principal,
        )

        cabecalho_superior = ft.Row(
            controls=[
                self._titulo_tela,
                ft.Row(
                    controls=[self._botao_comparador, self._botao_configuracoes],
                    spacing=ESPACAMENTO_SM,
                    tight=True,
                ),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

        self._topo = ft.Container(
            content=ft.Column(
                controls=[
                    cabecalho_superior,
                    self._barra_orcamento,
                    self._barra_busca,
                ],
                spacing=ESPACAMENTO_SM,
                tight=True,
            ),
            padding=ft.Padding.only(
                left=ESPACAMENTO_MD,
                right=ESPACAMENTO_MD,
                top=ESPACAMENTO_MD,
                bottom=ESPACAMENTO_SM,
            ),
            bgcolor=paleta.bg_principal,
        )

        self._label_total_rodape = ft.Text(
            "Total da compra",
            size=TAMANHO_LEGENDA,
            color=paleta.texto_secundario,
        )
        self._label_economia_rodape = ft.Text(
            "Economia",
            size=TAMANHO_LEGENDA,
            color=paleta.texto_secundario,
        )

        self._rodape = ft.Container(
            content=ft.Column(
                controls=[
                    ft.Row(
                        controls=[
                            ft.Column(
                                controls=[
                                    self._label_total_rodape,
                                    self._texto_total_rodape,
                                ],
                                spacing=2,
                            ),
                            ft.Column(
                                controls=[
                                    self._label_economia_rodape,
                                    self._texto_economia_rodape,
                                ],
                                horizontal_alignment=ft.CrossAxisAlignment.END,
                                spacing=2,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.Row(
                        controls=[
                            self._botao_finalizar,
                            self._botao_adicionar,
                        ],
                        spacing=ESPACAMENTO_SM,
                    ),
                ],
                spacing=ESPACAMENTO_SM,
                tight=True,
            ),
            bgcolor=paleta.superficie_card,
            border=ft.Border.only(top=ft.BorderSide(1, paleta.borda_sutil)),
            padding=ft.Padding.symmetric(
                horizontal=ESPACAMENTO_MD,
                vertical=ESPACAMENTO_MD,
            ),
        )

        self.controls = [self._topo, self._lista_itens, self._rodape]
        self._renderizar_lista_e_rodape(atualizar_tela=False)

    def _limiar_alerta_atual(self) -> Decimal:
        """Retorna o limiar de alerta configurado ou o padrao de 80%."""
        if self._obter_limiar_alerta is not None:
            return self._obter_limiar_alerta()
        return LIMIAR_ALERTA_ORCAMENTO

    def _ao_clicar_configuracoes(self, _evento: ft.ControlEvent) -> None:
        """Aciona callback externo para abrir o modal de configuracoes."""
        if self._on_abrir_configuracoes is not None:
            self._on_abrir_configuracoes()

    @property
    def sessao_ativa(self) -> SessaoCompra:
        """Retorna a sessao de compras atualmente carregada na tela."""
        return self._sessao

    @property
    def itens_ativos(self) -> list[ItemCompra]:
        """Retorna copia da lista de itens da sessao ativa."""
        return list(self._itens)

    def _obter_pagina(self) -> ft.Page | None:
        """Retorna a pagina anexada ou None se a view ainda nao foi montada."""
        try:
            return self.page
        except RuntimeError:
            return None

    def recarregar_estado(self, atualizar_tela: bool = True) -> None:
        """Recarrega sessao ativa, itens e avaliacao de orcamento direto do SQLite."""
        self._sessao = self._repository.obter_ou_criar_sessao_ativa()
        if self._sessao.id is None:
            return

        self._itens = self._repository.listar_itens_sessao(self._sessao.id)
        self._status_orcamento = avaliar_orcamento_atual(
            total_gasto_centavos=self._sessao.total_gasto_centavos,
            limite_centavos=self._sessao.limite_centavos,
            limiar_alerta=self._limiar_alerta_atual(),
        )

        self._barra_orcamento.atualizar(
            total_gasto_centavos=self._sessao.total_gasto_centavos,
            limite_centavos=self._sessao.limite_centavos,
            status=self._status_orcamento,
            atualizar_tela=False,
        )
        self._renderizar_lista_e_rodape(atualizar_tela=atualizar_tela)

    def aplicar_tema(
        self,
        paleta: PaletaTema | None = None,
        atualizar_tela: bool = True,
    ) -> None:
        """Atualiza todas as cores da CarrinhoView conforme a paleta informada."""
        if paleta is not None:
            definir_paleta_ativa(paleta)
        self._barra_orcamento.atualizar(
            total_gasto_centavos=self._sessao.total_gasto_centavos,
            limite_centavos=self._sessao.limite_centavos,
            status=self._status_orcamento,
            atualizar_tela=False,
        )
        self._renderizar_lista_e_rodape(atualizar_tela=atualizar_tela)

    def _limpar_busca_interna(self, atualizar_tela: bool = True) -> None:
        """Zera o termo de busca em memoria e no campo de entrada."""
        self._termo_busca = ""
        self._campo_busca.value = ""
        self._renderizar_lista_e_rodape(atualizar_tela=atualizar_tela)

    def _ao_alterar_busca(self, evento: ft.ControlEvent) -> None:
        """Atualiza o filtro em tempo real conforme o usuario digita."""
        valor = getattr(evento.control, "value", None)
        self._termo_busca = valor if isinstance(valor, str) else ""
        self._renderizar_lista_e_rodape(atualizar_tela=True)

    def _ao_limpar_busca(self, _evento: ft.ControlEvent) -> None:
        """Limpa rapidamente o filtro de busca com 1 toque."""
        self._limpar_busca_interna(atualizar_tela=True)

    def _criar_estado_vazio_busca(self, termo: str) -> ft.Container:
        """Constroi card especifico quando a busca nao encontra correspondencias."""
        paleta = obter_paleta_ativa()
        return ft.Container(
            content=ft.Column(
                controls=[
                    ft.Icon(
                        ft.Icons.SEARCH_OFF_ROUNDED,
                        size=38,
                        color=paleta.roxo_neon,
                    ),
                    ft.Text(
                        f"Nenhum item encontrado para '{termo}'",
                        size=TAMANHO_SUBTITULO + 1,
                        weight=ft.FontWeight.BOLD,
                        color=paleta.texto_principal,
                        text_align=ft.TextAlign.CENTER,
                    ),
                    ft.OutlinedButton(
                        content="Limpar busca",
                        height=ALTURA_ALVO_TOQUE_MINIMA,
                        on_click=self._ao_limpar_busca,
                        style=ft.ButtonStyle(
                            color=paleta.roxo_neon,
                            side=ft.BorderSide(1, paleta.roxo_neon),
                            shape=ft.RoundedRectangleBorder(radius=RAIO_CHIP),
                        ),
                    ),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=ESPACAMENTO_SM,
            ),
            data="estado_vazio_busca",
            bgcolor=paleta.superficie_card,
            border=ft.Border.all(1, paleta.borda_sutil),
            border_radius=ft.BorderRadius.all(RAIO_CARD),
            padding=ft.Padding.all(ESPACAMENTO_LG),
            margin=ft.Margin.only(top=ESPACAMENTO_MD),
            alignment=ft.Alignment.CENTER,
        )

    def _criar_estado_vazio(self) -> ft.Container:
        """Constroi o card elegante exibido quando o carrinho nao possui itens."""
        paleta = obter_paleta_ativa()
        return ft.Container(
            content=ft.Column(
                controls=[
                    ft.Container(
                        content=ft.Icon(
                            ft.Icons.SHOPPING_CART_OUTLINED,
                            size=42,
                            color=paleta.roxo_neon,
                        ),
                        width=76,
                        height=76,
                        border_radius=ft.BorderRadius.all(38),
                        bgcolor=paleta.superficie_elevada,
                        border=ft.Border.all(1, paleta.borda_sutil),
                        alignment=ft.Alignment.CENTER,
                    ),
                    ft.Text(
                        "Seu carrinho está vazio",
                        size=TAMANHO_TITULO_SECAO,
                        weight=ft.FontWeight.BOLD,
                        color=paleta.texto_principal,
                        text_align=ft.TextAlign.CENTER,
                    ),
                    ft.Text(
                        "Toque em Adicionar Item para registrar produtos, "
                        "aplicar promoções e acompanhar seu orçamento offline.",
                        size=TAMANHO_CORPO,
                        color=paleta.texto_secundario,
                        text_align=ft.TextAlign.CENTER,
                    ),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=ESPACAMENTO_SM,
            ),
            bgcolor=paleta.superficie_card,
            border=ft.Border.all(1, paleta.borda_sutil),
            border_radius=ft.BorderRadius.all(RAIO_CARD),
            padding=ft.Padding.all(ESPACAMENTO_LG),
            margin=ft.Margin.only(top=ESPACAMENTO_LG),
            alignment=ft.Alignment.CENTER,
        )

    def _renderizar_lista_e_rodape(self, atualizar_tela: bool = True) -> None:
        """Atualiza os cards da lista, totais do rodape e estado do botao Finalizar."""
        paleta = obter_paleta_ativa()
        self._topo.bgcolor = paleta.bg_principal
        self._titulo_tela.color = paleta.texto_principal
        self._icone_comparador.icon_color = paleta.roxo_neon
        self._botao_comparador.bgcolor = paleta.superficie_card
        self._botao_comparador.border = ft.Border.all(1, paleta.borda_sutil)
        self._icone_configuracoes.icon_color = paleta.texto_secundario
        self._botao_configuracoes.bgcolor = paleta.superficie_card
        self._botao_configuracoes.border = ft.Border.all(1, paleta.borda_sutil)
        self._rodape.bgcolor = paleta.superficie_card
        self._rodape.border = ft.Border.only(
            top=ft.BorderSide(1, paleta.borda_sutil)
        )
        self._label_total_rodape.color = paleta.texto_secundario
        self._label_economia_rodape.color = paleta.texto_secundario
        self._texto_total_rodape.color = paleta.texto_principal
        self._icone_adicionar.color = paleta.texto_sobre_primaria
        self._texto_adicionar.color = paleta.texto_sobre_primaria
        self._botao_adicionar.gradient = gradiente_primario(paleta)

        self._barra_busca.visible = len(self._itens) > 0
        self._campo_busca.border = obter_borda_campo_texto(paleta=paleta)
        self._campo_busca.color = paleta.texto_principal
        self._campo_busca.bgcolor = paleta.superficie_card
        self._botao_limpar_busca.icon_color = paleta.texto_secundario
        self._texto_contador_busca.color = paleta.texto_secundario

        termo_limpo = self._termo_busca.strip()
        self._botao_limpar_busca.visible = bool(termo_limpo)

        if not self._itens:
            self._texto_contador_busca.visible = False
            self._lista_itens.controls = [self._criar_estado_vazio()]
        else:
            itens_exibidos = filtrar_itens_carrinho(self._itens, termo_limpo)
            if termo_limpo:
                rotulo_qtd = "item" if len(self._itens) == 1 else "itens"
                self._texto_contador_busca.value = (
                    f"Exibindo {len(itens_exibidos)} de "
                    f"{len(self._itens)} {rotulo_qtd}"
                )
                self._texto_contador_busca.visible = True
            else:
                self._texto_contador_busca.visible = False

            if not itens_exibidos:
                self._lista_itens.controls = [
                    self._criar_estado_vazio_busca(termo_limpo)
                ]
            else:
                self._lista_itens.controls = [
                    CardItemCarrinho(
                        item=item,
                        on_alterar_quantidade=self._alterar_quantidade_item,
                        on_editar=self._abrir_modal_editar_item,
                        on_excluir=self._excluir_item,
                    )
                    for item in itens_exibidos
                ]

        self._texto_total_rodape.value = formatar_brl(
            self._sessao.total_gasto_centavos
        )
        self._texto_economia_rodape.value = formatar_brl(
            self._sessao.total_economizado_centavos
        )
        self._texto_economia_rodape.color = (
            paleta.status_economia
            if self._sessao.total_economizado_centavos > 0
            else paleta.texto_secundario
        )

        carrinho_vazio = len(self._itens) == 0
        self._botao_finalizar.disabled = carrinho_vazio
        self._botao_finalizar.style = ft.ButtonStyle(
            color=(
                paleta.texto_secundario
                if carrinho_vazio
                else paleta.texto_principal
            ),
            side=ft.BorderSide(
                1, paleta.borda_sutil if carrinho_vazio else paleta.roxo_neon
            ),
            shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
        )

        if atualizar_tela and self._obter_pagina() is not None:
            self.update()

    def _alterar_limite(self, novo_limite_centavos: int | None) -> None:
        """Persiste imediatamente alteracao ou remocao do limite da sessao."""
        if self._sessao.id is None:
            return
        self._repository.atualizar_limite_sessao(
            self._sessao.id, novo_limite_centavos
        )
        self.recarregar_estado()

    def _abrir_modal_comparador(self, _evento: ft.ControlEvent) -> None:
        """Abre o comparador rapido de embalagens ('Qual Compensa Mais?')."""
        pagina = self._obter_pagina()
        if pagina is None:
            return
        sheet = criar_bottom_sheet_comparador(
            on_fechar=lambda: pagina.pop_dialog(),
        )
        pagina.show_dialog(sheet)

    def _abrir_modal_novo_item(self, _evento: ft.ControlEvent) -> None:
        """Abre BottomSheet para adicionar um novo produto ao carrinho."""
        pagina = self._obter_pagina()
        if pagina is None or self._sessao.id is None:
            return
        sheet = criar_bottom_sheet_item(
            on_salvar=self._salvar_item_e_fechar_modal,
            on_cancelar=lambda: pagina.pop_dialog(),
            item_existente=None,
            sessao_id=self._sessao.id,
            buscar_sugestoes=self._repository.buscar_sugestoes_produtos,
        )
        pagina.show_dialog(sheet)

    def _abrir_modal_editar_item(self, item: ItemCompra) -> None:
        """Abre BottomSheet preenchido para editar um item existente."""
        pagina = self._obter_pagina()
        if pagina is None or self._sessao.id is None:
            return
        sheet = criar_bottom_sheet_item(
            on_salvar=self._salvar_item_e_fechar_modal,
            on_cancelar=lambda: pagina.pop_dialog(),
            item_existente=item,
            sessao_id=self._sessao.id,
            buscar_sugestoes=self._repository.buscar_sugestoes_produtos,
        )
        pagina.show_dialog(sheet)

    def _salvar_item_e_fechar_modal(self, item: ItemCompra) -> None:
        """Persiste inclusao ou edicao do item no SQLite e fecha o modal."""
        if self._sessao.id is None:
            return

        if item.id is None:
            self._repository.adicionar_item(self._sessao.id, item)
        else:
            self._repository.atualizar_item(item)

        pagina = self._obter_pagina()
        if pagina is not None:
            pagina.pop_dialog()
        self.recarregar_estado()

    def _alterar_quantidade_item(
        self,
        item: ItemCompra,
        nova_quantidade: int,
    ) -> None:
        """Ajusta quantidade diretamente no card com recalculo e auto-save imediato."""
        if item.id is None or nova_quantidade <= 0:
            return

        item_atualizado = ItemCompra(
            id=item.id,
            sessao_id=item.sessao_id,
            nome=item.nome,
            preco_unitario_centavos=item.preco_unitario_centavos,
            quantidade=nova_quantidade,
            tipo_promocao=item.tipo_promocao,
            parametro_promocao=item.parametro_promocao,
            categoria=item.categoria,
        )
        self._repository.atualizar_item(item_atualizado)
        self.recarregar_estado()

    def _excluir_item(self, item: ItemCompra) -> None:
        """Remove item da sessao ativa com atualizacao atomica dos totais."""
        if item.id is None or self._sessao.id is None:
            return
        self._repository.remover_item(item.id, self._sessao.id)
        self.recarregar_estado()

    def _abrir_modal_fechamento(self, _evento: ft.ControlEvent) -> None:
        """Abre modal de confirmacao para salvar ou descartar a compra atual."""
        pagina = self._obter_pagina()
        if pagina is None or not self._itens:
            return
        estabelecimentos_frequentes = (
            self._repository.listar_estabelecimentos_frequentes()
        )
        dialogo = criar_dialogo_fechamento(
            sessao=self._sessao,
            itens=self._itens,
            status_orcamento=self._status_orcamento,
            on_confirmar=self._processar_fechamento,
            on_cancelar=lambda: pagina.pop_dialog(),
            estabelecimentos_sugeridos=estabelecimentos_frequentes,
            limiar_alerta=self._limiar_alerta_atual(),
        )
        pagina.show_dialog(dialogo)

    def _processar_fechamento(
        self,
        salvar_no_historico: bool,
        estabelecimento: str | None = None,
        ajuste_caixa_centavos: int = 0,
    ) -> None:
        """Finaliza a sessao no SQLite e exibe feedback gamificado se salva."""
        if self._sessao.id is None:
            return

        pagina = self._obter_pagina()
        if pagina is not None:
            pagina.pop_dialog()

        if not salvar_no_historico:
            self._repository.finalizar_sessao(
                self._sessao.id, salvar_no_historico=False
            )
            self._termo_busca = ""
            self._campo_busca.value = ""
            self.recarregar_estado()
            return

        sessoes_anteriores = self._repository.listar_sessoes_salvas()
        media_anterior: int | None = None
        if sessoes_anteriores:
            metricas_previas = calcular_metricas_dashboard(sessoes_anteriores)
            media_anterior = metricas_previas.ticket_medio_centavos

        itens_salvos = list(self._itens)
        sessao_salva = self._repository.finalizar_sessao(
            self._sessao.id,
            salvar_no_historico=True,
            estabelecimento=estabelecimento,
            ajuste_caixa_centavos=ajuste_caixa_centavos,
        )
        self._termo_busca = ""
        self._campo_busca.value = ""
        feedback = gerar_feedback_compra(
            sessao=sessao_salva,
            media_gasto_anterior_centavos=media_anterior,
        )

        if self._on_compra_salva is not None:
            self._on_compra_salva()

        if pagina is None:
            self.recarregar_estado(atualizar_tela=False)
            return

        def concluir_e_iniciar_nova() -> None:
            pagina.pop_dialog()
            self.recarregar_estado()

        dialogo_feedback = criar_dialogo_feedback_gamificacao(
            feedback=feedback,
            on_concluir=concluir_e_iniciar_nova,
            sessao=sessao_salva,
            itens=itens_salvos,
        )
        pagina.show_dialog(dialogo_feedback)


__all__ = ["CarrinhoView", "filtrar_itens_carrinho"]
