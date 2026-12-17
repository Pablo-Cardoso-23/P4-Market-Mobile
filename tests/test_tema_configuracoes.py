"""Testes unitarios, AST e smoke tests para Tema Dinamico e Configuracoes v2.0."""

from __future__ import annotations

import ast
from collections.abc import Coroutine, Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import flet as ft
import pytest

from core.config import LIMIAR_ALERTA_ORCAMENTO
from core.database import inicializar_banco, obter_conexao
import main as app_main
from models.configuracao import (
    ErroValidacaoConfiguracao,
    LIMIARES_ALERTA_SUGERIDOS,
    ModoTema,
    PreferenciasApp,
)
from models.item import ItemCompra, TipoPromocao
from repositories.compra_repository import CompraRepository
from repositories.config_repository import ConfigRepository
from repositories.lista_repository import ListaRepository
from services.gamificacao import (
    ErroGamificacao,
    NivelAlertaOrcamento,
    avaliar_orcamento_atual,
)
from ui.components.modal_comparador import criar_bottom_sheet_comparador
from ui.components.modal_configuracoes import criar_bottom_sheet_configuracoes
from ui.components.modal_detalhe_compra import criar_dialogo_detalhe_compra
from ui.components.modal_fechamento import (
    criar_dialogo_fechamento,
    criar_dialogo_feedback_gamificacao,
)
from ui.components.modal_item import criar_bottom_sheet_item
from ui.theme import (
    PALETA_CLARA,
    PALETA_ESCURA,
    adaptar_cor_status,
    definir_paleta_ativa,
    obter_borda_campo_texto,
    obter_decoracao_card,
    obter_paleta_ativa,
    obter_tema_flet,
    resolver_paleta,
    resolver_theme_mode,
)
from ui.views.carrinho_view import CarrinhoView
from ui.views.dashboard_view import DashboardView
from ui.views.lista_view import ListaView


@pytest.fixture(autouse=True)
def _restaurar_paleta_padrao() -> Iterator[None]:
    """Garante que cada teste termine com PALETA_ESCURA ativa globalmente."""
    definir_paleta_ativa(PALETA_ESCURA)
    try:
        yield
    finally:
        definir_paleta_ativa(PALETA_ESCURA)


class _JanelaFalsa:
    """Dubla page.window para testes de main.py."""

    def __init__(self) -> None:
        self.width: int | None = None
        self.height: int | None = None


class _PaginaFalsaTema:
    """Dubla ft.Page suportando brilho do sistema e dialogos para testes v2.0."""

    def __init__(
        self,
        brilho_inicial: ft.Brightness = ft.Brightness.DARK,
    ) -> None:
        self.title: str = ""
        self.theme_mode: ft.ThemeMode | None = None
        self.theme: ft.Theme | None = None
        self.dark_theme: ft.Theme | None = None
        self.bgcolor: str | None = None
        self.padding: ft.PaddingValue | None = None
        self.navigation_bar: ft.NavigationBar | None = None
        self.platform_brightness: ft.Brightness = brilho_inicial
        self.on_platform_brightness_change: Any = None
        self.window: _JanelaFalsa = _JanelaFalsa()
        self.controles_adicionados: list[ft.Control] = []
        self.tarefas_agendadas: list[Any] = []
        self.dialogos_abertos: list[ft.Control] = []
        self.atualizacoes: int = 0

    def add(self, *controls: ft.Control) -> None:
        self.controles_adicionados.extend(controls)

    def update(self) -> None:
        self.atualizacoes += 1

    def show_dialog(self, dialogo: ft.Control) -> None:
        self.dialogos_abertos.append(dialogo)

    def pop_dialog(self) -> None:
        if self.dialogos_abertos:
            self.dialogos_abertos.pop()

    def run_task(self, handler: Any, *args: Any, **kwargs: Any) -> None:
        coro = handler(*args, **kwargs) if callable(handler) else handler
        if isinstance(coro, Coroutine):
            coro.close()
        self.tarefas_agendadas.append(handler)


class TestPersistenciaConfiguracoes:
    """Valida tabela configuracoes, modelo PreferenciasApp e ConfigRepository."""

    def test_criacao_idempotente_tabela_configuracoes(self, tmp_path: Path) -> None:
        """Verifica que inicializar_banco cria configuracoes de forma idempotente."""
        banco = tmp_path / "config_idempotente.db"
        inicializar_banco(banco)
        inicializar_banco(banco)

        with obter_conexao(banco) as conexao:
            colunas = {
                str(linha["name"])
                for linha in conexao.execute(
                    "PRAGMA table_info(configuracoes);"
                ).fetchall()
            }
        assert colunas == {"chave", "valor"}

    def test_config_repository_padroes_upsert_e_fallback(self, tmp_path: Path) -> None:
        """Valida leitura de padroes, UPSERT e fallback para valores corrompidos."""
        banco = tmp_path / "config_repo.db"
        repo = ConfigRepository(banco)

        padrao = repo.obter_preferencias()
        assert padrao.modo_tema == ModoTema.SISTEMA
        assert padrao.limiar_alerta_orcamento == LIMIAR_ALERTA_ORCAMENTO

        repo.salvar_modo_tema(ModoTema.CLARO)
        repo.salvar_limiar_alerta(Decimal("0.75"))
        atualizado = repo.obter_preferencias()
        assert atualizado.modo_tema == ModoTema.CLARO
        assert atualizado.limiar_alerta_orcamento == Decimal("0.75")

        repo.salvar_modo_tema(ModoTema.ESCURO)
        repo.salvar_limiar_alerta(Decimal("0.90"))
        reescrito = repo.obter_preferencias()
        assert reescrito.modo_tema == ModoTema.ESCURO
        assert reescrito.limiar_alerta_orcamento == Decimal("0.90")

        # Simula valores desconhecidos gravados externamente no SQLite
        with obter_conexao(banco) as conexao:
            conexao.execute(
                "UPDATE configuracoes SET valor = ? WHERE chave = ?;",
                ("neon_inexistente", "modo_tema"),
            )
            conexao.execute(
                "UPDATE configuracoes SET valor = ? WHERE chave = ?;",
                ("9.99", "limiar_alerta_orcamento"),
            )

        recuperado = repo.obter_preferencias()
        assert recuperado.modo_tema == ModoTema.SISTEMA
        assert recuperado.limiar_alerta_orcamento == LIMIAR_ALERTA_ORCAMENTO

    @pytest.mark.parametrize(
        "limiar_invalido",
        [
            Decimal("0.49"),
            Decimal("0.96"),
            Decimal("0"),
            Decimal("-0.80"),
            0.80,
            True,
            "0.80",
        ],
    )
    def test_rejeita_limiares_invalidos(
        self,
        tmp_path: Path,
        limiar_invalido: object,
    ) -> None:
        """Rejeita limiares fora de [0.50, 0.95] ou tipos nao-Decimal."""
        repo = ConfigRepository(tmp_path / "config_invalido.db")
        with pytest.raises(ErroValidacaoConfiguracao):
            PreferenciasApp(limiar_alerta_orcamento=limiar_invalido)  # type: ignore[arg-type]
        with pytest.raises(ErroValidacaoConfiguracao):
            repo.salvar_limiar_alerta(limiar_invalido)  # type: ignore[arg-type]

    def test_rejeita_modo_tema_invalido(self, tmp_path: Path) -> None:
        """Rejeita modos de tema desconhecidos."""
        repo = ConfigRepository(tmp_path / "tema_invalido.db")
        with pytest.raises(ErroValidacaoConfiguracao):
            PreferenciasApp(modo_tema="sepia")  # type: ignore[arg-type]
        with pytest.raises(ErroValidacaoConfiguracao):
            repo.salvar_modo_tema("sepia")  # type: ignore[arg-type]


class TestResolucaoPaletaELimiarGamificacao:
    """Valida resolver_paleta e avaliar_orcamento_atual com limiar configuravel."""

    @pytest.mark.parametrize(
        ("modo", "sistema_escuro", "espera_escuro"),
        [
            (ModoTema.SISTEMA, True, True),
            (ModoTema.SISTEMA, False, False),
            (ModoTema.ESCURO, True, True),
            (ModoTema.ESCURO, False, True),
            (ModoTema.CLARO, True, False),
            (ModoTema.CLARO, False, False),
        ],
    )
    def test_resolver_paleta_todas_combinacoes(
        self,
        modo: ModoTema,
        sistema_escuro: bool,
        espera_escuro: bool,
    ) -> None:
        """Testa todas as combinacoes de ModoTema x brilho do sistema."""
        paleta = resolver_paleta(modo, sistema_escuro=sistema_escuro)
        assert paleta == (PALETA_ESCURA if espera_escuro else PALETA_CLARA)
        assert paleta.eh_escuro is espera_escuro

    def test_resolver_theme_mode_e_adaptar_cor_status(self) -> None:
        """Verifica mapeamento para ThemeMode e contraste AA na paleta clara."""
        assert resolver_theme_mode(ModoTema.SISTEMA) == ft.ThemeMode.SYSTEM
        assert resolver_theme_mode(ModoTema.ESCURO) == ft.ThemeMode.DARK
        assert resolver_theme_mode(ModoTema.CLARO) == ft.ThemeMode.LIGHT

        assert adaptar_cor_status("#00E676", PALETA_ESCURA) == "#00E676"
        assert adaptar_cor_status("#00E676", PALETA_CLARA) == PALETA_CLARA.status_economia
        assert adaptar_cor_status("#FFB300", PALETA_CLARA) == PALETA_CLARA.status_alerta
        assert adaptar_cor_status("#FF2E63", PALETA_CLARA) == PALETA_CLARA.status_limite

    def test_avaliar_orcamento_atual_respeita_limiar_customizado(self) -> None:
        """Verifica que limiares de 70% e 90% alteram a fronteira de ATENCAO."""
        # 72% consumido: SEGURO no padrao (80%), mas ATENCAO com limiar de 70%
        assert (
            avaliar_orcamento_atual(7200, 10000).nivel
            == NivelAlertaOrcamento.SEGURO
        )
        assert (
            avaliar_orcamento_atual(
                7200,
                10000,
                limiar_alerta=Decimal("0.70"),
            ).nivel
            == NivelAlertaOrcamento.ATENCAO
        )

        # 85% consumido: ATENCAO no padrao (80%), mas SEGURO com limiar de 90%
        assert (
            avaliar_orcamento_atual(8500, 10000).nivel
            == NivelAlertaOrcamento.ATENCAO
        )
        assert (
            avaliar_orcamento_atual(
                8500,
                10000,
                limiar_alerta=Decimal("0.90"),
            ).nivel
            == NivelAlertaOrcamento.SEGURO
        )

        for limiar_sug in LIMIARES_ALERTA_SUGERIDOS:
            status = avaliar_orcamento_atual(5000, 10000, limiar_alerta=limiar_sug)
            assert status.nivel in (
                NivelAlertaOrcamento.SEGURO,
                NivelAlertaOrcamento.ATENCAO,
            )

        with pytest.raises(ErroGamificacao):
            avaliar_orcamento_atual(5000, 10000, limiar_alerta=0.75)  # type: ignore[arg-type]
        with pytest.raises(ErroGamificacao):
            avaliar_orcamento_atual(5000, 10000, limiar_alerta=Decimal("1.00"))


class TestDesacoplamentoAST:
    """Garante via AST que modelos e repositorios de config nao importam flet."""

    @pytest.mark.parametrize(
        "caminho_relativo",
        [
            Path("models/configuracao.py"),
            Path("repositories/config_repository.py"),
        ],
    )
    def test_nao_importa_flet(self, caminho_relativo: Path) -> None:
        """Inspeciona AST garantindo zero dependencia de flet na camada base."""
        raiz = Path(__file__).resolve().parent.parent
        arvore = ast.parse(
            (raiz / caminho_relativo).read_text(encoding="utf-8"),
            filename=str(caminho_relativo),
        )
        for node in ast.walk(arvore):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("flet")
            elif isinstance(node, ast.ImportFrom):
                modulo = node.module or ""
                assert not modulo.startswith("flet")


class TestSmokeTemasViewsEMain:
    """Smoke tests instanciando temas, modais, views e troca ao vivo em main.py."""

    def test_temas_views_e_modais_em_escuro_e_claro(self, tmp_path: Path) -> None:
        """Instancia views e modais sob PALETA_ESCURA e PALETA_CLARA sem warnings."""
        banco = tmp_path / "smoke_temas.db"
        compra_repo = CompraRepository(banco)
        lista_repo = ListaRepository(banco)
        sessao = compra_repo.obter_ou_criar_sessao_ativa()
        assert sessao.id is not None
        compra_repo.atualizar_limite_sessao(sessao.id, 10000)
        compra_repo.adicionar_item(
            sessao.id,
            ItemCompra(
                id=None,
                sessao_id=sessao.id,
                nome="Café Torrado",
                preco_unitario_centavos=2000,
                quantidade=2,
                tipo_promocao=TipoPromocao.DESCONTO_PERCENTUAL,
                parametro_promocao="10",
            ),
        )
        lista_repo.adicionar_item("Pão Integral", "1 pacote")

        for paleta in (PALETA_ESCURA, PALETA_CLARA):
            definir_paleta_ativa(paleta)
            assert obter_paleta_ativa() == paleta

            tema = obter_tema_flet(paleta)
            assert tema.scaffold_bgcolor == paleta.bg_principal
            assert obter_decoracao_card()["bgcolor"] == paleta.superficie_card
            bordas = obter_borda_campo_texto()
            assert isinstance(bordas[ft.ControlState.DEFAULT], ft.OutlineInputBorder)

            view_carrinho = CarrinhoView(repository=compra_repo)
            view_lista = ListaView(
                lista_repository=lista_repo,
                compra_repository=compra_repo,
            )
            view_dashboard = DashboardView(repository=compra_repo)
            assert view_carrinho._topo.bgcolor == paleta.bg_principal
            assert view_lista._cabecalho.bgcolor == paleta.bg_principal
            assert view_dashboard._cabecalho.bgcolor == paleta.bg_principal

            sheet_cfg = criar_bottom_sheet_configuracoes(
                preferencias_atuais=PreferenciasApp(),
                on_alterar_tema=lambda _m: None,
                on_alterar_limiar=lambda _l: None,
                on_fechar=lambda: None,
            )
            assert sheet_cfg.bgcolor == paleta.superficie_card

            assert criar_bottom_sheet_comparador(lambda: None).bgcolor == paleta.superficie_card
            assert (
                criar_bottom_sheet_item(
                    on_salvar=lambda _i: None,
                    on_cancelar=lambda: None,
                ).bgcolor
                == paleta.superficie_card
            )

            sessao_atual = compra_repo.obter_ou_criar_sessao_ativa()
            itens_atuais = compra_repo.listar_itens_sessao(sessao_atual.id or 1)
            status_atual = avaliar_orcamento_atual(
                sessao_atual.total_gasto_centavos,
                sessao_atual.limite_centavos,
            )
            dlg_fechamento = criar_dialogo_fechamento(
                sessao=sessao_atual,
                itens=itens_atuais,
                status_orcamento=status_atual,
                on_confirmar=lambda _s, _e=None: None,
                on_cancelar=lambda: None,
                estabelecimentos_sugeridos=["Atacadão"],
            )
            assert dlg_fechamento.bgcolor == paleta.superficie_card

            from services.gamificacao import gerar_feedback_compra

            fb = gerar_feedback_compra(sessao_atual)
            assert (
                criar_dialogo_feedback_gamificacao(fb, lambda: None, sessao_atual, itens_atuais).bgcolor
                == paleta.superficie_card
            )
            assert (
                criar_dialogo_detalhe_compra(sessao_atual, itens_atuais, fb, lambda: None).bgcolor
                == paleta.superficie_card
            )

    def test_troca_ao_vivo_em_main_e_mudanca_brilho_sistema(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Valida troca de tema e limiar ao vivo em main.py e reacao ao brilho do SO."""
        banco = tmp_path / "main_tema_vivo.db"
        monkeypatch.setattr(app_main, "inicializar_banco", lambda: None)
        monkeypatch.setattr(
            app_main,
            "CompraRepository",
            lambda: CompraRepository(banco),
        )

        # Configura gasto de 75% do limite no banco para testar mudanca de limiar ao vivo
        repo_prep = CompraRepository(banco)
        sessao = repo_prep.obter_ou_criar_sessao_ativa()
        assert sessao.id is not None
        repo_prep.atualizar_limite_sessao(sessao.id, 10000)
        repo_prep.adicionar_item(
            sessao.id,
            ItemCompra(
                id=None,
                sessao_id=sessao.id,
                nome="Azeite",
                preco_unitario_centavos=7500,
                quantidade=1,
            ),
        )

        pagina = _PaginaFalsaTema(brilho_inicial=ft.Brightness.DARK)
        app_main.main(pagina)  # type: ignore[arg-type]

        area_segura = pagina.controles_adicionados[0]
        assert isinstance(area_segura, ft.SafeArea)
        area_conteudo = area_segura.content
        assert isinstance(area_conteudo, ft.Container)
        area_conteudo.content.pular()  # type: ignore[union-attr]

        view_carrinho = area_conteudo.content
        assert isinstance(view_carrinho, CarrinhoView)
        assert pagina.bgcolor == PALETA_ESCURA.bg_principal
        assert view_carrinho._status_orcamento.nivel == NivelAlertaOrcamento.SEGURO

        # Simula SO mudando para modo CLARO enquanto ModoTema == SISTEMA
        pagina.platform_brightness = ft.Brightness.LIGHT
        assert callable(pagina.on_platform_brightness_change)
        pagina.on_platform_brightness_change(None)
        assert pagina.bgcolor == PALETA_CLARA.bg_principal
        assert pagina.theme_mode == ft.ThemeMode.LIGHT
        assert pagina.navigation_bar is not None
        assert pagina.navigation_bar.bgcolor == PALETA_CLARA.superficie_card

        # Abre modal de configuracoes pelo botao do cabecalho da CarrinhoView
        view_carrinho._ao_clicar_configuracoes(None)  # type: ignore[arg-type]
        assert len(pagina.dialogos_abertos) == 1
        sheet = pagina.dialogos_abertos[-1]
        assert isinstance(sheet, ft.BottomSheet)

        # Encontra pill de tema ESCURO e pill de limiar 0.70 e aciona cliques
        controles_coluna = sheet.content.content.controls  # type: ignore[union-attr]
        linha_tema = controles_coluna[2]
        pill_escuro = next(
            c for c in linha_tema.controls if c.data == "tema_escuro"
        )
        pill_escuro.on_click(None)
        assert pagina.bgcolor == PALETA_ESCURA.bg_principal
        assert pagina.theme_mode == ft.ThemeMode.DARK

        linha_limiares = controles_coluna[5]
        pill_70 = next(
            c for c in linha_limiares.controls if c.data == "limiar_0.70"
        )
        pill_70.on_click(None)
        assert view_carrinho._status_orcamento.nivel == NivelAlertaOrcamento.ATENCAO

        # Verifica persistencia no SQLite
        prefs_salvas = ConfigRepository(banco).obter_preferencias()
        assert prefs_salvas.modo_tema == ModoTema.ESCURO
        assert prefs_salvas.limiar_alerta_orcamento == Decimal("0.70")
