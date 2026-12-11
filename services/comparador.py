"""Servico puro de comparacao de embalagens por preco unitario normalizado."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from enum import StrEnum
from typing import Final

from models.item import ErroValidacaoDominio
from services.calculadora import formatar_brl

_ZERO: Final[Decimal] = Decimal("0")
_CEM: Final[Decimal] = Decimal("100")
_DUAS_CASAS: Final[Decimal] = Decimal("0.01")
_UMA_CASA: Final[Decimal] = Decimal("0.1")


class ErroComparacaoInvalida(ErroValidacaoDominio):
    """Excecao lancada quando opcoes ou unidades de comparacao sao invalidas."""


class UnidadeMedida(StrEnum):
    """Unidades de medida suportadas pelo comparador de embalagens."""

    G = "G"
    KG = "KG"
    ML = "ML"
    L = "L"
    UN = "UN"


_METADADOS_UNIDADE: Final[dict[UnidadeMedida, tuple[str, Decimal, str]]] = {
    UnidadeMedida.G: ("MASSA", Decimal("0.001"), "kg"),
    UnidadeMedida.KG: ("MASSA", Decimal("1"), "kg"),
    UnidadeMedida.ML: ("VOLUME", Decimal("0.001"), "L"),
    UnidadeMedida.L: ("VOLUME", Decimal("1"), "L"),
    UnidadeMedida.UN: ("CONTAGEM", Decimal("1"), "un"),
}


def _validar_unidade(valor: object) -> UnidadeMedida:
    """Valida e normaliza o valor para UnidadeMedida."""
    if isinstance(valor, UnidadeMedida):
        return valor
    if isinstance(valor, str):
        try:
            return UnidadeMedida(valor.strip().upper())
        except ValueError as erro:
            raise ErroComparacaoInvalida(
                f"Unidade de medida desconhecida: '{valor}'."
            ) from erro
    raise ErroComparacaoInvalida(
        "A unidade deve ser uma instancia de UnidadeMedida."
    )


@dataclass(frozen=True, slots=True)
class OpcaoProduto:
    """Representacao imutavel e validada de uma opcao de embalagem na gondola."""

    rotulo: str
    preco_centavos: int
    quantidade: Decimal
    unidade: UnidadeMedida

    def __post_init__(self) -> None:
        """Valida rotulo, preco positivo em centavos, quantidade Decimal e unidade."""
        if not isinstance(self.rotulo, str) or not self.rotulo.strip():
            raise ErroComparacaoInvalida(
                "O rotulo da opcao de produto nao pode ser vazio."
            )
        object.__setattr__(self, "rotulo", self.rotulo.strip())

        if isinstance(self.preco_centavos, bool) or not isinstance(
            self.preco_centavos, int
        ):
            raise ErroComparacaoInvalida(
                "O preco da opcao deve ser um inteiro em centavos."
            )
        if self.preco_centavos <= 0:
            raise ErroComparacaoInvalida(
                "O preco da opcao deve ser maior que zero centavos."
            )

        if isinstance(self.quantidade, (float, bool)) or not isinstance(
            self.quantidade, Decimal
        ):
            raise ErroComparacaoInvalida(
                "A quantidade deve ser um numero Decimal (uso de float e proibido)."
            )
        if not self.quantidade.is_finite() or self.quantidade <= _ZERO:
            raise ErroComparacaoInvalida(
                "A quantidade da embalagem deve ser finita e maior que zero."
            )

        unidade_validada = _validar_unidade(self.unidade)
        object.__setattr__(self, "unidade", unidade_validada)


@dataclass(frozen=True, slots=True)
class ResultadoComparacao:
    """Resultado imutavel da comparacao entre duas embalagens normalizadas."""

    vencedora: str | None
    preco_base_a: Decimal
    preco_base_b: Decimal
    rotulo_unidade_base: str
    percentual_economia: Decimal
    resumo_texto: str


def comparar_opcoes(
    opcao_a: OpcaoProduto,
    opcao_b: OpcaoProduto,
) -> ResultadoComparacao:
    """Compara duas embalagens da mesma familia de unidades usando Decimal.

    Normaliza ambas as opcoes para a unidade base da familia ('kg' para massa,
    'L' para volume e 'un' para contagem) e determina a opcao mais economica.

    Args:
        opcao_a: Primeira embalagem avaliada (Opcao A).
        opcao_b: Segunda embalagem avaliada (Opcao B).

    Returns:
        ResultadoComparacao com precos normalizados, vencedora e percentual de economia.
    """
    if not isinstance(opcao_a, OpcaoProduto) or not isinstance(
        opcao_b, OpcaoProduto
    ):
        raise ErroComparacaoInvalida(
            "Ambas as opcoes devem ser instancias validas de OpcaoProduto."
        )

    familia_a, fator_a, rotulo_base_a = _METADADOS_UNIDADE[opcao_a.unidade]
    familia_b, fator_b, _rotulo_base_b = _METADADOS_UNIDADE[opcao_b.unidade]

    if familia_a != familia_b:
        raise ErroComparacaoInvalida(
            f"Unidades incompativeis para comparacao: "
            f"{opcao_a.unidade.value} e {opcao_b.unidade.value}."
        )

    quantidade_base_a = opcao_a.quantidade * fator_a
    quantidade_base_b = opcao_b.quantidade * fator_b

    preco_reais_a = Decimal(opcao_a.preco_centavos) / _CEM
    preco_reais_b = Decimal(opcao_b.preco_centavos) / _CEM

    preco_exato_a = preco_reais_a / quantidade_base_a
    preco_exato_b = preco_reais_b / quantidade_base_b

    preco_base_a = preco_exato_a.quantize(_DUAS_CASAS, rounding=ROUND_HALF_UP)
    preco_base_b = preco_exato_b.quantize(_DUAS_CASAS, rounding=ROUND_HALF_UP)

    if preco_exato_a == preco_exato_b:
        return ResultadoComparacao(
            vencedora=None,
            preco_base_a=preco_base_a,
            preco_base_b=preco_base_b,
            rotulo_unidade_base=rotulo_base_a,
            percentual_economia=Decimal("0.0"),
            resumo_texto=(
                f"Empate exato: ambas custam {formatar_brl(preco_base_a)} "
                f"por {rotulo_base_a}."
            ),
        )

    if preco_exato_a < preco_exato_b:
        vencedora = "A"
        rotulo_vencedora = opcao_a.rotulo
        mais_barata = preco_exato_a
        mais_cara = preco_exato_b
    else:
        vencedora = "B"
        rotulo_vencedora = opcao_b.rotulo
        mais_barata = preco_exato_b
        mais_cara = preco_exato_a

    percentual_economia = (
        ((mais_cara - mais_barata) / mais_cara) * _CEM
    ).quantize(_UMA_CASA, rounding=ROUND_HALF_UP)

    percentual_formatado = f"{percentual_economia:.1f}".replace(".", ",")
    resumo_texto = (
        f"{rotulo_vencedora} compensa mais: "
        f"{percentual_formatado}% mais barata por {rotulo_base_a}"
    )

    return ResultadoComparacao(
        vencedora=vencedora,
        preco_base_a=preco_base_a,
        preco_base_b=preco_base_b,
        rotulo_unidade_base=rotulo_base_a,
        percentual_economia=percentual_economia,
        resumo_texto=resumo_texto,
    )


__all__ = [
    "ErroComparacaoInvalida",
    "OpcaoProduto",
    "ResultadoComparacao",
    "UnidadeMedida",
    "comparar_opcoes",
]
