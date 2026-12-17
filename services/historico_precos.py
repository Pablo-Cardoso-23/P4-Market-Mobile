"""Servico puro de avaliacao de variacao de precos em relacao ao historico."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from enum import StrEnum
from typing import Final

from core.config import STATUS_ALERTA, STATUS_ECONOMIA
from models.item import (
    ErroValidacaoDominio,
    RegistroPrecoProduto,
    TipoUnidadeItem,
)
from services.calculadora import formatar_brl

_ZERO: Final[Decimal] = Decimal("0")
_UM: Final[Decimal] = Decimal("1")
_CEM: Final[Decimal] = Decimal("100")
_UMA_CASA: Final[Decimal] = Decimal("0.1")
_QUATRO_CASAS: Final[Decimal] = Decimal("0.0001")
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


@dataclass(frozen=True, slots=True)
class PontoEvolucaoPreco:
    """Ponto cronologico da evolucao de preco de um produto com barra proporcional."""

    registro: RegistroPrecoProduto
    proporcao_barra: Decimal
    variacao_anterior: VariacaoPreco | None


@dataclass(frozen=True, slots=True)
class ResumoEvolucaoPreco:
    """Agregacao estatistica completa e serie temporal de inflacao pessoal do produto."""

    nome_produto: str
    unidade_predominante: TipoUnidadeItem
    total_registros: int
    menor_preco_centavos: int
    maior_preco_centavos: int
    preco_medio_centavos: int
    primeiro_preco_centavos: int
    ultimo_preco_centavos: int
    melhor_estabelecimento: str | None
    variacao_acumulada: VariacaoPreco | None
    pontos: tuple[PontoEvolucaoPreco, ...]


def _determinar_unidade_predominante(
    registros: list[RegistroPrecoProduto],
) -> TipoUnidadeItem:
    """Retorna a unidade mais frequente na serie (desempatando pela mais recente)."""
    contagem_kg = sum(
        1 for r in registros if r.unidade == TipoUnidadeItem.QUILOGRAMA
    )
    contagem_un = len(registros) - contagem_kg
    if contagem_kg > contagem_un:
        return TipoUnidadeItem.QUILOGRAMA
    if contagem_un > contagem_kg:
        return TipoUnidadeItem.UNIDADE
    return registros[-1].unidade


def analisar_evolucao_preco(
    registros: list[RegistroPrecoProduto],
) -> ResumoEvolucaoPreco | None:
    """Calcula estatisticas, inflacao acumulada e pontos proporcionais de um produto.

    Args:
        registros: Lista cronologica (antigo -> recente) de RegistroPrecoProduto.

    Returns:
        ResumoEvolucaoPreco com metricas em Decimal (ROUND_HALF_UP), ou None
        caso a lista de registros esteja vazia.
    """
    if not isinstance(registros, list):
        raise ErroHistoricoPreco(
            "O parametro 'registros' deve ser uma lista de RegistroPrecoProduto."
        )
    if not registros:
        return None

    for item in registros:
        if not isinstance(item, RegistroPrecoProduto):
            raise ErroHistoricoPreco(
                "Todos os elementos de 'registros' devem ser RegistroPrecoProduto."
            )

    total_registros = len(registros)
    precos = [r.preco_unitario_centavos for r in registros]
    menor_preco = min(precos)
    maior_preco = max(precos)
    preco_medio = int(
        (Decimal(sum(precos)) / Decimal(total_registros)).quantize(
            _UM, rounding=ROUND_HALF_UP
        )
    )
    primeiro_preco = registros[0].preco_unitario_centavos
    ultimo_preco = registros[-1].preco_unitario_centavos

    melhor_estabelecimento: str | None = None
    for reg_reverso in reversed(registros):
        if (
            reg_reverso.preco_unitario_centavos == menor_preco
            and reg_reverso.estabelecimento is not None
        ):
            melhor_estabelecimento = reg_reverso.estabelecimento
            break

    variacao_acumulada: VariacaoPreco | None = None
    if total_registros >= 2:
        variacao_acumulada = avaliar_variacao_preco(
            preco_atual_centavos=ultimo_preco,
            ultimo_preco_centavos=primeiro_preco,
        )

    maior_dec = Decimal(maior_preco)
    pontos: list[PontoEvolucaoPreco] = []
    for indice, reg in enumerate(registros):
        proporcao = min(
            max(Decimal(reg.preco_unitario_centavos) / maior_dec, _ZERO),
            _UM,
        ).quantize(_QUATRO_CASAS, rounding=ROUND_HALF_UP)
        variacao_ant = (
            None
            if indice == 0
            else avaliar_variacao_preco(
                preco_atual_centavos=reg.preco_unitario_centavos,
                ultimo_preco_centavos=registros[indice - 1].preco_unitario_centavos,
            )
        )
        pontos.append(
            PontoEvolucaoPreco(
                registro=reg,
                proporcao_barra=proporcao,
                variacao_anterior=variacao_ant,
            )
        )

    return ResumoEvolucaoPreco(
        nome_produto=registros[-1].nome,
        unidade_predominante=_determinar_unidade_predominante(registros),
        total_registros=total_registros,
        menor_preco_centavos=menor_preco,
        maior_preco_centavos=maior_preco,
        preco_medio_centavos=preco_medio,
        primeiro_preco_centavos=primeiro_preco,
        ultimo_preco_centavos=ultimo_preco,
        melhor_estabelecimento=melhor_estabelecimento,
        variacao_acumulada=variacao_acumulada,
        pontos=tuple(pontos),
    )


def formatar_inflacao_acumulada(
    resumo: ResumoEvolucaoPreco,
) -> tuple[str, str]:
    """Formata titulo e subtitulo de inflacao pessoal em % e R$ para exibicao.

    Args:
        resumo: ResumoEvolucaoPreco calculado por analisar_evolucao_preco.

    Returns:
        Tupla (titulo_curto, descricao_detalhada) sem acoplamento com UI.
    """
    sufixo_un = (
        "/kg"
        if resumo.unidade_predominante == TipoUnidadeItem.QUILOGRAMA
        else ""
    )
    if resumo.variacao_acumulada is None:
        preco_unico = f"{formatar_brl(resumo.ultimo_preco_centavos)}{sufixo_un}"
        return (
            "Apenas 1 registro salvo até o momento",
            f"Preço inicial registrado em {preco_unico}. Salve novas compras para acompanhar a variação.",
        )

    var = resumo.variacao_acumulada
    perc_fmt = f"{var.percentual_variacao:.1f}".replace(".", ",")
    dif_fmt = formatar_brl(var.diferenca_centavos)
    primeiro_fmt = f"{formatar_brl(resumo.primeiro_preco_centavos)}{sufixo_un}"
    ultimo_fmt = f"{formatar_brl(resumo.ultimo_preco_centavos)}{sufixo_un}"

    if var.tendencia == TendenciaPreco.MAIS_BARATO:
        return (
            f"Queda acumulada de {perc_fmt}% (-{dif_fmt}{sufixo_un})",
            f"De {primeiro_fmt} na 1ª compra para {ultimo_fmt} na última.",
        )
    if var.tendencia == TendenciaPreco.MAIS_CARO:
        return (
            f"Alta acumulada de {perc_fmt}% (+{dif_fmt}{sufixo_un})",
            f"De {primeiro_fmt} na 1ª compra para {ultimo_fmt} na última.",
        )
    return (
        "Preço estável (0,0% de variação acumulada)",
        f"Manteve {ultimo_fmt} entre a 1ª e a última compra registrada.",
    )


__all__ = [
    "COR_PRECO_IGUAL",
    "ErroHistoricoPreco",
    "PontoEvolucaoPreco",
    "ResumoEvolucaoPreco",
    "TendenciaPreco",
    "VariacaoPreco",
    "analisar_evolucao_preco",
    "avaliar_variacao_preco",
    "formatar_inflacao_acumulada",
]
