"""Testes unitarios do servico de exportacao e smoke tests na camada UI."""

from __future__ import annotations

import ast
import csv
from datetime import datetime, timezone
from pathlib import Path

import flet as ft
import pytest

from core import config
from models.item import ItemCompra, TipoPromocao
from models.sessao import SessaoCompra, StatusSessao
from repositories.compra_repository import CompraRepository
from services.exportacao import (
    gerar_csv_historico,
    gerar_resumo_texto_compra,
    salvar_backup_csv,
    sanitizar_celula_csv,
)
from services.gamificacao import gerar_feedback_compra
from ui.components.modal_detalhe_compra import criar_dialogo_detalhe_compra
from ui.components.modal_fechamento import criar_dialogo_feedback_gamificacao
from ui.views.dashboard_view import DashboardView


def _coletar_controles(raiz: ft.Control) -> list[ft.Control]:
    """Percorre recursivamente uma arvore Flet para inspecao em testes."""
    acumulados: list[ft.Control] = [raiz]
    conteudo = getattr(raiz, "content", None)
    if isinstance(conteudo, ft.Control):
        acumulados.extend(_coletar_controles(conteudo))
    for atributo in ("controls", "actions"):
        lista = getattr(raiz, atributo, None)
        if isinstance(lista, list):
            for filho in lista:
                if isinstance(filho, ft.Control):
                    acumulados.extend(_coletar_controles(filho))
    return acumulados


class TestResumoTextualExportacao:
    """Valida geracao de resumo textual para compartilhamento."""

    def test_resumo_com_promocoes_e_limite(self) -> None:
        """Inclui titulo, data PT-BR, lista numerada, promocao, economia e limite."""
        sessao = SessaoCompra(
            id=1,
            data_inicio="2026-12-11T14:00:00+00:00",
            data_fim="2026-12-11T14:35:00+00:00",
            limite_centavos=10000,
            total_gasto_centavos=6500,
            total_economizado_centavos=1000,
            status=StatusSessao.SALVA,
        )
        itens = [
            ItemCompra(
                id=1,
                sessao_id=1,
                nome="Arroz 5kg",
                preco_unitario_centavos=2500,
                quantidade=2,
                tipo_promocao=TipoPromocao.DESCONTO_PERCENTUAL,
                parametro_promocao="10",
                subtotal_centavos=4500,
                economia_centavos=500,
            ),
            ItemCompra(
                id=2,
                sessao_id=1,
                nome="Leite Integral",
                preco_unitario_centavos=500,
                quantidade=5,
                tipo_promocao=TipoPromocao.LEVE_X_PAGUE_Y,
                parametro_promocao="3:2",
                subtotal_centavos=2000,
                economia_centavos=500,
            ),
        ]

        resumo = gerar_resumo_texto_compra(sessao, itens)

        assert "*P4 Market - Resumo da Compra*" in resumo
        assert "Data: 11/12/2026 14:35" in resumo
        assert "1. Arroz 5kg - 2x R$ 25,00 = R$ 45,00" in resumo
        assert "10% de desconto, economia de R$ 5,00" in resumo
        assert "2. Leite Integral - 5x R$ 5,00 = R$ 20,00" in resumo
        assert "Leve 3 Pague 2, economia de R$ 5,00" in resumo
        assert "*Total Gasto:* R$ 65,00" in resumo
        assert "*Economia em Promoções:* R$ 10,00" in resumo
        assert "*Limite Definido:* R$ 100,00" in resumo

    def test_resumo_sem_promocoes_e_sem_limite(self) -> None:
        """Omite linha de limite e detalhes promocionais quando ausentes."""
        sessao = SessaoCompra(
            id=2,
            data_inicio="2026-12-11T10:15:00+00:00",
            data_fim="2026-12-11T10:30:00+00:00",
            limite_centavos=None,
            total_gasto_centavos=1890,
            total_economizado_centavos=0,
            status=StatusSessao.SALVA,
        )
        itens = [
            ItemCompra(
                id=3,
                sessao_id=2,
                nome="Cafe 500g",
                preco_unitario_centavos=1890,
                quantidade=1,
                subtotal_centavos=1890,
                economia_centavos=0,
            )
        ]

        resumo = gerar_resumo_texto_compra(sessao, itens)
        assert "1. Cafe 500g - 1x R$ 18,90 = R$ 18,90" in resumo
        assert "economia de" not in resumo
        assert "*Total Gasto:* R$ 18,90" in resumo
        assert "*Economia em Promoções:* R$ 0,00" in resumo
        assert "*Limite Definido:*" not in resumo


class TestCsvSegurancaEBackup:
    """Valida sanitizacao anti-injecao, delimitador ';' e gravacao UTF-8 BOM."""

    @pytest.mark.parametrize(
        ("entrada", "esperado"),
        [
            ("=SUM(A1:A2)", "'=SUM(A1:A2)"),
            ("+cmd|' /C calc'!A0", "'+cmd|' /C calc'!A0"),
            ("-1+1", "'-1+1"),
            ("@teste", "'@teste"),
            ("\tcmd", "'\tcmd"),
            ("\rcmd", "'\rcmd"),
            ("  =1+1", "'  =1+1"),
            ("Arroz Branco", "Arroz Branco"),
            ("", ""),
        ],
    )
    def test_sanitizar_celula_csv_formula_injection(
        self,
        entrada: str,
        esperado: str,
    ) -> None:
        """Prefixa apostrofo simples apenas em payloads de CSV Formula Injection."""
        assert sanitizar_celula_csv(entrada) == esperado

    def test_gerar_csv_multiplas_sessoes_e_sessao_sem_itens(self) -> None:
        """Gera CSV com delimitador ';', valores BRL e linha vazia para sessao sem itens."""
        s1 = SessaoCompra(
            id=10,
            data_inicio="2026-12-10T10:00:00+00:00",
            data_fim="2026-12-10T10:30:00+00:00",
            limite_centavos=10000,
            total_gasto_centavos=4500,
            total_economizado_centavos=500,
            status=StatusSessao.SALVA,
        )
        s2 = SessaoCompra(
            id=11,
            data_inicio="2026-12-11T11:00:00+00:00",
            data_fim="2026-12-11T11:15:00+00:00",
            limite_centavos=None,
            total_gasto_centavos=0,
            total_economizado_centavos=0,
            status=StatusSessao.SALVA,
        )
        itens_s1 = [
            ItemCompra(
                id=101,
                sessao_id=10,
                nome="=SUM(A1:A2)",
                preco_unitario_centavos=2500,
                quantidade=2,
                tipo_promocao=TipoPromocao.DESCONTO_PERCENTUAL,
                parametro_promocao="10",
                subtotal_centavos=4500,
                economia_centavos=500,
            )
        ]

        conteudo = gerar_csv_historico(
            sessoes=[s1, s2],
            itens_por_sessao={10: itens_s1, 11: []},
        )
        linhas = list(csv.reader(conteudo.splitlines(), delimiter=";"))

        assert linhas[0] == [
            "sessao_id",
            "data_compra",
            "status",
            "estabelecimento",
            "limite_brl",
            "total_gasto_brl",
            "total_economizado_brl",
            "ajuste_caixa_brl",
            "item_nome",
            "categoria",
            "quantidade",
            "unidade",
            "peso_gramas",
            "preco_unitario_brl",
            "tipo_promocao",
            "parametro_promocao",
            "subtotal_brl",
            "economia_item_brl",
        ]
        assert linhas[1] == [
            "10",
            "10/12/2026 10:30",
            "SALVA",
            "",
            "R$ 100,00",
            "R$ 45,00",
            "R$ 5,00",
            "R$ 0,00",
            "'=SUM(A1:A2)",
            "Outros",
            "2",
            "UN",
            "",
            "R$ 25,00",
            "DESCONTO_PERCENTUAL",
            "10",
            "R$ 45,00",
            "R$ 5,00",
        ]
        assert linhas[2] == [
            "11",
            "11/12/2026 11:15",
            "SALVA",
            "",
            "",
            "R$ 0,00",
            "R$ 0,00",
            "R$ 0,00",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
        ]

    def test_salvar_backup_csv_grava_utf8_sig_em_tmp_path(
        self,
        tmp_path: Path,
    ) -> None:
        """Cria diretorio destino e grava arquivo nomeado com BOM UTF-8."""
        sessao = SessaoCompra(
            id=1,
            data_inicio="2026-12-11T15:00:00+00:00",
            data_fim="2026-12-11T15:20:00+00:00",
            limite_centavos=5000,
            total_gasto_centavos=1290,
            total_economizado_centavos=0,
            status=StatusSessao.SALVA,
        )
        item = ItemCompra(
            id=1,
            sessao_id=1,
            nome="Pão Francês",
            preco_unitario_centavos=1290,
            quantidade=1,
            subtotal_centavos=1290,
            economia_centavos=0,
        )
        ref = datetime(2026, 12, 11, 15, 45, 30, tzinfo=timezone.utc)
        pasta_exports = tmp_path / "exports_custom"

        caminho = salvar_backup_csv(
            sessoes=[sessao],
            itens_por_sessao={1: [item]},
            diretorio_destino=pasta_exports,
            referencia=ref,
        )

        assert caminho.exists()
        assert caminho.parent == pasta_exports.resolve()
        assert caminho.name == "p4_market_backup_20261211_154530.csv"
        bytes_brutos = caminho.read_bytes()
        assert bytes_brutos.startswith(b"\xef\xbb\xbf")
        texto_lido = caminho.read_text(encoding="utf-8-sig")
        assert "Pão Francês" in texto_lido


class TestDesacoplamentoExportacao:
    """Garante via AST que services/exportacao.py nao importa flet."""

    def test_exportacao_nao_importa_flet(self) -> None:
        """Inspeciona AST proibindo qualquer importacao de flet."""
        caminho = config.DIRETORIO_RAIZ / "services" / "exportacao.py"
        arvore = ast.parse(caminho.read_text(encoding="utf-8"), filename=str(caminho))
        for no in ast.walk(arvore):
            if isinstance(no, ast.Import):
                for alias in no.names:
                    assert not alias.name.startswith("flet")
            elif isinstance(no, ast.ImportFrom) and no.module:
                assert not no.module.startswith("flet")


class TestSmokeUIExportacao:
    """Smoke tests de DashboardView, modal_detalhe_compra e modal_fechamento."""

    def test_modais_copiar_resumo_e_retrocompatibilidade(self) -> None:
        """Valida botao Copiar resumo nos modais sem warnings no Flet 1.1.4."""
        sessao = SessaoCompra(
            id=1,
            data_inicio="2026-12-11T12:00:00+00:00",
            data_fim="2026-12-11T12:15:00+00:00",
            limite_centavos=10000,
            total_gasto_centavos=4000,
            total_economizado_centavos=500,
            status=StatusSessao.SALVA,
        )
        itens = [
            ItemCompra(
                id=1,
                sessao_id=1,
                nome="Azeite",
                preco_unitario_centavos=4500,
                quantidade=1,
                tipo_promocao=TipoPromocao.PRECO_PROMOCIONAL,
                parametro_promocao="4000",
                subtotal_centavos=4000,
                economia_centavos=500,
            )
        ]
        feedback = gerar_feedback_compra(sessao)

        dialogo_detalhe = criar_dialogo_detalhe_compra(
            sessao=sessao,
            itens=itens,
            feedback=feedback,
            on_fechar=lambda: None,
        )
        controles_detalhe = _coletar_controles(dialogo_detalhe)
        botao_detalhe = next(
            c
            for c in controles_detalhe
            if isinstance(c, ft.Container) and c.data == "botao_copiar_resumo"
        )
        assert callable(botao_detalhe.on_click)
        botao_detalhe.on_click(None)  # type: ignore[arg-type]
        textos_detalhe = [
            c.value
            for c in _coletar_controles(botao_detalhe)
            if isinstance(c, ft.Text)
        ]
        assert "Resumo copiado" in textos_detalhe

        # Retrocompatibilidade sem passar sessao/itens
        dialogo_retro = criar_dialogo_feedback_gamificacao(
            feedback=feedback,
            on_concluir=lambda: None,
        )
        assert not any(
            isinstance(c, ft.Container) and c.data == "botao_copiar_resumo"
            for c in _coletar_controles(dialogo_retro)
        )

        # Com sessao e itens habilita botao Copiar resumo
        dialogo_completo = criar_dialogo_feedback_gamificacao(
            feedback=feedback,
            on_concluir=lambda: None,
            sessao=sessao,
            itens=itens,
        )
        botao_fechamento = next(
            c
            for c in _coletar_controles(dialogo_completo)
            if isinstance(c, ft.Container) and c.data == "botao_copiar_resumo"
        )
        assert callable(botao_fechamento.on_click)
        botao_fechamento.on_click(None)  # type: ignore[arg-type]
        textos_fechamento = [
            c.value
            for c in _coletar_controles(botao_fechamento)
            if isinstance(c, ft.Text)
        ]
        assert "Resumo copiado" in textos_fechamento

    def test_dashboard_exportacao_vazia_e_populada(self, tmp_path: Path) -> None:
        """Valida botao no cabecalho do Dashboard e gravacao real do CSV."""
        repo = CompraRepository(tmp_path / "dashboard_export.db")
        dashboard = DashboardView(repository=repo)

        controles = _coletar_controles(dashboard)
        botao_csv = next(
            c
            for c in controles
            if isinstance(c, ft.Container) and c.data == "botao_exportar_csv"
        )
        assert isinstance(botao_csv.content, ft.IconButton)
        assert botao_csv.content.tooltip == "Exportar backup CSV"
        assert botao_csv.content.width == 48
        assert botao_csv.content.height == 48

        pasta_saida = tmp_path / "exports"
        # Sem compras salvas retorna None sem gravar arquivo
        assert dashboard.exportar_historico_csv(diretorio_destino=pasta_saida) is None

        # Registra compra salva e exporta novamente
        sessao = repo.obter_ou_criar_sessao_ativa()
        assert sessao.id is not None
        repo.adicionar_item(
            sessao.id,
            ItemCompra(
                nome="Feijão Carioca",
                preco_unitario_centavos=890,
                quantidade=2,
            ),
        )
        repo.finalizar_sessao(sessao.id, salvar_no_historico=True)
        dashboard.recarregar(atualizar_tela=False)

        arquivo = dashboard.exportar_historico_csv(diretorio_destino=pasta_saida)
        assert arquivo is not None
        assert arquivo.exists()
        conteudo = arquivo.read_text(encoding="utf-8-sig")
        assert "Feijão Carioca" in conteudo
        assert "R$ 17,80" in conteudo
