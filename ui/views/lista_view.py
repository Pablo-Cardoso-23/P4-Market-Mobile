"""Tela da Lista de Compras Previa (Checklist) com envio direto ao Carrinho Ativo."""

from __future__ import annotations

from collections.abc import Callable

import flet as ft

from models.item import ItemCompra
from models.lista import (
    ErroValidacaoLista,
    ItemListaCompras,
    TAMANHO_MAXIMO_NOME_LISTA,
    TAMANHO_MAXIMO_OBSERVACAO_LISTA,
)
from repositories.compra_repository import CompraRepository
from repositories.lista_repository import ListaRepository
from ui.components.modal_item import criar_bottom_sheet_item
from ui.theme import (
    ALTURA_ALVO_TOQUE_MINIMA,
    ESPACAMENTO_LG,
    ESPACAMENTO_MD,
    ESPACAMENTO_SM,
    ESPACAMENTO_XS,
    RAIO_BOTAO,
    RAIO_CARD,
    RAIO_CHIP,
    TAMANHO_CORPO,
    TAMANHO_LEGENDA,
    TAMANHO_SUBTITULO,
    TAMANHO_TITULO_SECAO,
    TAMANHO_TITULO_TELA,
    gradiente_primario,
    obter_borda_campo_texto,
    obter_decoracao_card,
    obter_paleta_ativa,
)


class ListaView(ft.Column):
    """View de checklist previo offline-first integrada ao Carrinho Ativo."""

    def __init__(
        self,
        lista_repository: ListaRepository,
        compra_repository: CompraRepository,
        on_item_adicionado_ao_carrinho: Callable[[], None] | None = None,
    ) -> None:
        """Inicializa a Lista de Compras carregando os itens salvos no SQLite.

        Args:
            lista_repository: Repositorio da tabela itens_lista_compras.
            compra_repository: Repositorio de compras para enviar itens ao carrinho.
            on_item_adicionado_ao_carrinho: Callback opcional disparado apos
                converter um item da lista em ItemCompra na sessao ativa.
        """
        super().__init__(expand=True, spacing=0)
        self._lista_repository: ListaRepository = lista_repository
        self._compra_repository: CompraRepository = compra_repository
        self._on_item_adicionado: Callable[[], None] | None = (
            on_item_adicionado_ao_carrinho
        )
        self._itens: list[ItemListaCompras] = []

        paleta = obter_paleta_ativa()

        self._texto_progresso = ft.Text(
            "Anote os produtos antes de ir ao mercado",
            size=TAMANHO_LEGENDA,
            color=paleta.texto_secundario,
        )

        self._icone_limpar_comprados = ft.IconButton(
            icon=ft.Icons.DELETE_SWEEP_ROUNDED,
            icon_color=paleta.status_limite,
            tooltip="Limpar itens comprados",
            width=ALTURA_ALVO_TOQUE_MINIMA,
            height=ALTURA_ALVO_TOQUE_MINIMA,
            on_click=self._ao_limpar_comprados,
        )
        self._botao_limpar_comprados = ft.Container(
            content=self._icone_limpar_comprados,
            bgcolor=paleta.superficie_card,
            border=ft.Border.all(1, paleta.borda_sutil),
            border_radius=ft.BorderRadius.all(RAIO_CHIP),
            visible=False,
            data="botao_limpar_comprados",
        )

        self._campo_nome = ft.TextField(
            label="Adicionar item à lista",
            hint_text="Ex.: Leite integral, Café",
            max_length=TAMANHO_MAXIMO_NOME_LISTA,
            border=obter_borda_campo_texto(paleta=paleta),
            color=paleta.texto_principal,
            on_submit=self._ao_submeter_rapido,
            expand=True,
            data="campo_nome_lista",
        )

        self._campo_obs = ft.TextField(
            label="Obs. (opcional)",
            hint_text="Ex.: 2 caixas, sem lactose",
            max_length=TAMANHO_MAXIMO_OBSERVACAO_LISTA,
            border=obter_borda_campo_texto(paleta=paleta),
            color=paleta.texto_principal,
            on_submit=self._ao_submeter_rapido,
            expand=True,
            data="campo_obs_lista",
        )

        self._icone_incluir = ft.Icon(
            ft.Icons.ADD,
            color=paleta.texto_sobre_primaria,
            size=22,
        )
        self._botao_incluir = ft.Container(
            content=self._icone_incluir,
            gradient=gradiente_primario(paleta),
            border_radius=ft.BorderRadius.all(RAIO_BOTAO),
            width=ALTURA_ALVO_TOQUE_MINIMA,
            height=ALTURA_ALVO_TOQUE_MINIMA,
            alignment=ft.Alignment.CENTER,
            tooltip="Incluir na lista",
            on_click=self._ao_submeter_rapido,
            data="botao_adicionar_lista",
        )

        self._card_inclusao_rapida = ft.Container(
            content=ft.Column(
                controls=[
                    ft.Row(
                        controls=[self._campo_nome, self._botao_incluir],
                        spacing=ESPACAMENTO_SM,
                        vertical_alignment=ft.CrossAxisAlignment.START,
                    ),
                    self._campo_obs,
                ],
                spacing=ESPACAMENTO_SM,
                tight=True,
            ),
            **obter_decoracao_card(paleta=paleta),
        )

        self._titulo_tela = ft.Text(
            "Lista de Compras",
            size=TAMANHO_TITULO_TELA,
            weight=ft.FontWeight.BOLD,
            color=paleta.texto_principal,
        )

        self._cabecalho = ft.Container(
            content=ft.Column(
                controls=[
                    ft.Row(
                        controls=[
                            ft.Column(
                                controls=[
                                    self._titulo_tela,
                                    self._texto_progresso,
                                ],
                                spacing=2,
                                expand=True,
                            ),
                            self._botao_limpar_comprados,
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    self._card_inclusao_rapida,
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

        self._lista_cards = ft.ListView(
            expand=True,
            spacing=ESPACAMENTO_SM,
            padding=ft.Padding.only(
                left=ESPACAMENTO_MD,
                right=ESPACAMENTO_MD,
                top=ESPACAMENTO_XS,
                bottom=ESPACAMENTO_LG,
            ),
        )

        self.controls = [self._cabecalho, self._lista_cards]
        self.recarregar(atualizar_tela=False)

    @property
    def itens(self) -> list[ItemListaCompras]:
        """Retorna copia dos itens atualmente carregados na lista."""
        return list(self._itens)

    def _obter_pagina(self) -> ft.Page | None:
        """Retorna a pagina anexada ou None se o controle ainda estiver desanexado."""
        try:
            return self.page
        except RuntimeError:
            return None

    def recarregar(self, atualizar_tela: bool = True) -> None:
        """Recarrega itens do SQLite, atualiza contadores e renderiza a lista."""
        paleta = obter_paleta_ativa()
        self._cabecalho.bgcolor = paleta.bg_principal
        self._titulo_tela.color = paleta.texto_principal
        self._texto_progresso.color = paleta.texto_secundario
        self._icone_limpar_comprados.icon_color = paleta.status_limite
        self._botao_limpar_comprados.bgcolor = paleta.superficie_card
        self._botao_limpar_comprados.border = ft.Border.all(1, paleta.borda_sutil)
        self._campo_nome.border = obter_borda_campo_texto(paleta=paleta)
        self._campo_nome.color = paleta.texto_principal
        self._campo_obs.border = obter_borda_campo_texto(paleta=paleta)
        self._campo_obs.color = paleta.texto_principal
        self._icone_incluir.color = paleta.texto_sobre_primaria
        self._botao_incluir.gradient = gradiente_primario(paleta)
        self._card_inclusao_rapida.bgcolor = paleta.superficie_card
        self._card_inclusao_rapida.border = ft.Border.all(1, paleta.borda_sutil)

        self._itens = self._lista_repository.listar_itens()
        total = len(self._itens)
        comprados = [i for i in self._itens if i.comprado]
        pendentes = [i for i in self._itens if not i.comprado]

        if total == 0:
            self._texto_progresso.value = (
                "Anote os produtos antes de ir ao mercado"
            )
        else:
            self._texto_progresso.value = (
                f"{len(comprados)} de {total} no carrinho"
            )

        self._botao_limpar_comprados.visible = len(comprados) > 0

        if not self._itens:
            self._lista_cards.controls = [self._criar_estado_vazio()]
        else:
            controles: list[ft.Control] = [
                self._criar_card_pendente(item) for item in pendentes
            ]
            if comprados:
                controles.append(
                    ft.Container(
                        content=ft.Text(
                            f"Já no carrinho ({len(comprados)})",
                            size=TAMANHO_LEGENDA,
                            weight=ft.FontWeight.BOLD,
                            color=paleta.texto_secundario,
                        ),
                        padding=ft.Padding.only(top=ESPACAMENTO_SM),
                    )
                )
                controles.extend(
                    self._criar_card_comprado(item) for item in comprados
                )
            self._lista_cards.controls = controles

        if atualizar_tela and self._obter_pagina() is not None:
            self.update()

    def adicionar_rapido(
        self,
        nome: str,
        observacao: str | None = None,
        atualizar_tela: bool = True,
    ) -> ItemListaCompras | None:
        """Valida e adiciona um novo item pendente limpando os campos do formulario."""
        self._campo_nome.error = None
        self._campo_obs.error = None
        try:
            novo = self._lista_repository.adicionar_item(
                nome=nome,
                observacao=observacao,
            )
        except ErroValidacaoLista as erro:
            msg = str(erro)
            if "observacao" in msg.lower():
                self._campo_obs.error = msg
            else:
                self._campo_nome.error = msg
            if atualizar_tela and self._obter_pagina() is not None:
                self.update()
            return None

        self._campo_nome.value = ""
        self._campo_obs.value = ""
        self.recarregar(atualizar_tela=atualizar_tela)
        return novo

    def converter_item_para_carrinho(
        self,
        item_lista: ItemListaCompras,
        item_compra: ItemCompra,
        atualizar_tela: bool = True,
    ) -> int:
        """Persiste o ItemCompra na sessao ativa e marca o item da lista como comprado.

        Args:
            item_lista: Item de origem na lista de compras previa.
            item_compra: ItemCompra preenchido com preco/quantidade/promocao.
            atualizar_tela: Se True, atualiza a interface caso montada.

        Returns:
            Identificador inteiro do item inserido em itens_compra.
        """
        sessao = self._compra_repository.obter_ou_criar_sessao_ativa()
        if sessao.id is None:
            raise RuntimeError("Sessao ativa sem identificador valido.")

        id_inserido = self._compra_repository.adicionar_item(
            sessao.id, item_compra
        )
        if item_lista.id is not None:
            self._lista_repository.alternar_comprado(item_lista.id, True)

        self.recarregar(atualizar_tela=atualizar_tela)
        if self._on_item_adicionado is not None:
            self._on_item_adicionado()
        return id_inserido

    def _ao_submeter_rapido(self, _evento: ft.ControlEvent) -> None:
        """Handler para botao '+' ou tecla Enter nos campos de inclusao rapida."""
        self.adicionar_rapido(
            nome=self._campo_nome.value or "",
            observacao=self._campo_obs.value or None,
        )

    def _ao_alternar_status(
        self,
        item: ItemListaCompras,
        novo_status: bool,
    ) -> None:
        """Marca ou desmarca manualmente um item da lista."""
        if item.id is None:
            return
        self._lista_repository.alternar_comprado(item.id, novo_status)
        self.recarregar()

    def _ao_excluir_item(self, item: ItemListaCompras) -> None:
        """Exclui um item individual da lista."""
        if item.id is None:
            return
        self._lista_repository.remover_item(item.id)
        self.recarregar()

    def _ao_limpar_comprados(self, _evento: ft.ControlEvent) -> None:
        """Remove todos os itens ja comprados da lista."""
        self._lista_repository.limpar_comprados()
        self.recarregar()

    def _abrir_modal_enviar_para_carrinho(
        self,
        item_lista: ItemListaCompras,
    ) -> None:
        """Abre modal_item pre-preenchido com o nome do item para registrar preco."""
        pagina = self._obter_pagina()
        if pagina is None:
            return

        sessao = self._compra_repository.obter_ou_criar_sessao_ativa()

        def confirmar_envio(item_validado: ItemCompra) -> None:
            pagina.pop_dialog()
            self.converter_item_para_carrinho(item_lista, item_validado)

        sheet = criar_bottom_sheet_item(
            on_salvar=confirmar_envio,
            on_cancelar=lambda: pagina.pop_dialog(),
            item_existente=None,
            sessao_id=sessao.id,
            buscar_sugestoes=self._compra_repository.buscar_sugestoes_produtos,
            nome_inicial=item_lista.nome,
        )
        pagina.show_dialog(sheet)

    def _criar_card_pendente(self, item: ItemListaCompras) -> ft.Container:
        """Constroi card ergonomico para um item pendente da lista."""
        paleta = obter_paleta_ativa()
        bloco_textos: list[ft.Control] = [
            ft.Text(
                item.nome,
                size=TAMANHO_SUBTITULO,
                weight=ft.FontWeight.W_600,
                color=paleta.texto_principal,
                max_lines=2,
                overflow=ft.TextOverflow.ELLIPSIS,
            )
        ]
        if item.observacao:
            bloco_textos.append(
                ft.Text(
                    item.observacao,
                    size=TAMANHO_LEGENDA,
                    color=paleta.texto_secundario,
                    max_lines=1,
                    overflow=ft.TextOverflow.ELLIPSIS,
                )
            )

        botao_enviar_carrinho = ft.Container(
            content=ft.Row(
                controls=[
                    ft.Icon(
                        ft.Icons.ADD_SHOPPING_CART_ROUNDED,
                        size=18,
                        color=paleta.roxo_neon,
                    ),
                    ft.Text(
                        "No carrinho",
                        size=TAMANHO_LEGENDA,
                        weight=ft.FontWeight.BOLD,
                        color=paleta.texto_principal,
                    ),
                ],
                spacing=5,
                tight=True,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            data=f"enviar_carrinho:{item.id}",
            height=ALTURA_ALVO_TOQUE_MINIMA,
            bgcolor=paleta.superficie_elevada,
            border=ft.Border.all(1, paleta.roxo_neon),
            border_radius=ft.BorderRadius.all(RAIO_CHIP),
            padding=ft.Padding.symmetric(horizontal=10),
            alignment=ft.Alignment.CENTER,
            tooltip="Registrar preço e enviar ao carrinho",
            on_click=lambda _e, i=item: self._abrir_modal_enviar_para_carrinho(i),
        )

        return ft.Container(
            content=ft.Row(
                controls=[
                    ft.IconButton(
                        icon=ft.Icons.RADIO_BUTTON_UNCHECKED_ROUNDED,
                        icon_color=paleta.roxo_neon,
                        tooltip="Marcar como comprado",
                        width=ALTURA_ALVO_TOQUE_MINIMA,
                        height=ALTURA_ALVO_TOQUE_MINIMA,
                        on_click=lambda _e, i=item: self._ao_alternar_status(
                            i, True
                        ),
                    ),
                    ft.Column(
                        controls=bloco_textos,
                        spacing=2,
                        expand=True,
                    ),
                    botao_enviar_carrinho,
                    ft.IconButton(
                        icon=ft.Icons.DELETE_OUTLINE,
                        icon_color=paleta.status_limite,
                        tooltip="Remover da lista",
                        width=ALTURA_ALVO_TOQUE_MINIMA,
                        height=ALTURA_ALVO_TOQUE_MINIMA,
                        on_click=lambda _e, i=item: self._ao_excluir_item(i),
                    ),
                ],
                spacing=ESPACAMENTO_XS,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            **obter_decoracao_card(paleta=paleta),
        )

    def _criar_card_comprado(self, item: ItemListaCompras) -> ft.Container:
        """Constroi card discreto (riscado e esmaecido) para item ja comprado."""
        paleta = obter_paleta_ativa()
        bloco_textos: list[ft.Control] = [
            ft.Text(
                item.nome,
                size=TAMANHO_CORPO,
                color=paleta.texto_secundario,
                style=ft.TextStyle(
                    decoration=ft.TextDecoration.LINE_THROUGH,
                ),
                max_lines=1,
                overflow=ft.TextOverflow.ELLIPSIS,
            )
        ]
        if item.observacao:
            bloco_textos.append(
                ft.Text(
                    item.observacao,
                    size=TAMANHO_LEGENDA - 1,
                    color=paleta.texto_secundario,
                    max_lines=1,
                    overflow=ft.TextOverflow.ELLIPSIS,
                )
            )

        return ft.Container(
            content=ft.Row(
                controls=[
                    ft.IconButton(
                        icon=ft.Icons.CHECK_CIRCLE_ROUNDED,
                        icon_color=paleta.status_economia,
                        tooltip="Desmarcar item",
                        width=ALTURA_ALVO_TOQUE_MINIMA,
                        height=ALTURA_ALVO_TOQUE_MINIMA,
                        on_click=lambda _e, i=item: self._ao_alternar_status(
                            i, False
                        ),
                    ),
                    ft.Column(
                        controls=bloco_textos,
                        spacing=2,
                        expand=True,
                    ),
                    ft.IconButton(
                        icon=ft.Icons.DELETE_OUTLINE,
                        icon_color=paleta.texto_secundario,
                        tooltip="Remover da lista",
                        width=ALTURA_ALVO_TOQUE_MINIMA,
                        height=ALTURA_ALVO_TOQUE_MINIMA,
                        on_click=lambda _e, i=item: self._ao_excluir_item(i),
                    ),
                ],
                spacing=ESPACAMENTO_XS,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            opacity=0.68,
            **obter_decoracao_card(paleta=paleta),
        )

    def _criar_estado_vazio(self) -> ft.Container:
        """Constroi o card exibido quando a lista de compras previa esta vazia."""
        paleta = obter_paleta_ativa()
        return ft.Container(
            content=ft.Column(
                controls=[
                    ft.Container(
                        content=ft.Icon(
                            ft.Icons.CHECKLIST_ROUNDED,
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
                        "Sua lista está vazia",
                        size=TAMANHO_TITULO_SECAO,
                        weight=ft.FontWeight.BOLD,
                        color=paleta.texto_principal,
                        text_align=ft.TextAlign.CENTER,
                    ),
                    ft.Text(
                        "Planeje sua compra em casa adicionando os itens acima. "
                        "No mercado, toque em No carrinho para registrar o preço.",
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
            margin=ft.Margin.only(top=ESPACAMENTO_MD),
            alignment=ft.Alignment.CENTER,
        )


__all__ = ["ListaView"]
