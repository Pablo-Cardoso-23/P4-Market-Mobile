"""Testes de integracao para banco SQLite, modelos de sessao e CompraRepository."""

from __future__ import annotations

import ast
from decimal import Decimal
from pathlib import Path

import pytest

from core import config
from core.database import ErroBancoDados, inicializar_banco, obter_conexao
from models.item import ItemCompra, TipoPromocao
from models.sessao import ResumoAnalitico, StatusSessao
from repositories.compra_repository import (
    CompraRepository,
    ItemNaoEncontradoError,
    SessaoFinalizadaError,
    SessaoNaoEncontradaError,
)


class TestDatabaseIntegridade:
    """Verifica configuracoes de resiliencia offline (WAL, FK e transacoes)."""

    def test_pragmas_wal_e_foreign_keys_ativos(self, tmp_path: Path) -> None:
        """Garante ativacao de foreign_keys=ON e journal_mode=WAL na conexao."""
        banco = tmp_path / "teste_pragmas.db"
        inicializar_banco(banco)

        with obter_conexao(banco) as conexao:
            fk_ativo = conexao.execute("PRAGMA foreign_keys;").fetchone()[0]
            modo_journal = str(
                conexao.execute("PRAGMA journal_mode;").fetchone()[0]
            ).lower()

        assert fk_ativo == 1
        assert modo_journal == "wal"

    def test_rollback_automatico_em_excecao(self, tmp_path: Path) -> None:
        """Reverte alteracoes caso ocorra excecao dentro do bloco with."""
        banco = tmp_path / "teste_rollback.db"
        inicializar_banco(banco)

        with pytest.raises(RuntimeError, match="falha simulada"):
            with obter_conexao(banco) as conexao:
                conexao.execute(
                    """
                    INSERT INTO sessoes_compra (data_inicio, status)
                    VALUES (?, ?);
                    """,
                    ("2026-12-10T15:00:00+00:00", StatusSessao.EM_ANDAMENTO.value),
                )
                raise RuntimeError("falha simulada")

        with obter_conexao(banco) as conexao:
            total = conexao.execute(
                "SELECT COUNT(*) FROM sessoes_compra;"
            ).fetchone()[0]
        assert total == 0

    def test_on_delete_cascade_remove_itens_da_sessao(self, tmp_path: Path) -> None:
        """Garante que apagar uma sessao remova seus itens via ON DELETE CASCADE."""
        banco = tmp_path / "teste_cascade.db"
        repo = CompraRepository(banco)
        sessao = repo.obter_ou_criar_sessao_ativa()
        assert sessao.id is not None

        repo.adicionar_item(
            sessao.id,
            ItemCompra(nome="Cafe", preco_unitario_centavos=1890, quantidade=1),
        )

        with obter_conexao(banco) as conexao:
            conexao.execute(
                "DELETE FROM sessoes_compra WHERE id = ?;",
                (sessao.id,),
            )
            itens_restantes = conexao.execute(
                "SELECT COUNT(*) FROM itens_compra;"
            ).fetchone()[0]

        assert itens_restantes == 0

    def test_erro_sqlite_encapsulado_em_excecao_customizada(
        self,
        tmp_path: Path,
    ) -> None:
        """Encapsula sqlite3.Error em ErroBancoDados apos rollback."""
        banco = tmp_path / "teste_erro_sql.db"
        inicializar_banco(banco)

        with pytest.raises(ErroBancoDados):
            with obter_conexao(banco) as conexao:
                conexao.execute("SELECT * FROM tabela_inexistente;")


class TestCompraRepository:
    """Valida o fluxo CRUD completo e recalculo transacional de totais."""

    def test_ciclo_completo_sessao_e_itens(self, tmp_path: Path) -> None:
        """Valida criacao, adicao, atualizacao, remocao, resumo e finalizacao."""
        repo = CompraRepository(tmp_path / "p4_market_test.db")

        sessao = repo.obter_ou_criar_sessao_ativa()
        assert sessao.id is not None
        assert sessao.status == StatusSessao.EM_ANDAMENTO
        assert sessao.total_gasto_centavos == 0
        assert sessao.total_economizado_centavos == 0

        # Chamada repetida deve retornar a mesma sessao ativa
        mesma_sessao = repo.obter_ou_criar_sessao_ativa()
        assert mesma_sessao.id == sessao.id

        # Define limite de R$ 100,00 (10000 centavos)
        repo.atualizar_limite_sessao(sessao.id, 10000)

        # Item 1: Arroz 2x R$ 25,00 sem promocao -> subtotal 5000, economia 0
        id_arroz = repo.adicionar_item(
            sessao.id,
            ItemCompra(nome="Arroz 5kg", preco_unitario_centavos=2500, quantidade=2),
        )

        # Item 2: Leite 5x R$ 5,00 em Leve 3 Pague 2 -> subtotal 2000, economia 500
        id_leite = repo.adicionar_item(
            sessao.id,
            ItemCompra(
                nome="Leite Integral",
                preco_unitario_centavos=500,
                quantidade=5,
                tipo_promocao=TipoPromocao.LEVE_X_PAGUE_Y,
                parametro_promocao="3:2",
            ),
        )

        sessao_apos_insercoes = repo.obter_sessao_por_id(sessao.id)
        assert sessao_apos_insercoes.limite_centavos == 10000
        assert sessao_apos_insercoes.total_gasto_centavos == 7000
        assert sessao_apos_insercoes.total_economizado_centavos == 500

        # Atualiza Arroz para 2x R$ 25,00 com 10% de desconto -> subtotal 4500, economia 500
        repo.atualizar_item(
            ItemCompra(
                id=id_arroz,
                sessao_id=sessao.id,
                nome="Arroz Tipo 1 5kg",
                preco_unitario_centavos=2500,
                quantidade=2,
                tipo_promocao=TipoPromocao.DESCONTO_PERCENTUAL,
                parametro_promocao="10",
            )
        )

        itens = repo.listar_itens_sessao(sessao.id)
        assert len(itens) == 2
        sessao_atualizada = repo.obter_sessao_por_id(sessao.id)
        assert sessao_atualizada.total_gasto_centavos == 6500
        assert sessao_atualizada.total_economizado_centavos == 1000

        # Verifica resumo analitico (6500 / 10000 = 0.65 < 0.80)
        resumo = ResumoAnalitico.a_partir_da_sessao(sessao_atualizada, itens)
        assert resumo.total_bruto_centavos == 7500
        assert resumo.quantidade_itens_distintos == 2
        assert resumo.quantidade_unidades_total == 7
        assert resumo.proporcao_orcamento_utilizado == Decimal("0.6500")
        assert resumo.alerta_orcamento_atingido is False
        assert resumo.limite_orcamento_estourado is False

        # Remove Leite -> sobra apenas Arroz (subtotal 4500, economia 500)
        repo.remover_item(id_leite, sessao.id)
        sessao_pos_remocao = repo.obter_sessao_por_id(sessao.id)
        assert sessao_pos_remocao.total_gasto_centavos == 4500
        assert sessao_pos_remocao.total_economizado_centavos == 500

        # Finaliza salvando no historico
        finalizada = repo.finalizar_sessao(sessao.id, salvar_no_historico=True)
        assert finalizada.status == StatusSessao.SALVA
        assert finalizada.data_fim is not None

        historico = repo.listar_sessoes_salvas()
        assert len(historico) == 1
        assert historico[0].id == sessao.id

        # Sessao descartada nao deve aparecer em listar_sessoes_salvas
        nova_sessao = repo.obter_ou_criar_sessao_ativa()
        assert nova_sessao.id is not None
        assert nova_sessao.id != sessao.id
        descartada = repo.finalizar_sessao(nova_sessao.id, salvar_no_historico=False)
        assert descartada.status == StatusSessao.DESCARTADA
        assert len(repo.listar_sessoes_salvas()) == 1

    def test_excecoes_de_entidade_inexistente_e_sessao_finalizada(
        self,
        tmp_path: Path,
    ) -> None:
        """Lanca excecoes explicitas ao manipular registros invalidos ou encerrados."""
        repo = CompraRepository(tmp_path / "teste_excecoes.db")
        sessao = repo.obter_ou_criar_sessao_ativa()
        assert sessao.id is not None

        with pytest.raises(SessaoNaoEncontradaError):
            repo.listar_itens_sessao(9999)

        with pytest.raises(ItemNaoEncontradoError):
            repo.remover_item(9999, sessao.id)

        repo.finalizar_sessao(sessao.id, salvar_no_historico=True)

        with pytest.raises(SessaoFinalizadaError):
            repo.adicionar_item(
                sessao.id,
                ItemCompra(nome="Sabao", preco_unitario_centavos=1200, quantidade=1),
            )


class TestArquiteturaEConfiguracao:
    """Garante criterios arquiteturais: constantes e ausencia de acoplamento ao Flet."""

    def test_constantes_config_exatas(self) -> None:
        """Verifica paleta de cores, caminho Path e limiares em Decimal."""
        assert isinstance(config.DB_PATH, Path)
        assert config.DB_PATH.name == "p4_market.db"
        assert config.BG_PRINCIPAL == "#0D0A14"
        assert config.SUPERFICIE_CARD == "#181224"
        assert config.BORDA_SUTIL == "#2E1F47"
        assert config.ROXO_PRIMARIO == "#520075"
        assert config.ROXO_NEON == "#9D00FF"
        assert config.STATUS_ECONOMIA == "#00E676"
        assert config.STATUS_ALERTA == "#FFB300"
        assert config.STATUS_LIMITE == "#FF2E63"
        assert config.LIMIAR_ALERTA_ORCAMENTO == Decimal("0.80")
        assert config.LIMIAR_LIMITE_ORCAMENTO == Decimal("1.00")

    def test_nenhuma_dependencia_flet_nas_camadas_base(self) -> None:
        """Garante via AST que core, models, repositories e services nao importam flet."""
        raiz = config.DIRETORIO_RAIZ
        pacotes_base = ("core", "models", "repositories", "services")

        for pacote in pacotes_base:
            for arquivo_py in (raiz / pacote).glob("*.py"):
                arvore = ast.parse(
                    arquivo_py.read_text(encoding="utf-8"),
                    filename=str(arquivo_py),
                )
                for no in ast.walk(arvore):
                    if isinstance(no, ast.Import):
                        for alias in no.names:
                            assert not alias.name.startswith("flet"), (
                                f"Importacao proibida de flet em {arquivo_py}"
                            )
                    elif isinstance(no, ast.ImportFrom) and no.module:
                        assert not no.module.startswith("flet"), (
                            f"Importacao proibida de flet em {arquivo_py}"
                        )
