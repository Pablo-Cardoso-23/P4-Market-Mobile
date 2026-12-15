"""Repositorio SQLite para persistencia offline das preferencias do aplicativo."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Final

from core.config import LIMIAR_ALERTA_ORCAMENTO
from core.database import inicializar_banco, obter_conexao
from models.configuracao import (
    ErroValidacaoConfiguracao,
    ModoTema,
    PreferenciasApp,
    validar_limiar_alerta,
)

_CHAVE_MODO_TEMA: Final[str] = "modo_tema"
_CHAVE_LIMIAR_ALERTA: Final[str] = "limiar_alerta_orcamento"

_SQL_LISTAR_CONFIGURACOES: Final[str] = """
SELECT chave, valor
FROM configuracoes;
"""

_SQL_UPSERT_CONFIGURACAO: Final[str] = """
INSERT INTO configuracoes (chave, valor)
VALUES (?, ?)
ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor;
"""


class ConfigRepository:
    """Gerencia leitura e escrita das configuracoes do P4 Market no SQLite."""

    def __init__(self, caminho_banco: Path | str | None = None) -> None:
        """Inicializa o repositorio garantindo a existencia do schema SQLite."""
        self._caminho_banco: Path | str | None = caminho_banco
        inicializar_banco(self._caminho_banco)

    def obter_preferencias(self) -> PreferenciasApp:
        """Carrega preferencias persistidas com fallback seguro para os padroes."""
        with obter_conexao(self._caminho_banco) as conexao:
            linhas = conexao.execute(_SQL_LISTAR_CONFIGURACOES).fetchall()

        mapa: dict[str, str] = {
            str(linha["chave"]): str(linha["valor"]) for linha in linhas
        }

        modo_tema = ModoTema.SISTEMA
        if _CHAVE_MODO_TEMA in mapa:
            try:
                modo_tema = ModoTema(mapa[_CHAVE_MODO_TEMA].strip().lower())
            except ValueError:
                modo_tema = ModoTema.SISTEMA

        limiar = LIMIAR_ALERTA_ORCAMENTO
        if _CHAVE_LIMIAR_ALERTA in mapa:
            try:
                candidato = Decimal(mapa[_CHAVE_LIMIAR_ALERTA].strip())
                limiar = validar_limiar_alerta(candidato)
            except (InvalidOperation, ErroValidacaoConfiguracao):
                limiar = LIMIAR_ALERTA_ORCAMENTO

        return PreferenciasApp(
            modo_tema=modo_tema,
            limiar_alerta_orcamento=limiar,
        )

    def salvar_modo_tema(self, modo: ModoTema) -> None:
        """Persiste o modo de tema escolhido pelo usuario."""
        if not isinstance(modo, ModoTema):
            try:
                modo = ModoTema(str(modo).strip().lower())
            except ValueError as erro:
                raise ErroValidacaoConfiguracao(
                    f"Modo de tema invalido: {modo!r}."
                ) from erro

        with obter_conexao(self._caminho_banco) as conexao:
            conexao.execute(
                _SQL_UPSERT_CONFIGURACAO,
                (_CHAVE_MODO_TEMA, modo.value),
            )

    def salvar_limiar_alerta(self, limiar: Decimal) -> None:
        """Valida e persiste o percentual de alerta do orcamento em Decimal."""
        limiar_validado = validar_limiar_alerta(limiar)
        with obter_conexao(self._caminho_banco) as conexao:
            conexao.execute(
                _SQL_UPSERT_CONFIGURACAO,
                (_CHAVE_LIMIAR_ALERTA, str(limiar_validado)),
            )


__all__ = ["ConfigRepository"]
