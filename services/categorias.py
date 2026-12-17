"""Servico puro de rotulagem e Raio-X analitico de gastos por categoria."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Final

from models.item import (
    CategoriaItem,
    ErroValidacaoDominio,
    ItemCompra,
    converter_categoria_item,
)

_ZERO: Final[Decimal] = Decimal("0")
_UM: Final[Decimal] = Decimal("1")
_CEM: Final[Decimal] = Decimal("100")
_UMA_CASA: Final[Decimal] = Decimal("0.1")
_QUATRO_CASAS: Final[Decimal] = Decimal("0.0001")

_ROTULOS_CATEGORIA: Final[dict[CategoriaItem, str]] = {
    CategoriaItem.MERCEARIA: "Mercearia",
    CategoriaItem.ACOUGUE: "Açougue",
    CategoriaItem.HORTIFRUTI: "Hortifruti",
    CategoriaItem.LATICINIOS: "Laticínios",
    CategoriaItem.PADARIA: "Padaria",
    CategoriaItem.BEBIDAS: "Bebidas",
    CategoriaItem.LIMPEZA: "Limpeza",
    CategoriaItem.HIGIENE: "Higiene",
    CategoriaItem.OUTROS: "Outros",
}


class ErroCategoriaAnalitica(ErroValidacaoDominio):
    """Excecao lancada quando entradas invalidas sao passadas ao servico de categorias."""


def obter_rotulo_categoria(categoria: CategoriaItem) -> str:
    """Retorna o rotulo legivel em PT-BR com acentuacao para uma CategoriaItem."""
    cat = converter_categoria_item(categoria)
    return _ROTULOS_CATEGORIA[cat]


def formatar_percentual_categoria_pt_br(percentual: Decimal) -> str:
    """Formata um percentual Decimal com 1 casa decimal e virgula PT-BR (ex.: '32,5%')."""
    if isinstance(percentual, bool) or not isinstance(percentual, Decimal):
        raise ErroCategoriaAnalitica(
            "O percentual da categoria deve ser informado como Decimal."
        )
    arredondado = percentual.quantize(_UMA_CASA, rounding=ROUND_HALF_UP)
    return f"{str(arredondado).replace('.', ',')}%"


@dataclass(frozen=True, slots=True)
class ItemRaioXCategoria:
    """Agregacao financeira e proporcional de uma categoria no periodo analisado."""

    categoria: CategoriaItem
    rotulo: str
    total_centavos: int
    percentual: Decimal
    proporcao_barra: Decimal
    quantidade_itens: int


def calcular_raiox_categorias(
    itens: list[ItemCompra],
) -> list[ItemRaioXCategoria]:
    """Agrupa gastos por categoria e calcula participacao percentual em Decimal.

    Args:
        itens: Lista de ItemCompra pertencentes as sessoes filtradas.

    Returns:
        Lista de ItemRaioXCategoria ordenada do maior para o menor gasto
        (com desempate alfabetico pelo rotulo). Retorna lista vazia se nao
        houver itens ou se a soma total for zero.
    """
    if not isinstance(itens, list):
        raise ErroCategoriaAnalitica(
            "O parametro 'itens' deve ser uma lista de ItemCompra."
        )
    if not itens:
        return []

    totais_por_cat: dict[CategoriaItem, int] = {}
    contagem_por_cat: dict[CategoriaItem, int] = {}

    for item in itens:
        if not isinstance(item, ItemCompra):
            raise ErroCategoriaAnalitica(
                "Todos os elementos de 'itens' devem ser instancias de ItemCompra."
            )
        cat = item.categoria
        totais_por_cat[cat] = totais_por_cat.get(cat, 0) + item.subtotal_centavos
        contagem_por_cat[cat] = contagem_por_cat.get(cat, 0) + 1

    soma_geral = sum(totais_por_cat.values())
    if soma_geral <= 0:
        return []

    categorias_com_gasto = [
        (cat, total) for cat, total in totais_por_cat.items() if total > 0
    ]
    if not categorias_com_gasto:
        return []

    maior_gasto = max(total for _, total in categorias_com_gasto)
    soma_dec = Decimal(soma_geral)
    maior_dec = Decimal(maior_gasto)

    resultado: list[ItemRaioXCategoria] = []
    for cat, total_cat in categorias_com_gasto:
        rotulo = obter_rotulo_categoria(cat)
        total_dec = Decimal(total_cat)
        percentual = ((total_dec * _CEM) / soma_dec).quantize(
            _UMA_CASA, rounding=ROUND_HALF_UP
        )
        proporcao = min(
            max(total_dec / maior_dec, _ZERO),
            _UM,
        ).quantize(_QUATRO_CASAS, rounding=ROUND_HALF_UP)
        resultado.append(
            ItemRaioXCategoria(
                categoria=cat,
                rotulo=rotulo,
                total_centavos=total_cat,
                percentual=percentual,
                proporcao_barra=proporcao,
                quantidade_itens=contagem_por_cat[cat],
            )
        )

    resultado.sort(key=lambda r: (-r.total_centavos, r.rotulo))
    return resultado


__all__ = [
    "ErroCategoriaAnalitica",
    "ItemRaioXCategoria",
    "calcular_raiox_categorias",
    "formatar_percentual_categoria_pt_br",
    "obter_rotulo_categoria",
]
