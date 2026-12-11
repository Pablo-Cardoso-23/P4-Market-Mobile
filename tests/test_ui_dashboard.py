"""Testes unitarios e smoke tests para o Dashboard Analitico e grafico nativo."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import flet as ft
import pytest

import main as app_main
from models.item import ItemCompra, TipoPromocao
from models.sessao import SessaoCompra, StatusSessao
from repositories.compra_repository import CompraRepository
from ui.components.grafico_orcamento import (
    ALTURA_MAXIMA_BARRAS_PX,
    MAXIMO_COMPRAS_GRAFICO,
    GraficoOrcamento,
    calcular_alturas_grafico,
    formatar_data_curta_br,
)
from ui.components.modal_detalhe_compra import formatar_data_hora_br
from ui.views.dashboard_view import DashboardView, filtrar_sessoes_por_periodo


def _criar_sessao_salva(
    sessao_id: int,
    data_fim: datetime,
    gasto: int,
    economizado: int = 0,
    limite: int | None = None,
) -> SessaoCompra:
    """Fabrica auxiliar para criar sessoes salvas com datas controladas."""
    inicio = data_fim - timedelta(minutes=30)
    return SessaoCompra(
        id=sessao_id,
        data_inicio=inicio.isoformat(),
        data_fim=data_fim.isoformat(),
        limite_centavos=limite,
        total_gasto_centavos=gasto,
        total_economizado_centavos=economizado,
        status=StatusSessao.SALVA,
    )


class TestFiltroPeriodoDashboard:
    """Valida a funcao pura filtrar_sessoes_por_periodo em todas as janelas."""

    def test_lista_vazia_retorna_vazio(self) -> None:
        """Retorna lista vazia sem erros para qualquer periodo."""
        ref = datetime(2026, 12, 10, 16, 0, tzinfo=timezone.utc)
        assert filtrar_sessoes_por_periodo([], dias=7, referencia=ref) == []
        assert filtrar_sessoes_por_periodo([], dias=30, referencia=ref) == []
        assert filtrar_sessoes_por_periodo([], dias=None, referencia=ref) == []

    def test_fronteiras_7_dias_30_dias_e_tudo(self) -> None:
        """Inclui fronteira exata e exclui registros anteriores ao limite."""
        ref = datetime(2026, 12, 10, 16, 0, tzinfo=timezone.utc)

        s_hoje = _criar_sessao_salva(1, ref - timedelta(hours=2), 5000)
        s_exato_7d = _criar_sessao_salva(2, ref - timedelta(days=7), 6000)
        s_fora_7d = _criar_sessao_salva(
            3, ref - timedelta(days=7, seconds=1), 7000
        )
        s_exato_30d = _criar_sessao_salva(4, ref - timedelta(days=30), 8000)
        s_fora_30d = _criar_sessao_salva(
            5, ref - timedelta(days=30, seconds=1), 9000
        )

        todas = [s_hoje, s_exato_7d, s_fora_7d, s_exato_30d, s_fora_30d]

        em_7d = filtrar_sessoes_por_periodo(todas, dias=7, referencia=ref)
        assert [s.id for s in em_7d] == [1, 2]

        em_30d = filtrar_sessoes_por_periodo(todas, dias=30, referencia=ref)
        assert [s.id for s in em_30d] == [1, 2, 3, 4]

        tudo = filtrar_sessoes_por_periodo(todas, dias=None, referencia=ref)
        assert [s.id for s in tudo] == [1, 2, 3, 4, 5]

    @pytest.mark.parametrize("dias_invalido", [0, -7, True, False])
    def test_rejeita_dias_invalidos(self, dias_invalido: object) -> None:
        """Lanca ValueError para periodos nao positivos ou booleanos."""
        with pytest.raises(ValueError):
            filtrar_sessoes_por_periodo([], dias=dias_invalido)  # type: ignore[arg-type]


class TestGraficoOrcamento:
    """Valida calculo proporcional em Decimal e renderizacao nativa do grafico."""

    def test_grafico_vazio(self) -> None:
        """Instancia GraficoOrcamento em estado vazio sem warnings."""
        assert calcular_alturas_grafico([]) == []
        grafico = GraficoOrcamento([])
        assert isinstance(grafico, ft.Container)

    def test_seleciona_ultimas_6_em_ordem_cronologica_e_calcula_alturas(
        self,
    ) -> None:
        """Limita a 6 compras mais recentes e calcula alturas proporcionais em Decimal."""
        base = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
        sessoes = [
            _criar_sessao_salva(
                sessao_id=i,
                data_fim=base + timedelta(days=i),
                gasto=i * 1000,
                limite=10000 if i % 2 == 0 else None,
            )
            for i in range(1, 9)
        ]

        barras = calcular_alturas_grafico(sessoes)
        assert len(barras) == MAXIMO_COMPRAS_GRAFICO
        # Ultimas 6 sessoes sao IDs 3..8 em ordem cronologica crescente
        assert [b[0].id for b in barras] == [3, 4, 5, 6, 7, 8]

        # Maior valor e limite=10000 -> barra de 10000 deve ter altura maxima
        sessao_8, alt_realizado_8, alt_orcado_8 = barras[-1]
        assert sessao_8.id == 8
        assert alt_orcado_8 == ALTURA_MAXIMA_BARRAS_PX
        # 8000 / 10000 * 120 = 96 px
        assert alt_realizado_8 == 96

        # Sessao impar (id=3) nao tem limite -> altura orcado None
        assert barras[0][2] is None

        grafico = GraficoOrcamento(sessoes)
        assert isinstance(grafico, ft.Container)
        grafico.atualizar(sessoes[:2], atualizar_tela=False)

    def test_formatadores_data_pt_br(self) -> None:
        """Formata timestamps ISO-8601 para rotulos DD/MM e DD/MM/YYYY HH:MM."""
        iso = "2026-12-10T15:45:00+00:00"
        assert formatar_data_curta_br(iso) == "10/12"
        assert formatar_data_hora_br(iso) == "10/12/2026 15:45"


class TestDashboardViewEIntegracaoMain:
    """Smoke tests do DashboardView, modal de detalhes e integracao reativa em main.py."""

    def test_dashboard_vazio_e_populado_com_detalhes(self, tmp_path: Path) -> None:
        """Valida estado vazio, populado com faixas variadas e modal de detalhes."""
        repo = CompraRepository(tmp_path / "dashboard_test.db")
        dashboard = DashboardView(repository=repo)
        assert isinstance(dashboard, ft.Column)
        assert len(dashboard.sessoes_filtradas) == 0

        # Compra 1: Dentro da meta (< 80%) com promocao
        s1 = repo.obter_ou_criar_sessao_ativa()
        assert s1.id is not None
        repo.atualizar_limite_sessao(s1.id, 10000)
        repo.adicionar_item(
            s1.id,
            ItemCompra(
                nome="Leite Integral",
                preco_unitario_centavos=500,
                quantidade=5,
                tipo_promocao=TipoPromocao.LEVE_X_PAGUE_Y,
                parametro_promocao="3:2",
            ),
        )
        repo.finalizar_sessao(s1.id, salvar_no_historico=True)

        # Compra 2: Excedido (> 100%)
        s2 = repo.obter_ou_criar_sessao_ativa()
        assert s2.id is not None
        repo.atualizar_limite_sessao(s2.id, 5000)
        repo.adicionar_item(
            s2.id,
            ItemCompra(
                nome="Cafe Especial",
                preco_unitario_centavos=3500,
                quantidade=2,
            ),
        )
        repo.finalizar_sessao(s2.id, salvar_no_historico=True)

        # Compra 3: Sem limite definido
        s3 = repo.obter_ou_criar_sessao_ativa()
        assert s3.id is not None
        repo.adicionar_item(
            s3.id,
            ItemCompra(
                nome="Arroz 5kg",
                preco_unitario_centavos=2800,
                quantidade=1,
            ),
        )
        repo.finalizar_sessao(s3.id, salvar_no_historico=True)

        dashboard.recarregar(atualizar_tela=False)
        assert len(dashboard.sessoes_filtradas) == 3

        # Alterna filtros de periodo sem erro
        dashboard.selecionar_periodo(7, atualizar_tela=False)
        assert dashboard.periodo_dias == 7
        assert len(dashboard.sessoes_filtradas) == 3

        dashboard.selecionar_periodo(30, atualizar_tela=False)
        assert dashboard.periodo_dias == 30

        dashboard.selecionar_periodo(None, atualizar_tela=False)
        assert dashboard.periodo_dias is None

        # Constroi modal somente leitura com itens reais do SQLite
        dialogo_detalhe = dashboard.construir_dialogo_detalhe(
            dashboard.sessoes_filtradas[0]
        )
        assert isinstance(dialogo_detalhe, ft.AlertDialog)

    def test_integracao_reativa_carrinho_para_dashboard_via_main(
        self,
        tmp_path: Path,
    ) -> None:
        """Verifica que salvar uma compra no CarrinhoView atualiza o DashboardView."""
        repo = CompraRepository(tmp_path / "integracao_main.db")
        carrinho, dashboard = app_main.criar_views_principais(repo)

        assert len(dashboard.sessoes_filtradas) == 0
        assert carrinho.sessao_ativa.id is not None

        repo.adicionar_item(
            carrinho.sessao_ativa.id,
            ItemCompra(
                nome="Azeite Extra Virgem",
                preco_unitario_centavos=4200,
                quantidade=1,
                tipo_promocao=TipoPromocao.DESCONTO_PERCENTUAL,
                parametro_promocao="10",
            ),
        )
        carrinho.recarregar_estado(atualizar_tela=False)
        carrinho._processar_fechamento(salvar_no_historico=True)

        # Dashboard deve ter sido recarregado automaticamente pelo on_compra_salva
        assert len(dashboard.sessoes_filtradas) == 1
        assert dashboard.sessoes_filtradas[0].total_gasto_centavos == 3780
        assert dashboard.sessoes_filtradas[0].total_economizado_centavos == 420
