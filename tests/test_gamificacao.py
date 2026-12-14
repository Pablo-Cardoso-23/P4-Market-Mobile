"""Testes unitarios para o motor de gamificacao e metricas analiticas."""

from __future__ import annotations

import ast
from decimal import Decimal

import pytest

from core import config
from models.sessao import SessaoCompra, StatusSessao
from services.gamificacao import (
    CategoriaFeedback,
    ErroGamificacao,
    NivelAlertaOrcamento,
    avaliar_orcamento_atual,
    calcular_metricas_dashboard,
    formatar_percentual_pt_br,
    gerar_feedback_compra,
)


def _criar_sessao(
    sessao_id: int,
    gasto: int,
    economizado: int = 0,
    limite: int | None = None,
    data_inicio: str = "2026-12-10T10:00:00+00:00",
    data_fim: str | None = "2026-12-10T11:00:00+00:00",
) -> SessaoCompra:
    """Fabrica auxiliar para instanciar SessaoCompra em testes."""
    return SessaoCompra(
        id=sessao_id,
        data_inicio=data_inicio,
        data_fim=data_fim,
        limite_centavos=limite,
        total_gasto_centavos=gasto,
        total_economizado_centavos=economizado,
        status=StatusSessao.SALVA,
    )


class TestAvaliacaoOrcamentoAtual:
    """Valida todas as fronteiras exatas de consumo do orcamento."""

    def test_sem_limite_definido(self) -> None:
        """Classifica corretamente quando limite_centavos e None."""
        status = avaliar_orcamento_atual(
            total_gasto_centavos=12550,
            limite_centavos=None,
        )
        assert status.nivel == NivelAlertaOrcamento.SEM_LIMITE
        assert status.percentual_consumido is None
        assert status.progresso_barra == Decimal("0.0000")
        assert status.valor_restante_centavos is None
        assert status.valor_excedente_centavos == 0
        assert status.cor_hex == config.ROXO_NEON
        assert "R$ 125,50" in status.mensagem_curta

    @pytest.mark.parametrize(
        (
            "gasto",
            "limite",
            "nivel_esp",
            "percentual_esp",
            "progresso_esp",
            "restante_esp",
            "excedente_esp",
            "cor_esp",
        ),
        [
            # 0%
            (
                0,
                10000,
                NivelAlertaOrcamento.SEGURO,
                Decimal("0.00"),
                Decimal("0.0000"),
                10000,
                0,
                config.STATUS_ECONOMIA,
            ),
            # 79.99% (fronteira superior de SEGURO)
            (
                7999,
                10000,
                NivelAlertaOrcamento.SEGURO,
                Decimal("79.99"),
                Decimal("0.7999"),
                2001,
                0,
                config.STATUS_ECONOMIA,
            ),
            # 80.00% (fronteira inferior de ATENCAO)
            (
                8000,
                10000,
                NivelAlertaOrcamento.ATENCAO,
                Decimal("80.00"),
                Decimal("0.8000"),
                2000,
                0,
                config.STATUS_ALERTA,
            ),
            # 99.99% (fronteira superior de ATENCAO)
            (
                9999,
                10000,
                NivelAlertaOrcamento.ATENCAO,
                Decimal("99.99"),
                Decimal("0.9999"),
                1,
                0,
                config.STATUS_ALERTA,
            ),
            # 100.00% (ATINGIDO exato)
            (
                10000,
                10000,
                NivelAlertaOrcamento.ATINGIDO,
                Decimal("100.00"),
                Decimal("1.0000"),
                0,
                0,
                config.STATUS_LIMITE,
            ),
            # 100.01% (EXCEDIDO, progresso_barra travado em 1)
            (
                10001,
                10000,
                NivelAlertaOrcamento.EXCEDIDO,
                Decimal("100.01"),
                Decimal("1.0000"),
                0,
                1,
                config.STATUS_LIMITE,
            ),
        ],
    )
    def test_fronteiras_exatas_orcamento(
        self,
        gasto: int,
        limite: int,
        nivel_esp: NivelAlertaOrcamento,
        percentual_esp: Decimal,
        progresso_esp: Decimal,
        restante_esp: int,
        excedente_esp: int,
        cor_esp: str,
    ) -> None:
        """Verifica classificacao exata em 0%, 79.99%, 80%, 99.99%, 100% e 100.01%."""
        status = avaliar_orcamento_atual(gasto, limite)
        assert status.nivel == nivel_esp
        assert status.percentual_consumido == percentual_esp
        assert status.progresso_barra == progresso_esp
        assert Decimal("0") <= status.progresso_barra <= Decimal("1")
        assert status.valor_restante_centavos == restante_esp
        assert status.valor_excedente_centavos == excedente_esp
        assert status.cor_hex == cor_esp

    def test_formatacao_percentual_pt_br_e_acentuacao_orcamento(self) -> None:
        """Garante virgula decimal PT-BR e acentuacao correta em mensagens."""
        assert formatar_percentual_pt_br(Decimal("53.63")) == "53,63%"
        status_seguro = avaliar_orcamento_atual(5363, 10000)
        assert "Orçamento seguro (53,63%)" in status_seguro.mensagem_curta

        status_atencao = avaliar_orcamento_atual(8550, 10000)
        assert "Atenção: 85,50%" in status_atencao.mensagem_curta

        status_excedido = avaliar_orcamento_atual(11234, 10000)
        assert "Orçamento excedido" in status_excedido.mensagem_curta
        assert "(112,34%)" in status_excedido.mensagem_curta

    def test_rejeita_entradas_invalidas_e_float(self) -> None:
        """Rejeita valores negativos, float e bool em avaliar_orcamento_atual."""
        with pytest.raises(ErroGamificacao):
            avaliar_orcamento_atual(-1, 10000)
        with pytest.raises(ErroGamificacao):
            avaliar_orcamento_atual(100.5, 10000)  # type: ignore[arg-type]
        with pytest.raises(ErroGamificacao):
            avaliar_orcamento_atual(1000, -500)
        with pytest.raises(ErroGamificacao):
            avaliar_orcamento_atual(True, 10000)  # type: ignore[arg-type]


class TestFeedbackGamificacao:
    """Valida todas as categorias e mensagens personalizadas de feedback."""

    def test_economia_destaque_abaixo_de_85_por_cento(self) -> None:
        """Gera ECONOMIA_DESTAQUE quando gasto e menor que 85% do limite."""
        sessao = _criar_sessao(
            sessao_id=1,
            gasto=8499,
            economizado=1250,
            limite=10000,
        )
        feedback = gerar_feedback_compra(sessao)

        assert feedback.categoria == CategoriaFeedback.ECONOMIA_DESTAQUE
        assert feedback.icone_chave == "trophy"
        assert feedback.cor_hex == config.STATUS_ECONOMIA
        assert "R$ 84,99" in feedback.mensagem
        assert "R$ 15,01" in feedback.mensagem
        assert "R$ 12,50" in feedback.mensagem

    @pytest.mark.parametrize("gasto_meta", [8500, 9500, 10000])
    def test_dentro_da_meta_entre_85_e_100_por_cento(self, gasto_meta: int) -> None:
        """Gera DENTRO_DA_META no intervalo fechado [85%, 100%] do limite."""
        sessao = _criar_sessao(
            sessao_id=2,
            gasto=gasto_meta,
            economizado=500,
            limite=10000,
        )
        feedback = gerar_feedback_compra(sessao)

        assert feedback.categoria == CategoriaFeedback.DENTRO_DA_META
        assert feedback.icone_chave == "verified"
        assert feedback.cor_hex == config.ROXO_NEON
        assert "R$ 100,00" in feedback.mensagem
        assert "R$ 5,00" in feedback.mensagem

    def test_acima_do_limite_com_economia_em_promocoes(self) -> None:
        """Informa excedente e quanto as promocoes amortizaram quando acima de 100%."""
        sessao = _criar_sessao(
            sessao_id=3,
            gasto=11540,
            economizado=2310,
            limite=10000,
        )
        feedback = gerar_feedback_compra(sessao)

        assert feedback.categoria == CategoriaFeedback.ACIMA_DO_LIMITE
        assert feedback.icone_chave == "trending_up"
        assert feedback.cor_hex == config.STATUS_LIMITE
        assert "R$ 15,40" in feedback.mensagem
        assert "R$ 23,10" in feedback.mensagem

    def test_sem_limite_sem_historico_anterior(self) -> None:
        """Gera resumo sem limite quando nao ha media historica anterior."""
        sessao = _criar_sessao(
            sessao_id=4,
            gasto=14200,
            economizado=1800,
            limite=None,
        )
        feedback = gerar_feedback_compra(sessao, media_gasto_anterior_centavos=None)

        assert feedback.categoria == CategoriaFeedback.SEM_LIMITE_DEFINIDO
        assert feedback.icone_chave == "insights"
        assert feedback.cor_hex == config.ROXO_NEON
        assert "R$ 142,00" in feedback.mensagem
        assert "R$ 18,00" in feedback.mensagem
        assert "limite" in feedback.mensagem.lower()

    def test_sem_limite_com_historico_anterior_abaixo_e_acima_da_media(self) -> None:
        """Compara gasto atual com media anterior quando sessao nao tem limite."""
        sessao_menor = _criar_sessao(sessao_id=5, gasto=8000, limite=None)
        fb_menor = gerar_feedback_compra(
            sessao_menor, media_gasto_anterior_centavos=10000
        )
        assert fb_menor.categoria == CategoriaFeedback.SEM_LIMITE_DEFINIDO
        assert "R$ 20,00" in fb_menor.mensagem
        assert "a menos" in fb_menor.mensagem

        sessao_maior = _criar_sessao(sessao_id=6, gasto=12500, limite=None)
        fb_maior = gerar_feedback_compra(
            sessao_maior, media_gasto_anterior_centavos=10000
        )
        assert "R$ 25,00" in fb_maior.mensagem
        assert "acima" in fb_maior.mensagem

        sessao_igual = _criar_sessao(sessao_id=7, gasto=10000, limite=None)
        fb_igual = gerar_feedback_compra(
            sessao_igual, media_gasto_anterior_centavos=10000
        )
        assert "manteve exatamente" in fb_igual.mensagem


class TestMetricasDashboard:
    """Valida agregacoes analiticas do historico de compras."""

    def test_lista_vazia(self) -> None:
        """Retorna metricas zeradas e nulas seguras para historico vazio."""
        metricas = calcular_metricas_dashboard([])
        assert metricas.total_compras_salvas == 0
        assert metricas.total_gasto_centavos == 0
        assert metricas.total_economizado_centavos == 0
        assert metricas.ticket_medio_centavos == 0
        assert metricas.taxa_adesao_orcamento is None
        assert metricas.ultima_compra is None

    def test_apenas_sessoes_sem_limite(self) -> None:
        """Mantem taxa_adesao_orcamento como None se nenhuma sessao tiver limite."""
        s1 = _criar_sessao(
            sessao_id=1,
            gasto=10000,
            economizado=1000,
            limite=None,
            data_fim="2026-12-08T12:00:00+00:00",
        )
        s2 = _criar_sessao(
            sessao_id=2,
            gasto=10001,
            economizado=500,
            limite=None,
            data_fim="2026-12-09T12:00:00+00:00",
        )
        metricas = calcular_metricas_dashboard([s1, s2])

        assert metricas.total_compras_salvas == 2
        assert metricas.total_gasto_centavos == 20001
        assert metricas.total_economizado_centavos == 1500
        # 20001 / 2 = 10000.5 -> ROUND_HALF_UP = 10001
        assert metricas.ticket_medio_centavos == 10001
        assert metricas.taxa_adesao_orcamento is None
        assert metricas.ultima_compra == s2

    def test_mix_sessoes_dentro_fora_e_sem_limite(self) -> None:
        """Calcula taxa de adesao apenas sobre sessoes com limite definido."""
        s1 = _criar_sessao(
            sessao_id=1,
            gasto=9000,
            economizado=1000,
            limite=10000,  # dentro
            data_fim="2026-12-07T18:00:00+00:00",
        )
        s2 = _criar_sessao(
            sessao_id=2,
            gasto=10000,
            economizado=500,
            limite=10000,  # dentro (100% exato)
            data_fim="2026-12-08T18:00:00+00:00",
        )
        s3 = _criar_sessao(
            sessao_id=3,
            gasto=12000,
            economizado=800,
            limite=10000,  # fora
            data_fim="2026-12-10T18:00:00+00:00",
        )
        s4 = _criar_sessao(
            sessao_id=4,
            gasto=5000,
            economizado=200,
            limite=None,  # ignorada na taxa de adesao
            data_fim="2026-12-09T18:00:00+00:00",
        )

        metricas = calcular_metricas_dashboard([s1, s2, s3, s4])

        assert metricas.total_compras_salvas == 4
        assert metricas.total_gasto_centavos == 36000
        assert metricas.total_economizado_centavos == 2500
        assert metricas.ticket_medio_centavos == 9000
        # 2 dentro de 3 com limite = 66.6666...% -> 66.67%
        assert metricas.taxa_adesao_orcamento == Decimal("66.67")
        assert metricas.ultima_compra == s3


class TestDesacoplamentoGamificacao:
    """Garante que services/gamificacao.py nao possui qualquer acoplamento ao Flet."""

    def test_gamificacao_nao_importa_flet(self) -> None:
        """Inspeciona AST de services/gamificacao.py para proibir importacao de flet."""
        caminho = config.DIRETORIO_RAIZ / "services" / "gamificacao.py"
        arvore = ast.parse(caminho.read_text(encoding="utf-8"), filename=str(caminho))

        for no in ast.walk(arvore):
            if isinstance(no, ast.Import):
                for alias in no.names:
                    assert not alias.name.startswith("flet")
            elif isinstance(no, ast.ImportFrom) and no.module:
                assert not no.module.startswith("flet")
