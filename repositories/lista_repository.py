"""Repositorio CRUD seguro em SQLite para a Lista de Compras Previa."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from core.config import DB_PATH
from core.database import inicializar_banco, obter_conexao
from models.lista import (
    ItemListaCompras,
    normalizar_nome_lista,
    normalizar_observacao_lista,
)
from repositories.compra_repository import (
    ErroRepositorio,
    ValidacaoRepositorioError,
)


class ItemListaNaoEncontradoError(ErroRepositorio, LookupError):
    """Excecao lancada quando um item da lista de compras nao existe no SQLite."""


def _validar_id_item_lista(valor: object) -> int:
    """Garante que o identificador seja um int puro estritamente maior que zero."""
    if isinstance(valor, bool) or not isinstance(valor, int) or valor <= 0:
        raise ValidacaoRepositorioError(
            "O identificador do item da lista deve ser um inteiro maior que zero."
        )
    return valor


def _mapear_item_lista(linha: sqlite3.Row) -> ItemListaCompras:
    """Converte um registro sqlite3.Row em uma instancia de ItemListaCompras."""
    return ItemListaCompras(
        id=int(linha["id"]),
        nome=str(linha["nome"]),
        observacao=(
            str(linha["observacao"])
            if linha["observacao"] is not None
            else None
        ),
        comprado=bool(int(linha["comprado"])),
        criado_em=str(linha["criado_em"]),
    )


class ListaRepository:
    """Repositorio responsavel pela persistencia da Lista de Compras Previa.

    Utiliza exclusivamente queries parametrizadas ('?') e ordena itens
    pendentes antes dos comprados para facilitar a conferencia no mercado.
    """

    def __init__(self, caminho_banco: Path | str | None = None) -> None:
        """Inicializa o repositorio e garante a criacao da tabela no SQLite.

        Args:
            caminho_banco: Caminho opcional do banco SQLite (padrao DB_PATH).
        """
        self._caminho_banco: Path | str = (
            DB_PATH if caminho_banco is None else caminho_banco
        )
        inicializar_banco(self._caminho_banco)

    def adicionar_item(
        self,
        nome: str,
        observacao: str | None = None,
    ) -> ItemListaCompras:
        """Insere um novo item pendente na lista de compras previa.

        Args:
            nome: Nome obrigatorio do produto a comprar (ate 100 caracteres).
            observacao: Nota opcional (ex.: '2 caixas', ate 60 caracteres).

        Returns:
            Instancia persistida de ItemListaCompras com id preenchido.
        """
        nome_norm = normalizar_nome_lista(nome)
        obs_norm = normalizar_observacao_lista(observacao)
        criado_em = datetime.now(timezone.utc).isoformat()

        with obter_conexao(self._caminho_banco) as conexao:
            cursor = conexao.execute(
                """
                INSERT INTO itens_lista_compras (
                    nome,
                    observacao,
                    comprado,
                    criado_em
                ) VALUES (?, ?, ?, ?);
                """,
                (nome_norm, obs_norm, 0, criado_em),
            )
            novo_id = cursor.lastrowid
            if novo_id is None:
                raise ErroRepositorio(
                    "Falha ao obter o identificador do item adicionado na lista."
                )

        return ItemListaCompras(
            id=int(novo_id),
            nome=nome_norm,
            observacao=obs_norm,
            comprado=False,
            criado_em=criado_em,
        )

    def listar_itens(self) -> list[ItemListaCompras]:
        """Lista todos os itens ordenando pendentes primeiro e mais recentes no topo."""
        with obter_conexao(self._caminho_banco) as conexao:
            cursor = conexao.execute(
                """
                SELECT
                    id,
                    nome,
                    observacao,
                    comprado,
                    criado_em
                FROM itens_lista_compras
                ORDER BY comprado ASC, id DESC;
                """
            )
            return [_mapear_item_lista(linha) for linha in cursor.fetchall()]

    def alternar_comprado(self, item_id: int, comprado: bool) -> None:
        """Marca ou desmarca um item da lista como comprado."""
        id_validado = _validar_id_item_lista(item_id)
        if not isinstance(comprado, bool):
            raise ValidacaoRepositorioError(
                "O parametro 'comprado' deve ser um valor booleano."
            )

        with obter_conexao(self._caminho_banco) as conexao:
            cursor = conexao.execute(
                """
                UPDATE itens_lista_compras
                SET comprado = ?
                WHERE id = ?;
                """,
                (1 if comprado else 0, id_validado),
            )
            if cursor.rowcount == 0:
                raise ItemListaNaoEncontradoError(
                    f"Item da lista com id={id_validado} nao foi encontrado."
                )

    def remover_item(self, item_id: int) -> None:
        """Remove permanentemente um item especifico da lista de compras."""
        id_validado = _validar_id_item_lista(item_id)

        with obter_conexao(self._caminho_banco) as conexao:
            cursor = conexao.execute(
                "DELETE FROM itens_lista_compras WHERE id = ?;",
                (id_validado,),
            )
            if cursor.rowcount == 0:
                raise ItemListaNaoEncontradoError(
                    f"Item da lista com id={id_validado} nao foi encontrado."
                )

    def limpar_comprados(self) -> int:
        """Remove todos os itens ja marcados como comprados e retorna o total removido."""
        with obter_conexao(self._caminho_banco) as conexao:
            cursor = conexao.execute(
                "DELETE FROM itens_lista_compras WHERE comprado = ?;",
                (1,),
            )
            return int(cursor.rowcount)

    def limpar_todos(self) -> int:
        """Remove todos os itens da lista de compras e retorna o total removido."""
        with obter_conexao(self._caminho_banco) as conexao:
            cursor = conexao.execute("DELETE FROM itens_lista_compras;")
            return int(cursor.rowcount)


__all__ = [
    "ItemListaNaoEncontradoError",
    "ListaRepository",
]
