"""Modelo de dominio e validacoes para a Lista de Compras Previa (Checklist)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Final

from models.item import ErroValidacaoDominio

TAMANHO_MAXIMO_NOME_LISTA: Final[int] = 100
TAMANHO_MAXIMO_OBSERVACAO_LISTA: Final[int] = 60


class ErroValidacaoLista(ErroValidacaoDominio):
    """Excecao lancada quando os campos de um item da lista de compras sao invalidos."""


def normalizar_nome_lista(valor: object) -> str:
    """Valida e normaliza o nome obrigatorio de um item da lista previa."""
    if not isinstance(valor, str):
        raise ErroValidacaoLista("O nome do item da lista deve ser texto.")
    limpo = valor.strip()
    if not limpo:
        raise ErroValidacaoLista("O nome do item da lista nao pode ser vazio.")
    if len(limpo) > TAMANHO_MAXIMO_NOME_LISTA:
        raise ErroValidacaoLista(
            f"O nome do item da lista deve ter no maximo {TAMANHO_MAXIMO_NOME_LISTA} caracteres."
        )
    return limpo


def normalizar_observacao_lista(valor: object) -> str | None:
    """Valida e normaliza a observacao opcional de um item da lista previa."""
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise ErroValidacaoLista(
            "A observacao do item da lista deve ser texto ou None."
        )
    limpa = valor.strip()
    if not limpa:
        return None
    if len(limpa) > TAMANHO_MAXIMO_OBSERVACAO_LISTA:
        raise ErroValidacaoLista(
            "A observacao do item da lista deve ter no maximo "
            f"{TAMANHO_MAXIMO_OBSERVACAO_LISTA} caracteres."
        )
    return limpa


@dataclass(frozen=True, slots=True)
class ItemListaCompras:
    """Representacao imutavel e validada de um item na lista de compras previa."""

    id: int | None
    nome: str
    observacao: str | None = None
    comprado: bool = False
    criado_em: str = ""

    def __post_init__(self) -> None:
        """Executa validacoes de integridade e normalizacao nos campos do item."""
        if self.id is not None:
            if isinstance(self.id, bool) or not isinstance(self.id, int) or self.id <= 0:
                raise ErroValidacaoLista(
                    "O id do item da lista deve ser um inteiro maior que zero."
                )

        nome_norm = normalizar_nome_lista(self.nome)
        object.__setattr__(self, "nome", nome_norm)

        obs_norm = normalizar_observacao_lista(self.observacao)
        object.__setattr__(self, "observacao", obs_norm)

        if not isinstance(self.comprado, bool):
            raise ErroValidacaoLista(
                "O campo 'comprado' deve ser um valor booleano."
            )

        if not isinstance(self.criado_em, str):
            raise ErroValidacaoLista(
                "O campo 'criado_em' deve ser uma string."
            )
        criado_limpo = self.criado_em.strip()
        if criado_limpo:
            try:
                datetime.fromisoformat(criado_limpo)
            except ValueError as erro:
                raise ErroValidacaoLista(
                    f"O campo 'criado_em' nao esta em formato ISO-8601 valido: '{self.criado_em}'."
                ) from erro
        object.__setattr__(self, "criado_em", criado_limpo)


__all__ = [
    "ErroValidacaoLista",
    "ItemListaCompras",
    "TAMANHO_MAXIMO_NOME_LISTA",
    "TAMANHO_MAXIMO_OBSERVACAO_LISTA",
    "normalizar_nome_lista",
    "normalizar_observacao_lista",
]
