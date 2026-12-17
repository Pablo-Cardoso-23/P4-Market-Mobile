"""Gerenciamento de conexao SQLite e inicializacao de schema do P4 Market."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from types import TracebackType
from typing import Final

from core.config import DB_PATH


class ErroBancoDados(RuntimeError):
    """Excecao lancada em falhas de persistencia ou integridade no SQLite."""


_SQL_CRIAR_TABELA_SESSOES: Final[str] = """
CREATE TABLE IF NOT EXISTS sessoes_compra (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    data_inicio TEXT NOT NULL,
    data_fim TEXT,
    limite_centavos INTEGER,
    total_gasto_centavos INTEGER NOT NULL DEFAULT 0,
    total_economizado_centavos INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    estabelecimento TEXT,
    ajuste_caixa_centavos INTEGER NOT NULL DEFAULT 0
);
"""

_SQL_CRIAR_TABELA_ITENS: Final[str] = """
CREATE TABLE IF NOT EXISTS itens_compra (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sessao_id INTEGER NOT NULL,
    nome TEXT NOT NULL,
    preco_unitario_centavos INTEGER NOT NULL,
    quantidade INTEGER NOT NULL,
    tipo_promocao TEXT NOT NULL,
    parametro_promocao TEXT,
    subtotal_centavos INTEGER NOT NULL,
    economia_centavos INTEGER NOT NULL,
    unidade TEXT NOT NULL DEFAULT 'UN',
    peso_gramas INTEGER,
    categoria TEXT NOT NULL DEFAULT 'outros',
    FOREIGN KEY (sessao_id) REFERENCES sessoes_compra(id) ON DELETE CASCADE
);
"""

_SQL_CRIAR_INDICE_ITENS_SESSAO: Final[str] = """
CREATE INDEX IF NOT EXISTS idx_itens_compra_sessao_id
ON itens_compra (sessao_id);
"""

_SQL_CRIAR_INDICE_SESSOES_STATUS: Final[str] = """
CREATE INDEX IF NOT EXISTS idx_sessoes_compra_status
ON sessoes_compra (status);
"""

_SQL_CRIAR_TABELA_LISTA_COMPRAS: Final[str] = """
CREATE TABLE IF NOT EXISTS itens_lista_compras (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    observacao TEXT,
    comprado INTEGER NOT NULL DEFAULT 0,
    criado_em TEXT NOT NULL
);
"""

_SQL_CRIAR_INDICE_LISTA_COMPRADO: Final[str] = """
CREATE INDEX IF NOT EXISTS idx_itens_lista_compras_comprado_id
ON itens_lista_compras (comprado, id);
"""

_SQL_CRIAR_TABELA_CONFIGURACOES: Final[str] = """
CREATE TABLE IF NOT EXISTS configuracoes (
    chave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);
"""


class GerenciadorConexaoSQLite:
    """Context manager transacional para conexoes SQLite resilientes em modo offline.

    Garante ativacao de chaves estrangeiras (PRAGMA foreign_keys = ON),
    modo de log Write-Ahead Logging (PRAGMA journal_mode = WAL), commit
    automatico em caso de sucesso e rollback automatico em caso de excecao.
    """

    def __init__(self, caminho_banco: Path | str | None = None) -> None:
        """Inicializa o gerenciador apontando para o arquivo do banco.

        Args:
            caminho_banco: Caminho opcional do banco SQLite. Se omitido,
                utiliza a constante global DB_PATH.
        """
        self._alvo: Path | str = DB_PATH if caminho_banco is None else caminho_banco
        self._conexao: sqlite3.Connection | None = None

    def _preparar_destino(self) -> str:
        """Garante a existencia do diretorio pai quando o banco e baseado em arquivo."""
        if isinstance(self._alvo, Path):
            self._alvo.parent.mkdir(parents=True, exist_ok=True)
            return str(self._alvo)

        alvo_texto = self._alvo.strip()
        if not alvo_texto:
            raise ErroBancoDados("O caminho do banco de dados nao pode ser vazio.")

        if alvo_texto != ":memory:" and not alvo_texto.startswith("file:"):
            caminho = Path(alvo_texto).expanduser().resolve()
            caminho.parent.mkdir(parents=True, exist_ok=True)
            return str(caminho)

        return alvo_texto

    def __enter__(self) -> sqlite3.Connection:
        """Abre a conexao SQLite configurada com PRAGMAs de integridade."""
        try:
            destino = self._preparar_destino()
            usar_uri = destino.startswith("file:")
            conexao = sqlite3.connect(destino, uri=usar_uri)
            conexao.row_factory = sqlite3.Row
            conexao.execute("PRAGMA foreign_keys = ON;")
            conexao.execute("PRAGMA journal_mode = WAL;")
            self._conexao = conexao
            return conexao
        except sqlite3.Error as erro:
            if self._conexao is not None:
                self._conexao.close()
                self._conexao = None
            raise ErroBancoDados(
                f"Falha ao abrir ou configurar conexao SQLite: {erro}"
            ) from erro

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> bool:
        """Realiza commit em sucesso ou rollback em excecao e fecha a conexao."""
        if self._conexao is None:
            return False

        conexao = self._conexao
        self._conexao = None

        try:
            if exc_type is None:
                conexao.commit()
            else:
                conexao.rollback()
        except sqlite3.Error as erro_transacao:
            try:
                conexao.rollback()
            except sqlite3.Error:
                pass
            if exc_type is None:
                raise ErroBancoDados(
                    f"Falha ao confirmar transacao no SQLite: {erro_transacao}"
                ) from erro_transacao
        finally:
            conexao.close()

        if exc_type is not None and issubclass(exc_type, sqlite3.Error):
            raise ErroBancoDados(
                f"Erro de execucao SQLite revertido via rollback: {exc_val}"
            ) from exc_val

        return False


def obter_conexao(caminho_banco: Path | str | None = None) -> GerenciadorConexaoSQLite:
    """Retorna um context manager de conexao SQLite pronta para uso com `with`.

    Args:
        caminho_banco: Caminho opcional para o arquivo do banco SQLite.

    Returns:
        Instancia de GerenciadorConexaoSQLite.
    """
    return GerenciadorConexaoSQLite(caminho_banco=caminho_banco)


def _migrar_schema_sessoes(conexao: sqlite3.Connection) -> None:
    """Aplica migracoes idempotentes na tabela sessoes_compra em bancos legados."""
    colunas = {
        str(linha["name"])
        for linha in conexao.execute("PRAGMA table_info(sessoes_compra);").fetchall()
    }
    if "estabelecimento" not in colunas:
        conexao.execute(
            "ALTER TABLE sessoes_compra ADD COLUMN estabelecimento TEXT;"
        )
    if "ajuste_caixa_centavos" not in colunas:
        conexao.execute(
            "ALTER TABLE sessoes_compra "
            "ADD COLUMN ajuste_caixa_centavos INTEGER NOT NULL DEFAULT 0;"
        )


def _migrar_schema_itens(conexao: sqlite3.Connection) -> None:
    """Aplica migracoes idempotentes na tabela itens_compra preservando itens UN."""
    colunas = {
        str(linha["name"])
        for linha in conexao.execute("PRAGMA table_info(itens_compra);").fetchall()
    }
    if "unidade" not in colunas:
        conexao.execute(
            "ALTER TABLE itens_compra ADD COLUMN unidade TEXT NOT NULL DEFAULT 'UN';"
        )
    if "peso_gramas" not in colunas:
        conexao.execute(
            "ALTER TABLE itens_compra ADD COLUMN peso_gramas INTEGER;"
        )
    if "categoria" not in colunas:
        conexao.execute(
            "ALTER TABLE itens_compra "
            "ADD COLUMN categoria TEXT NOT NULL DEFAULT 'outros';"
        )


def inicializar_banco(caminho_banco: Path | str | None = None) -> None:
    """Cria as tabelas, indices e aplica migracoes idempotentes necessarias.

    Args:
        caminho_banco: Caminho opcional para o arquivo do banco SQLite.
    """
    with obter_conexao(caminho_banco) as conexao:
        conexao.execute(_SQL_CRIAR_TABELA_SESSOES)
        _migrar_schema_sessoes(conexao)
        conexao.execute(_SQL_CRIAR_TABELA_ITENS)
        _migrar_schema_itens(conexao)
        conexao.execute(_SQL_CRIAR_TABELA_LISTA_COMPRAS)
        conexao.execute(_SQL_CRIAR_TABELA_CONFIGURACOES)
        conexao.execute(_SQL_CRIAR_INDICE_ITENS_SESSAO)
        conexao.execute(_SQL_CRIAR_INDICE_SESSOES_STATUS)
        conexao.execute(_SQL_CRIAR_INDICE_LISTA_COMPRADO)


__all__ = [
    "ErroBancoDados",
    "GerenciadorConexaoSQLite",
    "inicializar_banco",
    "obter_conexao",
]
