"""Repositorio SQLite transacional para exportacao e restauracao completa."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Final

from core.config import DB_PATH, LIMIAR_ALERTA_ORCAMENTO
from core.database import inicializar_banco, obter_conexao
from models.configuracao import (
    ErroValidacaoConfiguracao,
    ModoTema,
    PreferenciasApp,
    validar_limiar_alerta,
)
from models.item import ItemCompra
from models.lista import ItemListaCompras
from models.sessao import SessaoCompra, StatusSessao
from repositories.compra_repository import (
    ErroRepositorio,
    _mapear_item,
    _mapear_sessao,
)
from repositories.lista_repository import _mapear_item_lista
from services.backup_json import DadosBackupValidado, ErroBackupInvalido

_CHAVE_MODO_TEMA: Final[str] = "modo_tema"
_CHAVE_LIMIAR_ALERTA: Final[str] = "limiar_alerta_orcamento"


@dataclass(frozen=True, slots=True)
class ResumoRestauracao:
    """Resumo quantitativo e preferencias aplicadas apos restauracao atomica."""

    total_sessoes: int
    total_itens: int
    total_itens_lista: int
    preferencias: PreferenciasApp


class BackupRepository:
    """Coordena leitura completa e restauracao atomica de todas as tabelas SQLite."""

    def __init__(self, caminho_banco: Path | str | None = None) -> None:
        """Inicializa o repositorio garantindo schema e migracoes atualizadas."""
        self._caminho_banco: Path | str = (
            DB_PATH if caminho_banco is None else caminho_banco
        )
        inicializar_banco(self._caminho_banco)

    @property
    def caminho_banco(self) -> Path | str:
        """Retorna o caminho do banco SQLite associado ao repositorio."""
        return self._caminho_banco

    def exportar_dados_completos(
        self,
    ) -> tuple[
        list[SessaoCompra],
        dict[int, list[ItemCompra]],
        list[ItemListaCompras],
        PreferenciasApp,
    ]:
        """Carrega snapshot consistente de sessoes, itens, lista e preferencias."""
        with obter_conexao(self._caminho_banco) as conexao:
            linhas_sessoes = conexao.execute(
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
                ORDER BY id ASC;
                """
            ).fetchall()

            linhas_itens = conexao.execute(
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
                ORDER BY id ASC;
                """
            ).fetchall()

            linhas_lista = conexao.execute(
                """
                SELECT
                    id,
                    nome,
                    observacao,
                    comprado,
                    criado_em
                FROM itens_lista_compras
                ORDER BY id ASC;
                """
            ).fetchall()

            linhas_config = conexao.execute(
                """
                SELECT chave, valor
                FROM configuracoes;
                """
            ).fetchall()

        sessoes = [_mapear_sessao(linha) for linha in linhas_sessoes]
        itens_por_sessao: dict[int, list[ItemCompra]] = {
            sessao.id: [] for sessao in sessoes if sessao.id is not None
        }
        for linha_item in linhas_itens:
            item = _mapear_item(linha_item)
            if item.sessao_id is not None:
                itens_por_sessao.setdefault(item.sessao_id, []).append(item)

        itens_lista = [_mapear_item_lista(linha) for linha in linhas_lista]

        mapa_cfg: dict[str, str] = {
            str(linha["chave"]): str(linha["valor"]) for linha in linhas_config
        }
        modo_tema = ModoTema.SISTEMA
        if _CHAVE_MODO_TEMA in mapa_cfg:
            try:
                modo_tema = ModoTema(mapa_cfg[_CHAVE_MODO_TEMA].strip().lower())
            except ValueError:
                modo_tema = ModoTema.SISTEMA

        limiar = LIMIAR_ALERTA_ORCAMENTO
        if _CHAVE_LIMIAR_ALERTA in mapa_cfg:
            try:
                limiar = validar_limiar_alerta(
                    Decimal(mapa_cfg[_CHAVE_LIMIAR_ALERTA].strip())
                )
            except (InvalidOperation, ErroValidacaoConfiguracao):
                limiar = LIMIAR_ALERTA_ORCAMENTO

        preferencias = PreferenciasApp(
            modo_tema=modo_tema,
            limiar_alerta_orcamento=limiar,
        )
        return sessoes, itens_por_sessao, itens_lista, preferencias

    def restaurar_dados_completos(
        self,
        dados: DadosBackupValidado,
    ) -> ResumoRestauracao:
        """Substitui todo o banco SQLite em uma unica transacao atomica.

        Se qualquer falha ocorrer durante a limpeza ou reinsercao, o context
        manager realiza rollback completo preservando os dados anteriores.

        Args:
            dados: Objeto DadosBackupValidado previamente validado.

        Returns:
            ResumoRestauracao com os totais reinseridos e preferencias aplicadas.
        """
        if not isinstance(dados, DadosBackupValidado):
            raise ErroBackupInvalido(
                "Os dados para restauracao devem ser uma instancia de DadosBackupValidado."
            )

        total_itens_inseridos = 0

        with obter_conexao(self._caminho_banco) as conexao:
            conexao.execute("DELETE FROM itens_compra;")
            conexao.execute("DELETE FROM sessoes_compra;")
            conexao.execute("DELETE FROM itens_lista_compras;")
            conexao.execute("DELETE FROM configuracoes;")

            for bloco_sessao in dados.sessoes:
                sessao = bloco_sessao.sessao
                itens = bloco_sessao.itens

                if itens:
                    soma_subtotais = sum(i.subtotal_centavos for i in itens)
                    soma_economia = sum(i.economia_centavos for i in itens)
                    ajuste_efetivo = (
                        sessao.ajuste_caixa_centavos
                        if sessao.status == StatusSessao.SALVA
                        else 0
                    )
                    total_gasto = soma_subtotais + ajuste_efetivo
                    total_economizado = soma_economia + (
                        abs(ajuste_efetivo) if ajuste_efetivo < 0 else 0
                    )
                else:
                    ajuste_efetivo = sessao.ajuste_caixa_centavos
                    total_gasto = sessao.total_gasto_centavos
                    total_economizado = sessao.total_economizado_centavos

                cursor_sessao = conexao.execute(
                    """
                    INSERT INTO sessoes_compra (
                        data_inicio,
                        data_fim,
                        limite_centavos,
                        total_gasto_centavos,
                        total_economizado_centavos,
                        status,
                        estabelecimento,
                        ajuste_caixa_centavos
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        sessao.data_inicio,
                        sessao.data_fim,
                        sessao.limite_centavos,
                        total_gasto,
                        total_economizado,
                        sessao.status.value,
                        sessao.estabelecimento,
                        ajuste_efetivo,
                    ),
                )
                novo_sessao_id = cursor_sessao.lastrowid
                if novo_sessao_id is None:
                    raise ErroRepositorio(
                        "Falha ao gerar identificador para sessao restaurada."
                    )

                id_sessao_int = int(novo_sessao_id)
                for item in itens:
                    conexao.execute(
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
                            id_sessao_int,
                            item.nome,
                            item.preco_unitario_centavos,
                            item.quantidade,
                            item.tipo_promocao.value,
                            item.parametro_promocao,
                            item.subtotal_centavos,
                            item.economia_centavos,
                            item.unidade.value,
                            item.peso_gramas,
                            item.categoria.value,
                        ),
                    )
                    total_itens_inseridos += 1

            for item_lista in dados.itens_lista:
                conexao.execute(
                    """
                    INSERT INTO itens_lista_compras (
                        nome,
                        observacao,
                        comprado,
                        criado_em
                    ) VALUES (?, ?, ?, ?);
                    """,
                    (
                        item_lista.nome,
                        item_lista.observacao,
                        1 if item_lista.comprado else 0,
                        item_lista.criado_em,
                    ),
                )

            conexao.execute(
                """
                INSERT INTO configuracoes (chave, valor)
                VALUES (?, ?)
                ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor;
                """,
                (_CHAVE_MODO_TEMA, dados.preferencias.modo_tema.value),
            )
            conexao.execute(
                """
                INSERT INTO configuracoes (chave, valor)
                VALUES (?, ?)
                ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor;
                """,
                (
                    _CHAVE_LIMIAR_ALERTA,
                    str(dados.preferencias.limiar_alerta_orcamento),
                ),
            )

        return ResumoRestauracao(
            total_sessoes=len(dados.sessoes),
            total_itens=total_itens_inseridos,
            total_itens_lista=len(dados.itens_lista),
            preferencias=dados.preferencias,
        )


__all__ = [
    "BackupRepository",
    "ResumoRestauracao",
]
