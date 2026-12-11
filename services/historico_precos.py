"""Servico puro de avaliacao de variacao de precos em relacao ao historico."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from enum import StrEnum
from typing import Final

from core.config import STATUS_ALERTA, STATUS_ECONOMIA
from models.item import ErroValidacaoDominio
from services.calculadora import formatar_brl

_CEM: Final[Decimal] = Decimal("100")
_UMA_CASA: Final[Decimal] = Decimal("0.1")
COR_PRECO_IGUAL: Final[str] = "#B7ABC9"


class ErroHistoricoPreco(ErroValidacaoDominio):
    """Excecao lancada quando os precos informados para comparacao sao invalidos."""


class TendenciaPreco(StrEnum):
    """Direcao da variacao do preco atual frente ao ultimo preco pago."""

    MAIS_BARATO = "MAIS_BARATO"
    MAIS_CARO = "MAIS_CARO"
    IGUAL = "IGUAL"


@dataclass(frozen=True, slots=True)
class VariacaoPreco:
    """Resultado imutavel da comparacao entre preco atual e ultimo preco pago."""

    tendencia: TendenciaPreco
    preco_atual_centavos: int
    ultimo_preco_centavos: int
    diferenca_centavos: int
    percentual_variacao: Decimal
    mensagem: str
    cor_hex: str


def _validar_preco_positivo(valor: object, nome_campo: str) -> int:
    """Garante inteiro puro (rejeitando float e bool) estritamente maior que zero."""
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise ErroHistoricoPreco(
            f"O campo '{nome_campo}' deve ser um inteiro em centavos."
        )
    if valor <= 0:
        raise ErroHistoricoPreco(
            f"O campo '{nome_campo}' deve ser maior que zero centavos."
        )
    return valor


def avaliar_variacao_preco(
    preco_atual_centavos: int,
    ultimo_preco_centavos: int,
) -> VariacaoPreco:
    """Compara o preco unitario atual com o ultimo preco pago usando Decimal.

    Args:
        preco_atual_centavos: Preco unitario atual em centavos (> 0).
        ultimo_preco_centavos: Ultimo preco unitario historico em centavos (> 0).

    Returns:
        Instancia imutavel de VariacaoPreco com tendencia, percentual e mensagem.
    """
    atual = _validar_preco_positivo(preco_atual_centavos, "preco_atual_centavos")
    ultimo = _validar_preco_positivo(
        ultimo_preco_centavos, "ultimo_preco_centavos"
    )

    ultimo_fmt = formatar_brl(ultimo)

    if atual == ultimo:
        return VariacaoPreco(
            tendencia=TendenciaPreco.IGUAL,
            preco_atual_centavos=atual,
            ultimo_preco_centavos=ultimo,
            diferenca_centavos=0,
            percentual_variacao=Decimal("0.0"),
            mensagem=f"Mesmo preço da última compra ({ultimo_fmt})",
            cor_hex=COR_PRECO_IGUAL,
        )

    diferenca = abs(atual - ultimo)
    percentual = (
        (Decimal(diferenca) * _CEM) / Decimal(ultimo)
    ).quantize(_UMA_CASA, rounding=ROUND_HALF_UP)
    perc_fmt = f"{percentual:.1f}".replace(".", ",")

    if atual < ultimo:
        return VariacaoPreco(
            tendencia=TendenciaPreco.MAIS_BARATO,
            preco_atual_centavos=atual,
            ultimo_preco_centavos=ultimo,
            diferenca_centavos=diferenca,
            percentual_variacao=percentual,
            mensagem=f"{perc_fmt}% mais barato que o último ({ultimo_fmt})",
            cor_hex=STATUS_ECONOMIA,
        )

    return VariacaoPreco(
        tendencia=TendenciaPreco.MAIS_CARO,
        preco_atual_centavos=atual,
        ultimo_preco_centavos=ultimo,
        diferenca_centavos=diferenca,
        percentual_variacao=percentual,
        mensagem=f"{perc_fmt}% mais caro que o último ({ultimo_fmt})",
        cor_hex=STATUS_ALERTA,
    )


__all__ = [
    "COR_PRECO_IGUAL",
    "ErroHistoricoPreco",
    "TendenciaPreco",
    "VariacaoPreco",
    "avaliar_variacao_preco",
]
