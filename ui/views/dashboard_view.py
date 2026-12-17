"""Tela do Dashboard Analitico com KPIs, gamificacao, grafico e historico."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

import flet as ft

from models.item import ItemCompra
from models.sessao import SessaoCompra
from repositories.compra_repository import CompraRepository
from services.calculadora import formatar_brl
from services.categorias import ItemRaioXCategoria, calcular_raiox_categorias
from services.exportacao import ErroExportacao, salvar_backup_csv
from services.gamificacao import (
    NivelAlertaOrcamento,
    avaliar_orcamento_atual,
    calcular_metricas_dashboard,
    formatar_percentual_pt_br,
    gerar_feedback_compra,
)
from ui.components.grafico_categorias import GraficoCategorias
from ui.components.grafico_orcamento import GraficoOrcamento
from ui.components.modal_detalhe_compra import (
    criar_dialogo_detalhe_compra,
    formatar_data_hora_br,
)
from ui.components.modal_evolucao_preco import criar_bottom_sheet_evolucao_preco
from ui.theme import (
    ALTURA_ALVO_TOQUE_MINIMA,
    ESPACAMENTO_LG,
    ESPACAMENTO_MD,
    ESPACAMENTO_SM,
    PaletaTema,
    RAIO_CARD,
    RAIO_CHIP,
    TAMANHO_CORPO,
    TAMANHO_LEGENDA,
    TAMANHO_SUBTITULO,
    TAMANHO_TITULO_SECAO,
    TAMANHO_TITULO_TELA,
    adaptar_cor_status,
    definir_paleta_ativa,
    gradiente_primario,
    mapear_icone_gamificacao,
    obter_decoracao_card,
    obter_paleta_ativa,
)


def _normalizar_para_utc(instante: datetime) -> datetime:
    """Garante que um datetime possua timezone UTC para comparacao segura."""
    if instante.tzinfo is None:
        return instante.replace(tzinfo=timezone.utc)
    return instante.astimezone(timezone.utc)


def filtrar_sessoes_por_periodo(
    sessoes: list[SessaoCompra],
    dias: int | None,
    referencia: datetime | None = None,
) -> list[SessaoCompra]:
    """Filtra sessoes salvas dentro dos ultimos N dias a partir da referencia.

    Args:
        sessoes: Lista de sessoes de compra salvas.
        dias: Janela em dias (ex.: 7 ou 30), ou None para todo o periodo.
        referencia: Instante de referencia opcional (padrao UTC atual).

    Returns:
        Lista filtrada de SessaoCompra preservando a ordem recebida.
    """
    if dias is None:
        return list(sessoes)

    if isinstance(dias, bool) or not isinstance(dias, int) or dias <= 0:
        raise ValueError(
            "O filtro de periodo em dias deve ser um inteiro positivo ou None."
        )

    ref_utc = _normalizar_para_utc(
        referencia if referencia is not None else datetime.now(timezone.utc)
    )
    limite_inferior = ref_utc - timedelta(days=dias)

    filtradas: list[SessaoCompra] = []
    for sessao in sessoes:
        data_ref = sessao.data_fim or sessao.data_inicio
        instante_sessao = _normalizar_para_utc(datetime.fromisoformat(data_ref))
        if instante_sessao >= limite_inferior:
            filtradas.append(sessao)

    return filtradas


def _rotulo_status_orcamento(nivel: NivelAlertaOrcamento) -> str:
    """Retorna texto compacto do badge de status para os cards do historico."""
    mapa: dict[NivelAlertaOrcamento, str] = {
        NivelAlertaOrcamento.SEM_LIMITE: "Sem limite",
        NivelAlertaOrcamento.SEGURO: "Dentro da meta",
        NivelAlertaOrcamento.ATENCAO: "Atencao",
        NivelAlertaOrcamento.ATINGIDO: "No limite",
        NivelAlertaOrcamento.EXCEDIDO: "Excedido",
    }
    return mapa[nivel]


def _criar_card_kpi(
    titulo: str,
    valor: str,
    subtitulo: str,
    paleta: PaletaTema,
    cor_valor: str | None = None,
) -> ft.Container:
    """Constroi um card de KPI padronizado para a grade 2x2 do Dashboard."""
    cor_efetiva = cor_valor if cor_valor is not None else paleta.texto_principal
    return ft.Container(
        content=ft.Column(
            controls=[
                ft.Text(
                    titulo,
                    size=TAMANHO_LEGENDA,
                    color=paleta.texto_secundario,
                    max_lines=1,
                    overflow=ft.TextOverflow.ELLIPSIS,
                ),
                ft.Text(
                    valor,
                    size=TAMANHO_TITULO_SECAO + 1,
                    weight=ft.FontWeight.BOLD,
                    color=cor_efetiva,
                    max_lines=1,
                    overflow=ft.TextOverflow.ELLIPSIS,
                ),
                ft.Text(
                    subtitulo,
                    size=TAMANHO_LEGENDA - 1,
                    color=paleta.texto_secundario,
                    max_lines=1,
                    overflow=ft.TextOverflow.ELLIPSIS,
                ),
            ],
            spacing=4,
            tight=True,
        ),
        expand=True,
        **obter_decoracao_card(paleta=paleta),
    )


class DashboardView(ft.Column):
    """View completa do Dashboard Analitico com filtros, KPIs, grafico e historico."""

    def __init__(
        self,
        repository: CompraRepository,
        on_abrir_configuracoes: Callable[[], None] | None = None,
    ) -> None:
        """Inicializa o Dashboard carregando as sessoes salvas do SQLite.

        Args:
            repository: Instancia de CompraRepository para leitura do historico.
            on_abrir_configuracoes: Callback opcional acionado ao tocar no
                botao de configuracoes no cabecalho.
        """
        super().__init__(expand=True, spacing=0)
        self._repository: CompraRepository = repository
        self._on_abrir_configuracoes: Callable[[], None] | None = (
            on_abrir_configuracoes
        )
        self._periodo_dias: int | None = None
        self._sessoes_todas: list[SessaoCompra] = []
        self._sessoes_filtradas: list[SessaoCompra] = []
        self._raiox_categorias: list[ItemRaioXCategoria] = []

        paleta = obter_paleta_ativa()

        self._texto_subtitulo = ft.Text(
            "Visão geral das suas compras salvas",
            size=TAMANHO_LEGENDA,
            color=paleta.texto_secundario,
        )
        self._linha_filtros = ft.Row(spacing=ESPACAMENTO_SM)
        self._lista_conteudo = ft.ListView(
            expand=True,
            spacing=ESPACAMENTO_MD,
            padding=ft.Padding.only(
                left=ESPACAMENTO_MD,
                right=ESPACAMENTO_MD,
                top=ESPACAMENTO_SM,
                bottom=ESPACAMENTO_LG,
            ),
        )

        self._icone_evolucao_precos = ft.IconButton(
            icon=ft.Icons.SHOW_CHART_ROUNDED,
            icon_color=paleta.roxo_neon,
            tooltip="Evolução de Preços",
            width=ALTURA_ALVO_TOQUE_MINIMA,
            height=ALTURA_ALVO_TOQUE_MINIMA,
            on_click=self._ao_clicar_evolucao_precos,
        )
        self._botao_evolucao_precos = ft.Container(
            content=self._icone_evolucao_precos,
            bgcolor=paleta.superficie_card,
            border=ft.Border.all(1, paleta.borda_sutil),
            border_radius=ft.BorderRadius.all(RAIO_CHIP),
            data="botao_evolucao_precos",
        )

        self._icone_exportar_csv = ft.IconButton(
            icon=ft.Icons.DOWNLOAD_ROUNDED,
            icon_color=paleta.roxo_neon,
            tooltip="Exportar backup CSV",
            width=ALTURA_ALVO_TOQUE_MINIMA,
            height=ALTURA_ALVO_TOQUE_MINIMA,
            on_click=self._ao_clicar_exportar_csv,
        )
        self._botao_exportar_csv = ft.Container(
            content=self._icone_exportar_csv,
            bgcolor=paleta.superficie_card,
            border=ft.Border.all(1, paleta.borda_sutil),
            border_radius=ft.BorderRadius.all(RAIO_CHIP),
            data="botao_exportar_csv",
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
            data="botao_configuracoes_dashboard",
        )

        self._titulo_tela = ft.Text(
            "Dashboard Analítico",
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
                                    self._texto_subtitulo,
                                ],
                                spacing=2,
                                expand=True,
                            ),
                            ft.Row(
                                controls=[
                                    self._botao_evolucao_precos,
                                    self._botao_exportar_csv,
                                    self._botao_configuracoes,
                                ],
                                spacing=ESPACAMENTO_SM,
                                tight=True,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    self._linha_filtros,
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

        self.controls = [self._cabecalho, self._lista_conteudo]
        self.recarregar(atualizar_tela=False)

    def _ao_clicar_configuracoes(self, _evento: ft.ControlEvent) -> None:
        """Aciona callback externo para abrir o modal de configuracoes."""
        if self._on_abrir_configuracoes is not None:
            self._on_abrir_configuracoes()

    @property
    def periodo_dias(self) -> int | None:
        """Retorna o filtro de periodo atualmente selecionado (7, 30 ou None)."""
        return self._periodo_dias

    @property
    def sessoes_filtradas(self) -> list[SessaoCompra]:
        """Retorna copia das sessoes atualmente exibidas no Dashboard."""
        return list(self._sessoes_filtradas)

    @property
    def raiox_categorias(self) -> list[ItemRaioXCategoria]:
        """Retorna copia do Raio-X por categoria calculado para o periodo atual."""
        return list(self._raiox_categorias)

    def _obter_pagina(self) -> ft.Page | None:
        """Retorna a pagina anexada ou None se o controle ainda estiver desanexado."""
        try:
            return self.page
        except RuntimeError:
            return None

    def aplicar_tema(
        self,
        paleta: PaletaTema | None = None,
        atualizar_tela: bool = True,
    ) -> None:
        """Re-aplica a PaletaTema ativa em todos os cards e graficos do Dashboard."""
        if paleta is not None:
            definir_paleta_ativa(paleta)
        self._atualizar_chips_filtro()
        self._construir_corpo()
        if atualizar_tela and self._obter_pagina() is not None:
            self.update()

    def selecionar_periodo(
        self,
        dias: int | None,
        atualizar_tela: bool = True,
    ) -> None:
        """Altera o filtro de periodo e recalcula KPIs, grafico e historico."""
        self._periodo_dias = dias
        self.recarregar(atualizar_tela=atualizar_tela)

    def recarregar(self, atualizar_tela: bool = True) -> None:
        """Recarrega sessoes salvas do SQLite e atualiza toda a interface."""
        self._sessoes_todas = self._repository.listar_sessoes_salvas()
        self._sessoes_filtradas = filtrar_sessoes_por_periodo(
            self._sessoes_todas,
            self._periodo_dias,
        )
        self._atualizar_chips_filtro()
        self._construir_corpo()

        if atualizar_tela and self._obter_pagina() is not None:
            self.update()

    def exportar_historico_csv(
        self,
        diretorio_destino: Path | None = None,
    ) -> Path | None:
        """Exporta todo o historico de compras salvas para um arquivo CSV seguro.

        Args:
            diretorio_destino: Diretorio opcional para gravacao do backup.

        Returns:
            Caminho do arquivo gerado, ou None caso nao existam compras salvas.
        """
        paleta = obter_paleta_ativa()
        sessoes_salvas = self._repository.listar_sessoes_salvas()
        pagina = self._obter_pagina()

        if not sessoes_salvas:
            if pagina is not None:
                pagina.show_dialog(
                    ft.SnackBar(
                        content=ft.Text(
                            "Nenhuma compra salva para exportar.",
                            color=paleta.texto_principal,
                        ),
                        bgcolor=paleta.superficie_elevada,
                    )
                )
            return None

        itens_por_sessao: dict[int, list[ItemCompra]] = {}
        for sessao in sessoes_salvas:
            if sessao.id is not None:
                itens_por_sessao[sessao.id] = self._repository.listar_itens_sessao(
                    sessao.id
                )

        try:
            caminho_gerado = salvar_backup_csv(
                sessoes=sessoes_salvas,
                itens_por_sessao=itens_por_sessao,
                diretorio_destino=diretorio_destino,
            )
        except (ErroExportacao, OSError) as erro:
            if pagina is not None:
                pagina.show_dialog(
                    ft.SnackBar(
                        content=ft.Text(
                            f"Falha ao exportar backup CSV: {erro}",
                            color=paleta.texto_principal,
                        ),
                        bgcolor=paleta.superficie_elevada,
                    )
                )
            return None

        if pagina is not None:
            dialogo_confirmacao = ft.AlertDialog(
                modal=False,
                bgcolor=paleta.superficie_card,
                shape=ft.RoundedRectangleBorder(radius=RAIO_CARD),
                title=ft.Row(
                    controls=[
                        ft.Icon(
                            ft.Icons.CHECK_ROUNDED,
                            color=paleta.status_economia,
                            size=24,
                        ),
                        ft.Text(
                            "Backup CSV exportado",
                            size=TAMANHO_TITULO_SECAO,
                            weight=ft.FontWeight.BOLD,
                            color=paleta.texto_principal,
                        ),
                    ],
                    spacing=ESPACAMENTO_SM,
                ),
                content=ft.Column(
                    controls=[
                        ft.Text(
                            f"Arquivo gerado: {caminho_gerado.name}",
                            size=TAMANHO_CORPO,
                            weight=ft.FontWeight.W_600,
                            color=paleta.texto_principal,
                        ),
                        ft.Text(
                            f"Local: {caminho_gerado}",
                            size=TAMANHO_LEGENDA,
                            color=paleta.texto_secundario,
                        ),
                    ],
                    spacing=ESPACAMENTO_SM,
                    tight=True,
                ),
                actions=[
                    ft.FilledButton(
                        content="Fechar",
                        height=ALTURA_ALVO_TOQUE_MINIMA,
                        on_click=lambda _e: pagina.pop_dialog(),
                        style=ft.ButtonStyle(
                            bgcolor=paleta.roxo_neon,
                            color=paleta.texto_sobre_primaria,
                        ),
                    )
                ],
                actions_alignment=ft.MainAxisAlignment.END,
            )
            pagina.show_dialog(dialogo_confirmacao)

        return caminho_gerado

    def _ao_clicar_exportar_csv(self, _evento: ft.ControlEvent) -> None:
        """Handler de clique no botao de exportacao de backup CSV."""
        self.exportar_historico_csv()

    def _atualizar_chips_filtro(self) -> None:
        """Renderiza chips de filtro de periodo com alvos ergonomicos de 48 px."""
        paleta = obter_paleta_ativa()
        self._cabecalho.bgcolor = paleta.bg_principal
        self._titulo_tela.color = paleta.texto_principal
        self._texto_subtitulo.color = paleta.texto_secundario
        self._icone_evolucao_precos.icon_color = paleta.roxo_neon
        self._botao_evolucao_precos.bgcolor = paleta.superficie_card
        self._botao_evolucao_precos.border = ft.Border.all(1, paleta.borda_sutil)
        self._icone_exportar_csv.icon_color = paleta.roxo_neon
        self._botao_exportar_csv.bgcolor = paleta.superficie_card
        self._botao_exportar_csv.border = ft.Border.all(1, paleta.borda_sutil)
        self._icone_configuracoes.icon_color = paleta.texto_secundario
        self._botao_configuracoes.bgcolor = paleta.superficie_card
        self._botao_configuracoes.border = ft.Border.all(1, paleta.borda_sutil)

        opcoes: list[tuple[str, int | None]] = [
            ("7 dias", 7),
            ("30 dias", 30),
            ("Tudo", None),
        ]
        chips: list[ft.Control] = []
        for rotulo, valor_dias in opcoes:
            ativo = self._periodo_dias == valor_dias
            chip = ft.Container(
                content=ft.Text(
                    rotulo,
                    size=TAMANHO_CORPO,
                    weight=ft.FontWeight.BOLD if ativo else ft.FontWeight.W_500,
                    color=(
                        paleta.texto_sobre_primaria
                        if ativo
                        else paleta.texto_secundario
                    ),
                    text_align=ft.TextAlign.CENTER,
                ),
                gradient=gradiente_primario(paleta) if ativo else None,
                bgcolor=None if ativo else paleta.superficie_card,
                border=None if ativo else ft.Border.all(1, paleta.borda_sutil),
                border_radius=ft.BorderRadius.all(RAIO_CHIP),
                height=ALTURA_ALVO_TOQUE_MINIMA,
                alignment=ft.Alignment.CENTER,
                expand=True,
                on_click=lambda _e, d=valor_dias: self.selecionar_periodo(d),
            )
            chips.append(chip)

        self._linha_filtros.controls = chips

    def _calcular_media_anteriores(self, sessao_alvo: SessaoCompra) -> int | None:
        """Calcula o ticket medio das compras anteriores a uma sessao especifica."""
        data_alvo = sessao_alvo.data_fim or sessao_alvo.data_inicio
        id_alvo = sessao_alvo.id or 0
        anteriores = [
            s
            for s in self._sessoes_todas
            if (s.data_fim or s.data_inicio, s.id or 0) < (data_alvo, id_alvo)
        ]
        if not anteriores:
            return None
        return calcular_metricas_dashboard(anteriores).ticket_medio_centavos

    def construir_dialogo_detalhe(self, sessao: SessaoCompra) -> ft.AlertDialog:
        """Carrega os itens da sessao no SQLite e monta o modal de detalhes."""
        itens = (
            self._repository.listar_itens_sessao(sessao.id)
            if sessao.id is not None
            else []
        )
        media_anterior = self._calcular_media_anteriores(sessao)
        feedback = gerar_feedback_compra(
            sessao=sessao,
            media_gasto_anterior_centavos=media_anterior,
        )

        def fechar_modal() -> None:
            pagina = self._obter_pagina()
            if pagina is not None:
                pagina.pop_dialog()

        return criar_dialogo_detalhe_compra(
            sessao=sessao,
            itens=itens,
            feedback=feedback,
            on_fechar=fechar_modal,
        )

    def _abrir_detalhe_compra(self, sessao: SessaoCompra) -> None:
        """Abre modal somente leitura exibindo os itens da compra selecionada."""
        pagina = self._obter_pagina()
        if pagina is None:
            return
        dialogo = self.construir_dialogo_detalhe(sessao)
        pagina.show_dialog(dialogo)

    def construir_modal_evolucao_precos(
        self,
        produto_inicial: str | None = None,
    ) -> ft.BottomSheet:
        """Constroi o BottomSheet de Evolucao de Precos com a PaletaTema ativa."""
        paleta_atual = obter_paleta_ativa()

        def fechar_modal() -> None:
            pagina = self._obter_pagina()
            if pagina is not None:
                pagina.pop_dialog()

        return criar_bottom_sheet_evolucao_preco(
            listar_produtos=lambda termo: (
                self._repository.listar_produtos_com_historico(
                    termo=termo,
                    limite=20,
                )
            ),
            listar_historico_produto=(
                self._repository.listar_historico_preco_produto
            ),
            on_fechar=fechar_modal,
            paleta=paleta_atual,
            produto_inicial=produto_inicial,
        )

    def _abrir_evolucao_precos(
        self,
        produto_inicial: str | None = None,
    ) -> None:
        """Exibe o BottomSheet interativo de Evolucao de Precos na pagina."""
        pagina = self._obter_pagina()
        if pagina is None:
            return
        sheet = self.construir_modal_evolucao_precos(
            produto_inicial=produto_inicial
        )
        pagina.show_dialog(sheet)

    def _ao_clicar_evolucao_precos(self, _evento: ft.ControlEvent) -> None:
        """Handler de clique nos atalhos de Evolucao de Precos do Dashboard."""
        self._abrir_evolucao_precos()

    def _criar_card_acao_evolucao_precos(self) -> ft.Container:
        """Cria card compacto de 1 toque para abrir a analise de inflacao pessoal."""
        paleta = obter_paleta_ativa()
        return ft.Container(
            content=ft.Row(
                controls=[
                    ft.Container(
                        content=ft.Icon(
                            ft.Icons.SHOW_CHART_ROUNDED,
                            color=paleta.roxo_neon,
                            size=22,
                        ),
                        width=40,
                        height=40,
                        bgcolor=paleta.roxo_suave_fundo,
                        border_radius=ft.BorderRadius.all(RAIO_CHIP),
                        alignment=ft.Alignment.CENTER,
                    ),
                    ft.Column(
                        controls=[
                            ft.Text(
                                "Evolução de Preços",
                                size=TAMANHO_CORPO,
                                weight=ft.FontWeight.BOLD,
                                color=paleta.texto_principal,
                            ),
                            ft.Text(
                                "Inflação pessoal e menor preço por produto",
                                size=TAMANHO_LEGENDA,
                                color=paleta.texto_secundario,
                            ),
                        ],
                        spacing=2,
                        tight=True,
                        expand=True,
                    ),
                    ft.Icon(
                        ft.Icons.CHEVRON_RIGHT_ROUNDED,
                        color=paleta.texto_secundario,
                        size=22,
                    ),
                ],
                spacing=ESPACAMENTO_SM,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            on_click=self._ao_clicar_evolucao_precos,
            data="card_acao_evolucao_precos",
            **obter_decoracao_card(paleta=paleta),
        )

    def _criar_estado_vazio(self) -> ft.Container:
        """Constroi card orientativo quando nao ha compras salvas no periodo."""
        paleta = obter_paleta_ativa()
        if not self._sessoes_todas:
            titulo = "Nenhuma compra salva ainda"
            descricao = (
                "Finalize e salve sua primeira compra na aba Carrinho para "
                "desbloquear métricas, gráficos e feedback gamificado."
            )
            acao_extra: list[ft.Control] = []
        else:
            titulo = "Nenhuma compra neste período"
            descricao = (
                "Não há compras salvas nos dias selecionados. "
                "Altere o filtro acima para visualizar todo o histórico."
            )
            acao_extra = [
                ft.OutlinedButton(
                    content="Ver todo o período",
                    height=ALTURA_ALVO_TOQUE_MINIMA,
                    on_click=lambda _e: self.selecionar_periodo(None),
                    style=ft.ButtonStyle(
                        color=paleta.roxo_neon,
                        side=ft.BorderSide(1, paleta.roxo_neon),
                        shape=ft.RoundedRectangleBorder(radius=RAIO_CHIP),
                    ),
                )
            ]

        return ft.Container(
            content=ft.Column(
                controls=[
                    ft.Container(
                        content=ft.Icon(
                            ft.Icons.INSIGHTS,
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
                        titulo,
                        size=TAMANHO_TITULO_SECAO,
                        weight=ft.FontWeight.BOLD,
                        color=paleta.texto_principal,
                        text_align=ft.TextAlign.CENTER,
                    ),
                    ft.Text(
                        descricao,
                        size=TAMANHO_CORPO,
                        color=paleta.texto_secundario,
                        text_align=ft.TextAlign.CENTER,
                    ),
                    *acao_extra,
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

    def _criar_card_destaque_gamificacao(
        self,
        ultima_compra: SessaoCompra,
    ) -> ft.Container:
        """Constroi card de destaque com feedback gamificado da compra mais recente."""
        paleta = obter_paleta_ativa()
        media_anterior = self._calcular_media_anteriores(ultima_compra)
        feedback = gerar_feedback_compra(
            sessao=ultima_compra,
            media_gasto_anterior_centavos=media_anterior,
        )
        cor_feedback = adaptar_cor_status(feedback.cor_hex, paleta)
        icone = mapear_icone_gamificacao(feedback.icone_chave)

        return ft.Container(
            content=ft.Row(
                controls=[
                    ft.Container(
                        content=ft.Icon(icone, size=28, color=cor_feedback),
                        width=52,
                        height=52,
                        border_radius=ft.BorderRadius.all(26),
                        bgcolor=paleta.superficie_elevada,
                        border=ft.Border.all(1, cor_feedback),
                        alignment=ft.Alignment.CENTER,
                    ),
                    ft.Column(
                        controls=[
                            ft.Row(
                                controls=[
                                    ft.Container(
                                        content=ft.Text(
                                            feedback.selo,
                                            size=TAMANHO_LEGENDA - 1,
                                            weight=ft.FontWeight.BOLD,
                                            color=cor_feedback,
                                        ),
                                        bgcolor=paleta.superficie_elevada,
                                        border=ft.Border.all(1, cor_feedback),
                                        border_radius=ft.BorderRadius.all(
                                            RAIO_CHIP
                                        ),
                                        padding=ft.Padding.symmetric(
                                            horizontal=8,
                                            vertical=3,
                                        ),
                                    ),
                                    ft.Text(
                                        "Última compra",
                                        size=TAMANHO_LEGENDA - 1,
                                        color=paleta.texto_secundario,
                                    ),
                                ],
                                spacing=ESPACAMENTO_SM,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            ),
                            ft.Text(
                                feedback.titulo,
                                size=TAMANHO_SUBTITULO,
                                weight=ft.FontWeight.BOLD,
                                color=paleta.texto_principal,
                            ),
                            ft.Text(
                                feedback.mensagem,
                                size=TAMANHO_LEGENDA,
                                color=paleta.texto_secundario,
                            ),
                        ],
                        spacing=4,
                        expand=True,
                    ),
                ],
                spacing=ESPACAMENTO_MD,
                vertical_alignment=ft.CrossAxisAlignment.START,
            ),
            **obter_decoracao_card(borda_cor=cor_feedback, paleta=paleta),
        )

    def _criar_card_historico(self, sessao: SessaoCompra) -> ft.Container:
        """Constroi card clicavel para uma compra salva no historico."""
        paleta = obter_paleta_ativa()
        status = avaliar_orcamento_atual(
            total_gasto_centavos=sessao.total_gasto_centavos,
            limite_centavos=sessao.limite_centavos,
        )
        cor_status = adaptar_cor_status(status.cor_hex, paleta)
        data_ref = sessao.data_fim or sessao.data_inicio
        data_fmt = formatar_data_hora_br(data_ref)
        rotulo_status = _rotulo_status_orcamento(status.nivel)

        badge_status = ft.Container(
            content=ft.Text(
                rotulo_status,
                size=TAMANHO_LEGENDA - 1,
                weight=ft.FontWeight.BOLD,
                color=cor_status,
            ),
            bgcolor=paleta.superficie_elevada,
            border=ft.Border.all(1, cor_status),
            border_radius=ft.BorderRadius.all(RAIO_CHIP),
            padding=ft.Padding.symmetric(horizontal=8, vertical=4),
        )

        subtitulo_economia = (
            f"Economia: {formatar_brl(sessao.total_economizado_centavos)}"
            if sessao.total_economizado_centavos > 0
            else "Sem economia em promoções"
        )

        controles_esquerda: list[ft.Control] = []
        if sessao.estabelecimento:
            controles_esquerda.append(
                ft.Row(
                    controls=[
                        ft.Icon(
                            ft.Icons.STOREFRONT_ROUNDED,
                            size=15,
                            color=paleta.roxo_neon,
                        ),
                        ft.Text(
                            sessao.estabelecimento,
                            size=TAMANHO_CORPO,
                            weight=ft.FontWeight.BOLD,
                            color=paleta.texto_principal,
                            max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS,
                            expand=True,
                        ),
                    ],
                    spacing=5,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                )
            )

        controles_esquerda.extend(
            [
                ft.Text(
                    data_fmt,
                    size=(
                        TAMANHO_LEGENDA
                        if sessao.estabelecimento
                        else TAMANHO_CORPO
                    ),
                    weight=(
                        ft.FontWeight.NORMAL
                        if sessao.estabelecimento
                        else ft.FontWeight.W_600
                    ),
                    color=(
                        paleta.texto_secundario
                        if sessao.estabelecimento
                        else paleta.texto_principal
                    ),
                ),
                ft.Text(
                    subtitulo_economia,
                    size=TAMANHO_LEGENDA,
                    color=(
                        paleta.status_economia
                        if sessao.total_economizado_centavos > 0
                        else paleta.texto_secundario
                    ),
                ),
            ]
        )
        if sessao.ajuste_caixa_centavos != 0:
            rotulo_ajuste = (
                f"Desconto caixa: -{formatar_brl(abs(sessao.ajuste_caixa_centavos))}"
                if sessao.ajuste_caixa_centavos < 0
                else f"Acréscimo caixa: +{formatar_brl(sessao.ajuste_caixa_centavos)}"
            )
            cor_ajuste = (
                paleta.status_economia
                if sessao.ajuste_caixa_centavos < 0
                else paleta.status_alerta
            )
            controles_esquerda.append(
                ft.Text(
                    rotulo_ajuste,
                    size=TAMANHO_LEGENDA - 1,
                    weight=ft.FontWeight.W_600,
                    color=cor_ajuste,
                    data="tag_ajuste_caixa",
                )
            )

        return ft.Container(
            content=ft.Row(
                controls=[
                    ft.Column(
                        controls=controles_esquerda,
                        spacing=2,
                        expand=True,
                    ),
                    ft.Column(
                        controls=[
                            ft.Text(
                                formatar_brl(sessao.total_gasto_centavos),
                                size=TAMANHO_SUBTITULO,
                                weight=ft.FontWeight.BOLD,
                                color=paleta.texto_principal,
                            ),
                            badge_status,
                        ],
                        horizontal_alignment=ft.CrossAxisAlignment.END,
                        spacing=4,
                    ),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=ESPACAMENTO_SM,
            ),
            on_click=lambda _e, s=sessao: self._abrir_detalhe_compra(s),
            **obter_decoracao_card(paleta=paleta),
        )

    def _construir_corpo(self) -> None:
        """Monta destaque gamificado, grade 2x2 de KPIs, grafico e historico."""
        paleta = obter_paleta_ativa()
        total_periodo = len(self._sessoes_filtradas)
        if total_periodo == 1:
            self._texto_subtitulo.value = "1 compra salva no período selecionado"
        else:
            self._texto_subtitulo.value = (
                f"{total_periodo} compras salvas no período selecionado"
            )

        if not self._sessoes_filtradas:
            self._raiox_categorias = []
            self._lista_conteudo.controls = [self._criar_estado_vazio()]
            return

        metricas = calcular_metricas_dashboard(self._sessoes_filtradas)

        if metricas.taxa_adesao_orcamento is not None:
            valor_adesao = formatar_percentual_pt_br(metricas.taxa_adesao_orcamento)
            subtitulo_adesao = "Dentro do limite"
            cor_adesao = (
                paleta.status_economia
                if metricas.taxa_adesao_orcamento >= 80
                else paleta.roxo_neon
            )
        else:
            valor_adesao = str(metricas.total_compras_salvas)
            subtitulo_adesao = "Compras sem limite"
            cor_adesao = paleta.roxo_neon

        grade_kpis = ft.Column(
            controls=[
                ft.Row(
                    controls=[
                        _criar_card_kpi(
                            titulo="Total Gasto",
                            valor=formatar_brl(metricas.total_gasto_centavos),
                            subtitulo=f"{metricas.total_compras_salvas} compras",
                            paleta=paleta,
                        ),
                        _criar_card_kpi(
                            titulo="Economia",
                            valor=formatar_brl(
                                metricas.total_economizado_centavos
                            ),
                            subtitulo="Em promoções",
                            paleta=paleta,
                            cor_valor=paleta.status_economia,
                        ),
                    ],
                    spacing=ESPACAMENTO_SM,
                ),
                ft.Row(
                    controls=[
                        _criar_card_kpi(
                            titulo="Ticket Médio",
                            valor=formatar_brl(metricas.ticket_medio_centavos),
                            subtitulo="Por compra",
                            paleta=paleta,
                        ),
                        _criar_card_kpi(
                            titulo="Adesão ao Orçamento",
                            valor=valor_adesao,
                            subtitulo=subtitulo_adesao,
                            paleta=paleta,
                            cor_valor=cor_adesao,
                        ),
                    ],
                    spacing=ESPACAMENTO_SM,
                ),
            ],
            spacing=ESPACAMENTO_SM,
            tight=True,
        )

        ids_sessoes = [
            sessao.id
            for sessao in self._sessoes_filtradas
            if sessao.id is not None
        ]
        itens_periodo = self._repository.listar_itens_por_sessoes(ids_sessoes)
        self._raiox_categorias = calcular_raiox_categorias(itens_periodo)

        grafico = GraficoOrcamento(self._sessoes_filtradas)
        grafico_categorias = GraficoCategorias(self._raiox_categorias)

        cards_historico: list[ft.Control] = [
            ft.Text(
                "Histórico de compras salvas",
                size=TAMANHO_SUBTITULO,
                weight=ft.FontWeight.BOLD,
                color=paleta.texto_principal,
            ),
            *[
                self._criar_card_historico(sessao)
                for sessao in self._sessoes_filtradas
            ],
        ]

        controles_corpo: list[ft.Control] = []
        if metricas.ultima_compra is not None:
            controles_corpo.append(
                self._criar_card_destaque_gamificacao(metricas.ultima_compra)
            )
        controles_corpo.append(grade_kpis)
        controles_corpo.append(grafico)
        controles_corpo.append(grafico_categorias)
        controles_corpo.append(self._criar_card_acao_evolucao_precos())
        controles_corpo.extend(cards_historico)

        self._lista_conteudo.controls = controles_corpo


__all__ = [
    "DashboardView",
    "filtrar_sessoes_por_periodo",
]
