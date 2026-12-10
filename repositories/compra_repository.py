"""Repositorio CRUD seguro em SQLite para sessoes e itens de compra."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from core.config import DB_PATH
from core.database import inicializar_banco, obter_conexao
from models.item import ItemCompra, TipoPromocao
from models.sessao import SessaoCompra, StatusSessao
from services.calculadora import calcular_item


class ErroRepositorio(RuntimeError):
    """Excecao base para falhas operacionais na camada de repositorio."""


class ValidacaoRepositorioError(ErroRepositorio, ValueError):
    """Excecao lancada quando argumentos invalidos sao informados ao repositorio."""


class SessaoNaoEncontradaError(ErroRepositorio, LookupError):
    """Excecao lancada quando uma sessao de compra nao existe no banco."""


class ItemNaoEncontradoError(ErroRepositorio, LookupError):
    """Excecao lancada quando um item de compra nao existe no banco."""


class SessaoFinalizadaError(ErroRepositorio):
    """Excecao lancada ao tentar alterar uma sessao que nao esta em andamento."""


def _gerar_timestamp_iso8601() -> str:
    """Retorna o instante atual em UTC formatado no padrao ISO-8601."""
    return datetime.now(timezone.utc).isoformat()


def _validar_id_positivo(valor: object, nome_campo: str) -> int:
    """Valida que um identificador seja um int puro e estritamente positivo."""
    if isinstance(valor, bool) or not isinstance(valor, int) or valor <= 0:
        raise ValidacaoRepositorioError(
            f"O identificador '{nome_campo}' deve ser um inteiro maior que zero."
        )
    return valor


def _mapear_sessao(linha: sqlite3.Row) -> SessaoCompra:
    """Converte um registro sqlite3.Row em uma instancia imutavel de SessaoCompra."""
    return SessaoCompra(
        id=int(linha["id"]),
        data_inicio=str(linha["data_inicio"]),
        data_fim=str(linha["data_fim"]) if linha["data_fim"] is not None else None,
        limite_centavos=(
            int(linha["limite_centavos"])
            if linha["limite_centavos"] is not None
            else None
        ),
        total_gasto_centavos=int(linha["total_gasto_centavos"]),
        total_economizado_centavos=int(linha["total_economizado_centavos"]),
        status=StatusSessao(str(linha["status"])),
    )


def _mapear_item(linha: sqlite3.Row) -> ItemCompra:
    """Converte um registro sqlite3.Row em uma instancia imutavel de ItemCompra."""
    return ItemCompra(
        id=int(linha["id"]),
        sessao_id=int(linha["sessao_id"]),
        nome=str(linha["nome"]),
        preco_unitario_centavos=int(linha["preco_unitario_centavos"]),
        quantidade=int(linha["quantidade"]),
        tipo_promocao=TipoPromocao(str(linha["tipo_promocao"])),
        parametro_promocao=(
            str(linha["parametro_promocao"])
            if linha["parametro_promocao"] is not None
            else None
        ),
        subtotal_centavos=int(linha["subtotal_centavos"]),
        economia_centavos=int(linha["economia_centavos"]),
    )


class CompraRepository:
    """Repositorio responsavel pela persistencia transacional de compras em SQLite.

    Todas as operacoes utilizam queries parametrizadas ('?') e mantem os totais
    da sessao sincronizados atomicamente na mesma transacao (auto-save).
    """

    def __init__(self, caminho_banco: Path | str | None = None) -> None:
        """Inicializa o repositorio e garante a criacao das tabelas do schema.

        Args:
            caminho_banco: Caminho opcional do banco SQLite. Se omitido,
                utiliza o caminho padrao DB_PATH.
        """
        self._caminho_banco: Path | str = (
            DB_PATH if caminho_banco is None else caminho_banco
        )
        inicializar_banco(self._caminho_banco)

    def _buscar_sessao_interna(
        self,
        conexao: sqlite3.Connection,
        sessao_id: int,
    ) -> SessaoCompra:
        """Busca uma sessao por ID dentro de uma transacao aberta."""
        cursor = conexao.execute(
            """
            SELECT
                id,
                data_inicio,
                data_fim,
                limite_centavos,
                total_gasto_centavos,
                total_economizado_centavos,
                status
            FROM sessoes_compra
            WHERE id = ?;
            """,
            (sessao_id,),
        )
        linha = cursor.fetchone()
        if linha is None:
            raise SessaoNaoEncontradaError(
                f"Sessao de compra com id={sessao_id} nao foi encontrada."
            )
        return _mapear_sessao(linha)

    def _exigir_sessao_em_andamento(
        self,
        conexao: sqlite3.Connection,
        sessao_id: int,
    ) -> SessaoCompra:
        """Verifica se a sessao existe e encontra-se com status EM_ANDAMENTO."""
        sessao = self._buscar_sessao_interna(conexao, sessao_id)
        if sessao.status != StatusSessao.EM_ANDAMENTO:
            raise SessaoFinalizadaError(
                f"A sessao id={sessao_id} ja foi finalizada com status '{sessao.status}'."
            )
        return sessao

    def _recalcular_totais_sessao(
        self,
        conexao: sqlite3.Connection,
        sessao_id: int,
    ) -> None:
        """Recalcula total gasto e total economizado da sessao na mesma transacao."""
        conexao.execute(
            """
            UPDATE sessoes_compra
            SET
                total_gasto_centavos = COALESCE(
                    (SELECT SUM(subtotal_centavos) FROM itens_compra WHERE sessao_id = ?),
                    0
                ),
                total_economizado_centavos = COALESCE(
                    (SELECT SUM(economia_centavos) FROM itens_compra WHERE sessao_id = ?),
                    0
                )
            WHERE id = ?;
            """,
            (sessao_id, sessao_id, sessao_id),
        )

    def obter_sessao_por_id(self, sessao_id: int) -> SessaoCompra:
        """Retorna os dados atualizados de uma sessao especifica pelo seu ID."""
        id_validado = _validar_id_positivo(sessao_id, "sessao_id")
        with obter_conexao(self._caminho_banco) as conexao:
            return self._buscar_sessao_interna(conexao, id_validado)

    def obter_ou_criar_sessao_ativa(self) -> SessaoCompra:
        """Obtém a sessao EM_ANDAMENTO existente ou cria uma nova automaticamente."""
        with obter_conexao(self._caminho_banco) as conexao:
            cursor = conexao.execute(
                """
                SELECT
                    id,
                    data_inicio,
                    data_fim,
                    limite_centavos,
                    total_gasto_centavos,
                    total_economizado_centavos,
                    status
                FROM sessoes_compra
                WHERE status = ?
                ORDER BY id DESC
                LIMIT 1;
                """,
                (StatusSessao.EM_ANDAMENTO.value,),
            )
            linha = cursor.fetchone()
            if linha is not None:
                return _mapear_sessao(linha)

            data_inicio = _gerar_timestamp_iso8601()
            cursor_insercao = conexao.execute(
                """
                INSERT INTO sessoes_compra (
                    data_inicio,
                    data_fim,
                    limite_centavos,
                    total_gasto_centavos,
                    total_economizado_centavos,
                    status
                ) VALUES (?, ?, ?, ?, ?, ?);
                """,
                (
                    data_inicio,
                    None,
                    None,
                    0,
                    0,
                    StatusSessao.EM_ANDAMENTO.value,
                ),
            )
            novo_id = cursor_insercao.lastrowid
            if novo_id is None:
                raise ErroRepositorio(
                    "Falha ao obter o identificador da nova sessao criada."
                )
            return self._buscar_sessao_interna(conexao, int(novo_id))

    def atualizar_limite_sessao(
        self,
        sessao_id: int,
        limite_centavos: int | None,
    ) -> None:
        """Define ou remove o limite de orcamento em centavos de uma sessao ativa."""
        id_validado = _validar_id_positivo(sessao_id, "sessao_id")

        if limite_centavos is not None:
            if isinstance(limite_centavos, bool) or not isinstance(
                limite_centavos, int
            ):
                raise ValidacaoRepositorioError(
                    "O limite de orcamento deve ser um inteiro em centavos ou None."
                )
            if limite_centavos < 0:
                raise ValidacaoRepositorioError(
                    "O limite de orcamento em centavos nao pode ser negativo."
                )

        with obter_conexao(self._caminho_banco) as conexao:
            self._exigir_sessao_em_andamento(conexao, id_validado)
            conexao.execute(
                """
                UPDATE sessoes_compra
                SET limite_centavos = ?
                WHERE id = ?;
                """,
                (limite_centavos, id_validado),
            )

    def adicionar_item(self, sessao_id: int, item: ItemCompra) -> int:
        """Insere um novo item na sessao ativa e recalcula os totais na transacao.

        Args:
            sessao_id: Identificador da sessao ativa.
            item: Objeto ItemCompra validado a ser persistido.

        Returns:
            Identificador inteiro (id) do item recem-inserido.
        """
        id_sessao = _validar_id_positivo(sessao_id, "sessao_id")
        if not isinstance(item, ItemCompra):
            raise ValidacaoRepositorioError(
                "O argumento 'item' deve ser uma instancia de ItemCompra."
            )
        if item.sessao_id is not None and item.sessao_id != id_sessao:
            raise ValidacaoRepositorioError(
                "O sessao_id do item diverge do sessao_id informado na operacao."
            )

        calculo = calcular_item(
            preco_unitario_centavos=item.preco_unitario_centavos,
            quantidade=item.quantidade,
            tipo_promocao=item.tipo_promocao,
            parametro_promocao=item.parametro_promocao,
        )

        with obter_conexao(self._caminho_banco) as conexao:
            self._exigir_sessao_em_andamento(conexao, id_sessao)
            cursor = conexao.execute(
                """
                INSERT INTO itens_compra (
                    sessao_id,
                    nome,
                    preco_unitario_centavos,
                    quantidade,
                    tipo_promocao,
                    parametro_promocao,
                    subtotal_centavos,
                    economia_centavos
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    id_sessao,
                    item.nome,
                    item.preco_unitario_centavos,
                    item.quantidade,
                    item.tipo_promocao.value,
                    item.parametro_promocao,
                    calculo.subtotal_centavos,
                    calculo.economia_centavos,
                ),
            )
            novo_item_id = cursor.lastrowid
            if novo_item_id is None:
                raise ErroRepositorio(
                    "Falha ao obter o identificador do item inserido."
                )
            self._recalcular_totais_sessao(conexao, id_sessao)
            return int(novo_item_id)

    def atualizar_item(self, item: ItemCompra) -> None:
        """Atualiza os dados de um item existente e recalcula os totais da sessao."""
        if not isinstance(item, ItemCompra):
            raise ValidacaoRepositorioError(
                "O argumento 'item' deve ser uma instancia de ItemCompra."
            )
        if item.id is None:
            raise ValidacaoRepositorioError(
                "Nao e possivel atualizar um ItemCompra sem atributo 'id' definido."
            )
        id_item = _validar_id_positivo(item.id, "item.id")

        calculo = calcular_item(
            preco_unitario_centavos=item.preco_unitario_centavos,
            quantidade=item.quantidade,
            tipo_promocao=item.tipo_promocao,
            parametro_promocao=item.parametro_promocao,
        )

        with obter_conexao(self._caminho_banco) as conexao:
            cursor_busca = conexao.execute(
                "SELECT id, sessao_id FROM itens_compra WHERE id = ?;",
                (id_item,),
            )
            registro = cursor_busca.fetchone()
            if registro is None:
                raise ItemNaoEncontradoError(
                    f"Item de compra com id={id_item} nao foi encontrado."
                )

            sessao_id_banco = int(registro["sessao_id"])
            if item.sessao_id is not None and item.sessao_id != sessao_id_banco:
                raise ValidacaoRepositorioError(
                    "Nao e permitido transferir um item entre sessoes distintas."
                )

            self._exigir_sessao_em_andamento(conexao, sessao_id_banco)

            conexao.execute(
                """
                UPDATE itens_compra
                SET
                    nome = ?,
                    preco_unitario_centavos = ?,
                    quantidade = ?,
                    tipo_promocao = ?,
                    parametro_promocao = ?,
                    subtotal_centavos = ?,
                    economia_centavos = ?
                WHERE id = ?;
                """,
                (
                    item.nome,
                    item.preco_unitario_centavos,
                    item.quantidade,
                    item.tipo_promocao.value,
                    item.parametro_promocao,
                    calculo.subtotal_centavos,
                    calculo.economia_centavos,
                    id_item,
                ),
            )
            self._recalcular_totais_sessao(conexao, sessao_id_banco)

    def remover_item(self, item_id: int, sessao_id: int) -> None:
        """Remove um item da sessao ativa e recalcula os totais na mesma transacao."""
        id_item = _validar_id_positivo(item_id, "item_id")
        id_sessao = _validar_id_positivo(sessao_id, "sessao_id")

        with obter_conexao(self._caminho_banco) as conexao:
            self._exigir_sessao_em_andamento(conexao, id_sessao)
            cursor = conexao.execute(
                "DELETE FROM itens_compra WHERE id = ? AND sessao_id = ?;",
                (id_item, id_sessao),
            )
            if cursor.rowcount == 0:
                raise ItemNaoEncontradoError(
                    f"Item id={id_item} nao encontrado na sessao id={id_sessao}."
                )
            self._recalcular_totais_sessao(conexao, id_sessao)

    def listar_itens_sessao(self, sessao_id: int) -> list[ItemCompra]:
        """Lista todos os itens pertencentes a uma sessao ordenados por insercao."""
        id_sessao = _validar_id_positivo(sessao_id, "sessao_id")

        with obter_conexao(self._caminho_banco) as conexao:
            self._buscar_sessao_interna(conexao, id_sessao)
            cursor = conexao.execute(
                """
                SELECT
                    id,
                    sessao_id,
                    nome,
                    preco_unitario_centavos,
                    quantidade,
                    tipo_promocao,
                    parametro_promocao,
                    subtotal_centavos,
                    economia_centavos
                FROM itens_compra
                WHERE sessao_id = ?
                ORDER BY id ASC;
                """,
                (id_sessao,),
            )
            return [_mapear_item(linha) for linha in cursor.fetchall()]

    def finalizar_sessao(
        self,
        sessao_id: int,
        salvar_no_historico: bool,
    ) -> SessaoCompra:
        """Encerra uma sessao ativa definindo status SALVA ou DESCARTADA e data_fim."""
        id_sessao = _validar_id_positivo(sessao_id, "sessao_id")
        if not isinstance(salvar_no_historico, bool):
            raise ValidacaoRepositorioError(
                "O parametro 'salvar_no_historico' deve ser um booleano."
            )

        novo_status = (
            StatusSessao.SALVA
            if salvar_no_historico
            else StatusSessao.DESCARTADA
        )
        data_fim = _gerar_timestamp_iso8601()

        with obter_conexao(self._caminho_banco) as conexao:
            self._exigir_sessao_em_andamento(conexao, id_sessao)
            self._recalcular_totais_sessao(conexao, id_sessao)
            conexao.execute(
                """
                UPDATE sessoes_compra
                SET status = ?, data_fim = ?
                WHERE id = ?;
                """,
                (novo_status.value, data_fim, id_sessao),
            )
            return self._buscar_sessao_interna(conexao, id_sessao)

    def listar_sessoes_salvas(self) -> list[SessaoCompra]:
        """Retorna o historico de sessoes finalizadas com status SALVA."""
        with obter_conexao(self._caminho_banco) as conexao:
            cursor = conexao.execute(
                """
                SELECT
                    id,
                    data_inicio,
                    data_fim,
                    limite_centavos,
                    total_gasto_centavos,
                    total_economizado_centavos,
                    status
                FROM sessoes_compra
                WHERE status = ?
                ORDER BY data_fim DESC, id DESC;
                """,
                (StatusSessao.SALVA.value,),
            )
            return [_mapear_sessao(linha) for linha in cursor.fetchall()]


__all__ = [
    "CompraRepository",
    "ErroRepositorio",
    "ItemNaoEncontradoError",
    "SessaoFinalizadaError",
    "SessaoNaoEncontradaError",
    "ValidacaoRepositorioError",
]
