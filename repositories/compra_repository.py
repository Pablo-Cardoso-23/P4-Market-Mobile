"""Repositorio CRUD seguro em SQLite para sessoes e itens de compra."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from core.config import DB_PATH
from core.database import inicializar_banco, obter_conexao
from models.item import (
    CategoriaItem,
    ItemCompra,
    RegistroPrecoProduto,
    SugestaoProduto,
    TipoPromocao,
    TipoUnidadeItem,
)
from models.sessao import (
    ErroValidacaoSessao,
    SessaoCompra,
    StatusSessao,
    normalizar_estabelecimento,
)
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


def _escapar_termo_like(termo: str) -> str:
    """Escapa caracteres coringa do operador LIKE (\\, %, _) com seguranca."""
    return termo.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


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
        estabelecimento=(
            str(linha["estabelecimento"])
            if linha["estabelecimento"] is not None
            else None
        ),
        ajuste_caixa_centavos=(
            int(linha["ajuste_caixa_centavos"])
            if linha["ajuste_caixa_centavos"] is not None
            else 0
        ),
    )


def _converter_categoria_banco(valor_bruto: object) -> CategoriaItem:
    """Converte valor da coluna categoria com fallback seguro para OUTROS."""
    if isinstance(valor_bruto, str) and valor_bruto.strip():
        try:
            return CategoriaItem(valor_bruto.strip().lower())
        except ValueError:
            return CategoriaItem.OUTROS
    return CategoriaItem.OUTROS


def _converter_unidade_banco(valor_bruto: object) -> TipoUnidadeItem:
    """Converte valor da coluna unidade com fallback seguro para UNIDADE."""
    if isinstance(valor_bruto, str) and valor_bruto.strip():
        try:
            return TipoUnidadeItem(valor_bruto.strip().upper())
        except ValueError:
            return TipoUnidadeItem.UNIDADE
    return TipoUnidadeItem.UNIDADE


def _mapear_item(linha: sqlite3.Row) -> ItemCompra:
    """Converte um registro sqlite3.Row em uma instancia imutavel de ItemCompra."""
    unidade_bruta = (
        str(linha["unidade"])
        if linha["unidade"] is not None
        else TipoUnidadeItem.UNIDADE.value
    )
    chaves = linha.keys()
    categoria_hidratada = (
        _converter_categoria_banco(linha["categoria"])
        if "categoria" in chaves
        else CategoriaItem.OUTROS
    )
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
        unidade=TipoUnidadeItem(unidade_bruta),
        peso_gramas=(
            int(linha["peso_gramas"])
            if linha["peso_gramas"] is not None
            else None
        ),
        categoria=categoria_hidratada,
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

    @property
    def caminho_banco(self) -> Path | str:
        """Retorna o caminho do banco SQLite configurado neste repositorio."""
        return self._caminho_banco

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
                status,
                estabelecimento,
                ajuste_caixa_centavos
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
                    status,
                    estabelecimento,
                    ajuste_caixa_centavos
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

    def atualizar_estabelecimento_sessao(
        self,
        sessao_id: int,
        estabelecimento: str | None,
    ) -> None:
        """Define ou remove o estabelecimento de uma sessao ativa."""
        id_validado = _validar_id_positivo(sessao_id, "sessao_id")
        try:
            estabelecimento_norm = normalizar_estabelecimento(estabelecimento)
        except ErroValidacaoSessao as erro:
            raise ValidacaoRepositorioError(str(erro)) from erro

        with obter_conexao(self._caminho_banco) as conexao:
            self._exigir_sessao_em_andamento(conexao, id_validado)
            conexao.execute(
                """
                UPDATE sessoes_compra
                SET estabelecimento = ?
                WHERE id = ?;
                """,
                (estabelecimento_norm, id_validado),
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
            unidade=item.unidade,
            peso_gramas=item.peso_gramas,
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
                    economia_centavos,
                    unidade,
                    peso_gramas,
                    categoria
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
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
                    item.unidade.value,
                    item.peso_gramas,
                    item.categoria.value,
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
            unidade=item.unidade,
            peso_gramas=item.peso_gramas,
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
                    economia_centavos = ?,
                    unidade = ?,
                    peso_gramas = ?,
                    categoria = ?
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
                    item.unidade.value,
                    item.peso_gramas,
                    item.categoria.value,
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
                    economia_centavos,
                    unidade,
                    peso_gramas,
                    categoria
                FROM itens_compra
                WHERE sessao_id = ?
                ORDER BY id ASC;
                """,
                (id_sessao,),
            )
            return [_mapear_item(linha) for linha in cursor.fetchall()]

    def listar_itens_por_sessoes(
        self,
        sessao_ids: list[int],
    ) -> list[ItemCompra]:
        """Carrega em lote os itens de multiplas sessoes sem N+1 queries."""
        if not isinstance(sessao_ids, list):
            raise ValidacaoRepositorioError(
                "O parametro 'sessao_ids' deve ser uma lista de inteiros."
            )
        if not sessao_ids:
            return []

        ids_validados = [
            _validar_id_positivo(sid, "sessao_id") for sid in sessao_ids
        ]
        ids_unicos = list(dict.fromkeys(ids_validados))
        placeholders = ", ".join("?" for _ in ids_unicos)
        consulta = (
            "SELECT id, sessao_id, nome, preco_unitario_centavos, quantidade, "
            "tipo_promocao, parametro_promocao, subtotal_centavos, "
            "economia_centavos, unidade, peso_gramas, categoria "
            f"FROM itens_compra WHERE sessao_id IN ({placeholders}) "
            "ORDER BY sessao_id ASC, id ASC;"
        )

        with obter_conexao(self._caminho_banco) as conexao:
            cursor = conexao.execute(consulta, tuple(ids_unicos))
            return [_mapear_item(linha) for linha in cursor.fetchall()]

    def finalizar_sessao(
        self,
        sessao_id: int,
        salvar_no_historico: bool,
        estabelecimento: str | None = None,
        ajuste_caixa_centavos: int = 0,
    ) -> SessaoCompra:
        """Encerra uma sessao ativa aplicando ajuste de caixa, status e data_fim."""
        id_sessao = _validar_id_positivo(sessao_id, "sessao_id")
        if not isinstance(salvar_no_historico, bool):
            raise ValidacaoRepositorioError(
                "O parametro 'salvar_no_historico' deve ser um booleano."
            )
        if isinstance(ajuste_caixa_centavos, bool) or not isinstance(
            ajuste_caixa_centavos, int
        ):
            raise ValidacaoRepositorioError(
                "O parametro 'ajuste_caixa_centavos' deve ser um inteiro."
            )

        try:
            estabelecimento_norm = normalizar_estabelecimento(estabelecimento)
        except ErroValidacaoSessao as erro:
            raise ValidacaoRepositorioError(str(erro)) from erro

        novo_status = (
            StatusSessao.SALVA
            if salvar_no_historico
            else StatusSessao.DESCARTADA
        )
        data_fim = _gerar_timestamp_iso8601()

        with obter_conexao(self._caminho_banco) as conexao:
            self._exigir_sessao_em_andamento(conexao, id_sessao)
            self._recalcular_totais_sessao(conexao, id_sessao)
            sessao_recalculada = self._buscar_sessao_interna(conexao, id_sessao)

            ajuste_efetivo = ajuste_caixa_centavos if salvar_no_historico else 0
            subtotal_itens = sessao_recalculada.total_gasto_centavos
            economia_itens = sessao_recalculada.total_economizado_centavos

            total_final = subtotal_itens + ajuste_efetivo
            if total_final < 0:
                raise ValidacaoRepositorioError(
                    "O ajuste de caixa nao pode tornar o total final negativo."
                )

            economia_final = economia_itens + (
                abs(ajuste_efetivo) if ajuste_efetivo < 0 else 0
            )

            if estabelecimento_norm is not None:
                conexao.execute(
                    """
                    UPDATE sessoes_compra
                    SET
                        status = ?,
                        data_fim = ?,
                        estabelecimento = ?,
                        ajuste_caixa_centavos = ?,
                        total_gasto_centavos = ?,
                        total_economizado_centavos = ?
                    WHERE id = ?;
                    """,
                    (
                        novo_status.value,
                        data_fim,
                        estabelecimento_norm,
                        ajuste_efetivo,
                        total_final,
                        economia_final,
                        id_sessao,
                    ),
                )
            else:
                conexao.execute(
                    """
                    UPDATE sessoes_compra
                    SET
                        status = ?,
                        data_fim = ?,
                        ajuste_caixa_centavos = ?,
                        total_gasto_centavos = ?,
                        total_economizado_centavos = ?
                    WHERE id = ?;
                    """,
                    (
                        novo_status.value,
                        data_fim,
                        ajuste_efetivo,
                        total_final,
                        economia_final,
                        id_sessao,
                    ),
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
                    status,
                    estabelecimento,
                    ajuste_caixa_centavos
                FROM sessoes_compra
                WHERE status = ?
                ORDER BY data_fim DESC, id DESC;
                """,
                (StatusSessao.SALVA.value,),
            )
            return [_mapear_sessao(linha) for linha in cursor.fetchall()]

    def listar_estabelecimentos_frequentes(
        self,
        limite: int = 5,
    ) -> list[str]:
        """Retorna os estabelecimentos mais frequentes de sessoes nao descartadas."""
        if isinstance(limite, bool) or not isinstance(limite, int) or limite <= 0:
            return []

        with obter_conexao(self._caminho_banco) as conexao:
            cursor = conexao.execute(
                """
                SELECT
                    estabelecimento,
                    COALESCE(data_fim, data_inicio) AS data_referencia,
                    id
                FROM sessoes_compra
                WHERE status != ?
                  AND estabelecimento IS NOT NULL
                  AND TRIM(estabelecimento) != ''
                ORDER BY data_referencia DESC, id DESC;
                """,
                (StatusSessao.DESCARTADA.value,),
            )
            linhas = cursor.fetchall()

        if not linhas:
            return []

        contagem: dict[str, tuple[str, int, str, int]] = {}
        for linha in linhas:
            nome = str(linha["estabelecimento"]).strip()
            chave = nome.lower()
            data_ref = str(linha["data_referencia"])
            sessao_id = int(linha["id"])
            if chave not in contagem:
                contagem[chave] = (nome, 1, data_ref, sessao_id)
            else:
                nome_rec, freq, data_rec, id_rec = contagem[chave]
                contagem[chave] = (nome_rec, freq + 1, data_rec, id_rec)

        ordenados = sorted(
            contagem.values(),
            key=lambda item: (item[1], item[2], item[3]),
            reverse=True,
        )
        return [item[0] for item in ordenados[:limite]]

    def buscar_sugestoes_produtos(
        self,
        termo: str,
        limite: int = 4,
    ) -> list[SugestaoProduto]:
        """Busca sugestoes de produtos ja comprados para autocomplete.

        Ignora sessoes DESCARTADA, faz escape seguro de caracteres LIKE e
        agrupa por nome normalizado retornando o preco mais recente, o menor
        preco historico e a frequencia de compra.

        Args:
            termo: Texto parcial digitado pelo usuario (minimo 2 caracteres).
            limite: Numero maximo de sugestoes retornadas (padrao 4).

        Returns:
            Lista de SugestaoProduto priorizando prefixo, recencia e frequencia.
        """
        if not isinstance(termo, str) or isinstance(limite, bool) or not isinstance(
            limite, int
        ):
            return []

        termo_limpo = termo.strip()
        if len(termo_limpo) < 2 or limite <= 0:
            return []

        termo_lower = termo_limpo.lower()
        padrao_like = f"%{_escapar_termo_like(termo_lower)}%"

        with obter_conexao(self._caminho_banco) as conexao:
            cursor = conexao.execute(
                """
                SELECT
                    i.id,
                    i.nome,
                    i.preco_unitario_centavos,
                    i.categoria,
                    COALESCE(s.data_fim, s.data_inicio) AS data_referencia
                FROM itens_compra AS i
                INNER JOIN sessoes_compra AS s
                    ON s.id = i.sessao_id
                WHERE s.status != ?
                  AND LOWER(i.nome) LIKE ? ESCAPE '\\'
                ORDER BY data_referencia DESC, i.id DESC;
                """,
                (StatusSessao.DESCARTADA.value, padrao_like),
            )
            linhas = cursor.fetchall()

        if not linhas:
            return []

        # Agrupa preservando o registro mais recente (primeira ocorrencia na ordem DESC)
        agrupados: dict[str, dict[str, int | str]] = {}
        for linha in linhas:
            nome_original = str(linha["nome"]).strip()
            chave = nome_original.lower()
            preco = int(linha["preco_unitario_centavos"])
            data_ref = str(linha["data_referencia"])
            cat_ref = _converter_categoria_banco(linha["categoria"]).value

            if chave not in agrupados:
                agrupados[chave] = {
                    "nome": nome_original,
                    "ultimo_preco": preco,
                    "menor_preco": preco,
                    "ultima_data": data_ref,
                    "vezes": 1,
                    "categoria": cat_ref,
                }
            else:
                registro = agrupados[chave]
                registro["vezes"] = int(registro["vezes"]) + 1
                if preco < int(registro["menor_preco"]):
                    registro["menor_preco"] = preco

        sugestoes = [
            SugestaoProduto(
                nome=str(dados["nome"]),
                ultimo_preco_centavos=int(dados["ultimo_preco"]),
                menor_preco_centavos=int(dados["menor_preco"]),
                ultima_data_iso=str(dados["ultima_data"]),
                vezes_comprado=int(dados["vezes"]),
                categoria=_converter_categoria_banco(dados["categoria"]),
            )
            for dados in agrupados.values()
        ]

        # Prioriza correspondencias por prefixo, depois mais recentes e mais frequentes
        sugestoes.sort(
            key=lambda s: (
                s.nome.lower().startswith(termo_lower),
                s.ultima_data_iso,
                s.vezes_comprado,
            ),
            reverse=True,
        )
        return sugestoes[:limite]

    def obter_ultimo_preco_produto(self, nome: str) -> SugestaoProduto | None:
        """Busca o historico exato (case-insensitive) de um produto ja comprado.

        Args:
            nome: Nome exato do produto a consultar.

        Returns:
            SugestaoProduto com ultimo e menor preco, ou None se nunca comprado.
        """
        if not isinstance(nome, str) or not nome.strip():
            return None

        with obter_conexao(self._caminho_banco) as conexao:
            cursor = conexao.execute(
                """
                SELECT
                    i.id,
                    i.nome,
                    i.preco_unitario_centavos,
                    i.categoria,
                    COALESCE(s.data_fim, s.data_inicio) AS data_referencia
                FROM itens_compra AS i
                INNER JOIN sessoes_compra AS s
                    ON s.id = i.sessao_id
                WHERE s.status != ?
                  AND LOWER(TRIM(i.nome)) = LOWER(TRIM(?))
                ORDER BY data_referencia DESC, i.id DESC;
                """,
                (StatusSessao.DESCARTADA.value, nome.strip()),
            )
            linhas = cursor.fetchall()

        if not linhas:
            return None

        mais_recente = linhas[0]
        menor_preco = min(int(linha["preco_unitario_centavos"]) for linha in linhas)
        return SugestaoProduto(
            nome=str(mais_recente["nome"]).strip(),
            ultimo_preco_centavos=int(mais_recente["preco_unitario_centavos"]),
            menor_preco_centavos=menor_preco,
            ultima_data_iso=str(mais_recente["data_referencia"]),
            vezes_comprado=len(linhas),
            categoria=_converter_categoria_banco(mais_recente["categoria"]),
        )

    def listar_produtos_com_historico(
        self,
        termo: str = "",
        limite: int = 20,
    ) -> list[SugestaoProduto]:
        """Lista produtos distintos presentes em sessoes com status SALVA.

        Considera estritamente sessoes SALVA para consistencia analitica com o
        Dashboard, ordenando por maior frequencia de compra (vezes_comprado DESC)
        e uso mais recente. Quando 'termo' e informado, aplica filtro parcial
        case-insensitive com escape seguro de '\\', '%' e '_'.

        Args:
            termo: Filtro textual opcional (vazio lista os mais comprados).
            limite: Quantidade maxima de produtos retornados (padrao 20).

        Returns:
            Lista de SugestaoProduto ordenada por frequencia e recencia.
        """
        if (
            not isinstance(termo, str)
            or isinstance(limite, bool)
            or not isinstance(limite, int)
            or limite <= 0
        ):
            return []

        termo_limpo = termo.strip()
        with obter_conexao(self._caminho_banco) as conexao:
            if termo_limpo:
                padrao_like = f"%{_escapar_termo_like(termo_limpo.lower())}%"
                cursor = conexao.execute(
                    """
                    SELECT
                        i.id,
                        i.nome,
                        i.preco_unitario_centavos,
                        i.categoria,
                        COALESCE(s.data_fim, s.data_inicio) AS data_referencia
                    FROM itens_compra AS i
                    INNER JOIN sessoes_compra AS s
                        ON s.id = i.sessao_id
                    WHERE s.status = ?
                      AND LOWER(i.nome) LIKE ? ESCAPE '\\'
                    ORDER BY data_referencia DESC, i.id DESC;
                    """,
                    (StatusSessao.SALVA.value, padrao_like),
                )
            else:
                cursor = conexao.execute(
                    """
                    SELECT
                        i.id,
                        i.nome,
                        i.preco_unitario_centavos,
                        i.categoria,
                        COALESCE(s.data_fim, s.data_inicio) AS data_referencia
                    FROM itens_compra AS i
                    INNER JOIN sessoes_compra AS s
                        ON s.id = i.sessao_id
                    WHERE s.status = ?
                    ORDER BY data_referencia DESC, i.id DESC;
                    """,
                    (StatusSessao.SALVA.value,),
                )
            linhas = cursor.fetchall()

        if not linhas:
            return []

        agrupados: dict[str, dict[str, int | str]] = {}
        for linha in linhas:
            nome_original = str(linha["nome"]).strip()
            chave = nome_original.lower()
            preco = int(linha["preco_unitario_centavos"])
            data_ref = str(linha["data_referencia"])
            cat_ref = _converter_categoria_banco(linha["categoria"]).value

            if chave not in agrupados:
                agrupados[chave] = {
                    "nome": nome_original,
                    "ultimo_preco": preco,
                    "menor_preco": preco,
                    "ultima_data": data_ref,
                    "vezes": 1,
                    "categoria": cat_ref,
                }
            else:
                registro = agrupados[chave]
                registro["vezes"] = int(registro["vezes"]) + 1
                if preco < int(registro["menor_preco"]):
                    registro["menor_preco"] = preco

        produtos = [
            SugestaoProduto(
                nome=str(dados["nome"]),
                ultimo_preco_centavos=int(dados["ultimo_preco"]),
                menor_preco_centavos=int(dados["menor_preco"]),
                ultima_data_iso=str(dados["ultima_data"]),
                vezes_comprado=int(dados["vezes"]),
                categoria=_converter_categoria_banco(dados["categoria"]),
            )
            for dados in agrupados.values()
        ]

        # Desempate alfabetico estavel antes da ordenacao primaria DESC
        produtos.sort(key=lambda p: p.nome.lower())
        produtos.sort(
            key=lambda p: (p.vezes_comprado, p.ultima_data_iso),
            reverse=True,
        )
        return produtos[:limite]

    def listar_historico_preco_produto(
        self,
        nome: str,
    ) -> list[RegistroPrecoProduto]:
        """Retorna a serie cronologica de precos de um produto em sessoes SALVA.

        Args:
            nome: Nome do produto (comparado case-insensitive com TRIM).

        Returns:
            Lista de RegistroPrecoProduto do registro mais antigo ao mais recente.
        """
        if not isinstance(nome, str) or not nome.strip():
            return []

        with obter_conexao(self._caminho_banco) as conexao:
            cursor = conexao.execute(
                """
                SELECT
                    i.id,
                    i.sessao_id,
                    i.nome,
                    i.preco_unitario_centavos,
                    i.unidade,
                    s.estabelecimento,
                    COALESCE(s.data_fim, s.data_inicio) AS data_referencia
                FROM itens_compra AS i
                INNER JOIN sessoes_compra AS s
                    ON s.id = i.sessao_id
                WHERE s.status = ?
                  AND LOWER(TRIM(i.nome)) = LOWER(TRIM(?))
                ORDER BY data_referencia ASC, i.id ASC;
                """,
                (StatusSessao.SALVA.value, nome.strip()),
            )
            linhas = cursor.fetchall()

        registros: list[RegistroPrecoProduto] = []
        for linha in linhas:
            estab_bruto = linha["estabelecimento"]
            estab_limpo = (
                str(estab_bruto).strip()
                if estab_bruto is not None and str(estab_bruto).strip()
                else None
            )
            registros.append(
                RegistroPrecoProduto(
                    nome=str(linha["nome"]).strip(),
                    preco_unitario_centavos=int(
                        linha["preco_unitario_centavos"]
                    ),
                    unidade=_converter_unidade_banco(linha["unidade"]),
                    data_iso=str(linha["data_referencia"]),
                    estabelecimento=estab_limpo,
                    sessao_id=int(linha["sessao_id"]),
                )
            )
        return registros


__all__ = [
    "CompraRepository",
    "ErroRepositorio",
    "ItemNaoEncontradoError",
    "SessaoFinalizadaError",
    "SessaoNaoEncontradaError",
    "ValidacaoRepositorioError",
]
