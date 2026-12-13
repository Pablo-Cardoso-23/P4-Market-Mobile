"""Testes da Fase 4: migracao SQLite, estabelecimento, exportacao e UI."""

from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

import flet as ft
import pytest

from core.database import inicializar_banco, obter_conexao
from models.item import ItemCompra
from models.sessao import (
    ErroValidacaoSessao,
    SessaoCompra,
    StatusSessao,
    TAMANHO_MAXIMO_ESTABELECIMENTO,
)
from repositories.compra_repository import CompraRepository
from services.exportacao import gerar_csv_historico, gerar_resumo_texto_compra
from services.gamificacao import avaliar_orcamento_atual, gerar_feedback_compra
from ui.components.modal_detalhe_compra import criar_dialogo_detalhe_compra
from ui.components.modal_fechamento import criar_dialogo_fechamento
from ui.views.carrinho_view import CarrinhoView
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


class TestMigracaoSQLiteIdempotente:
    """Garante migracao segura de bancos antigos sem a coluna estabelecimento."""

    def test_migracao_adiciona_coluna_e_preserva_registros_legados(
        self,
        tmp_path: Path,
    ) -> None:
        """Cria banco legado sem 'estabelecimento', migra duas vezes e preserva dados."""
        banco_legado = tmp_path / "legado.db"

        # Simula schema antigo (Etapas 1 a 3) com 1 sessao salva ja existente
        conn = sqlite3.connect(banco_legado)
        conn.execute(
            """
            CREATE TABLE sessoes_compra (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                data_inicio TEXT NOT NULL,
                data_fim TEXT,
                limite_centavos INTEGER,
                total_gasto_centavos INTEGER NOT NULL DEFAULT 0,
                total_economizado_centavos INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL
            );
            """
        )
        conn.execute(
            """
            INSERT INTO sessoes_compra (
                data_inicio, data_fim, limite_centavos,
                total_gasto_centavos, total_economizado_centavos, status
            ) VALUES (?, ?, ?, ?, ?, ?);
            """,
            (
                "2026-12-01T10:00:00+00:00",
                "2026-12-01T10:30:00+00:00",
                15000,
                8900,
                500,
                StatusSessao.SALVA.value,
            ),
        )
        conn.commit()
        conn.close()

        # Executa inicializar_banco duas vezes para validar idempotencia
        inicializar_banco(banco_legado)
        inicializar_banco(banco_legado)

        with obter_conexao(banco_legado) as conexao:
            colunas = {
                str(row["name"])
                for row in conexao.execute(
                    "PRAGMA table_info(sessoes_compra);"
                ).fetchall()
            }
        assert "estabelecimento" in colunas

        repo = CompraRepository(banco_legado)
        salvas = repo.listar_sessoes_salvas()
        assert len(salvas) == 1
        assert salvas[0].total_gasto_centavos == 8900
        assert salvas[0].estabelecimento is None


class TestValidacaoERepositorioEstabelecimento:
    """Valida normalizacao em SessaoCompra e persistencia no CompraRepository."""

    def test_validacao_e_normalizacao_em_sessao_compra(self) -> None:
        """Normaliza espacos, converte vazio para None e limita a 80 caracteres."""
        s_norm = SessaoCompra(
            data_inicio="2026-12-11T10:00:00+00:00",
            estabelecimento="   Atacadão   Centro  ",
        )
        assert s_norm.estabelecimento == "Atacadão Centro"

        s_vazia = SessaoCompra(
            data_inicio="2026-12-11T10:00:00+00:00",
            estabelecimento="   ",
        )
        assert s_vazia.estabelecimento is None

        with pytest.raises(ErroValidacaoSessao):
            SessaoCompra(
                data_inicio="2026-12-11T10:00:00+00:00",
                estabelecimento="A" * (TAMANHO_MAXIMO_ESTABELECIMENTO + 1),
            )

        with pytest.raises(ErroValidacaoSessao):
            SessaoCompra(
                data_inicio="2026-12-11T10:00:00+00:00",
                estabelecimento=123,  # type: ignore[arg-type]
            )

    def test_repositorio_atualizar_finalizar_e_listar_frequentes(
        self,
        tmp_path: Path,
    ) -> None:
        """Persiste estabelecimento, ignora DESCARTADA e ordena por frequencia."""
        repo = CompraRepository(tmp_path / "estabelecimentos.db")

        # 2 compras salvas no Assaí
        for _ in range(2):
            s = repo.obter_ou_criar_sessao_ativa()
            assert s.id is not None
            finalizada = repo.finalizar_sessao(
                s.id, salvar_no_historico=True, estabelecimento="  Assaí  "
            )
            assert finalizada.estabelecimento == "Assaí"

        # 1 compra salva no Atacadão via atualizar_estabelecimento_sessao
        s_at = repo.obter_ou_criar_sessao_ativa()
        assert s_at.id is not None
        repo.atualizar_estabelecimento_sessao(s_at.id, "Atacadão")
        finalizada_at = repo.finalizar_sessao(s_at.id, salvar_no_historico=True)
        assert finalizada_at.estabelecimento == "Atacadão"

        # 3 sessoes descartadas no Carrefour nao devem entrar nos frequentes
        for _ in range(3):
            s_desc = repo.obter_ou_criar_sessao_ativa()
            assert s_desc.id is not None
            repo.finalizar_sessao(
                s_desc.id, salvar_no_historico=False, estabelecimento="Carrefour"
            )

        frequentes = repo.listar_estabelecimentos_frequentes(limite=5)
        assert frequentes == ["Assaí", "Atacadão"]


class TestExportacaoEstabelecimento:
    """Valida inclusao e sanitizacao de estabelecimento no resumo e no CSV."""

    def test_resumo_e_csv_com_estabelecimento_e_protecao_formula_injection(
        self,
    ) -> None:
        """Exibe Estabelecimento no resumo e sanitiza formulas no CSV."""
        sessao = SessaoCompra(
            id=1,
            data_inicio="2026-12-11T16:00:00+00:00",
            data_fim="2026-12-11T16:20:00+00:00",
            limite_centavos=10000,
            total_gasto_centavos=2500,
            total_economizado_centavos=0,
            status=StatusSessao.SALVA,
            estabelecimento="=Atacadão",
        )
        itens = [
            ItemCompra(
                id=1,
                sessao_id=1,
                nome="Arroz",
                preco_unitario_centavos=2500,
                quantidade=1,
                subtotal_centavos=2500,
                economia_centavos=0,
            )
        ]

        resumo = gerar_resumo_texto_compra(sessao, itens)
        assert "Estabelecimento: =Atacadão" in resumo

        csv_texto = gerar_csv_historico([sessao], {1: itens})
        linhas = list(csv.reader(csv_texto.splitlines(), delimiter=";"))
        idx_est = linhas[0].index("estabelecimento")
        assert linhas[1][idx_est] == "'=Atacadão"


class TestSmokeUIEstabelecimento:
    """Smoke tests de modal_fechamento, modal_detalhe, CarrinhoView e DashboardView."""

    def test_modal_fechamento_chips_preenchem_e_encaminham_estabelecimento(
        self,
    ) -> None:
        """Clicar no chip preenche o TextField e envia estabelecimento ao salvar."""
        sessao = SessaoCompra(
            id=1,
            data_inicio="2026-12-11T16:00:00+00:00",
            total_gasto_centavos=3000,
            status=StatusSessao.EM_ANDAMENTO,
        )
        itens = [
            ItemCompra(
                id=1,
                sessao_id=1,
                nome="Cafe",
                preco_unitario_centavos=3000,
                quantidade=1,
                subtotal_centavos=3000,
                economia_centavos=0,
            )
        ]
        recebidos: list[tuple[bool, str | None]] = []

        dialogo = criar_dialogo_fechamento(
            sessao=sessao,
            itens=itens,
            status_orcamento=avaliar_orcamento_atual(3000, None),
            on_confirmar=lambda salvar, est: recebidos.append((salvar, est)),
            on_cancelar=lambda: None,
            estabelecimentos_sugeridos=["Atacadão", "Assaí"],
        )

        controles = _coletar_controles(dialogo)
        campo_est = next(
            c
            for c in controles
            if isinstance(c, ft.TextField) and c.data == "campo_estabelecimento"
        )
        chip_atacadao = next(
            c
            for c in controles
            if isinstance(c, ft.Container)
            and c.data == "chip_estabelecimento:Atacadão"
        )
        assert callable(chip_atacadao.on_click)
        chip_atacadao.on_click(None)  # type: ignore[arg-type]
        assert campo_est.value == "Atacadão"

        botao_salvar = next(
            c
            for c in controles
            if isinstance(c, ft.Container) and c.data == "botao_salvar_fechamento"
        )
        assert callable(botao_salvar.on_click)
        botao_salvar.on_click(None)  # type: ignore[arg-type]
        assert recebidos == [(True, "Atacadão")]

    def test_dashboard_e_detalhe_exibem_estabelecimento_salvo(
        self,
        tmp_path: Path,
    ) -> None:
        """Salva compra via CarrinhoView com estabelecimento e verifica Dashboard e detalhe."""
        repo = CompraRepository(tmp_path / "ui_estabelecimento.db")
        carrinho = CarrinhoView(repository=repo)
        assert carrinho.sessao_ativa.id is not None

        repo.adicionar_item(
            carrinho.sessao_ativa.id,
            ItemCompra(nome="Leite", preco_unitario_centavos=500, quantidade=2),
        )
        carrinho.recarregar_estado(atualizar_tela=False)
        carrinho._processar_fechamento(
            salvar_no_historico=True,
            estabelecimento="Carrefour",
        )

        dashboard = DashboardView(repository=repo)
        assert len(dashboard.sessoes_filtradas) == 1
        assert dashboard.sessoes_filtradas[0].estabelecimento == "Carrefour"

        textos_dashboard = [
            c.value
            for c in _coletar_controles(dashboard)
            if isinstance(c, ft.Text) and isinstance(c.value, str)
        ]
        assert "Carrefour" in textos_dashboard

        sessao_salva = dashboard.sessoes_filtradas[0]
        dialogo_detalhe = criar_dialogo_detalhe_compra(
            sessao=sessao_salva,
            itens=repo.listar_itens_sessao(sessao_salva.id or 1),
            feedback=gerar_feedback_compra(sessao_salva),
            on_fechar=lambda: None,
        )
        textos_detalhe = [
            c.value
            for c in _coletar_controles(dialogo_detalhe)
            if isinstance(c, ft.Text) and isinstance(c.value, str)
        ]
        assert "Carrefour" in textos_detalhe
