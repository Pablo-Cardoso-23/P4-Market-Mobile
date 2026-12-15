"""Modelos de dominio e validacoes para sessoes de compra e resumos analiticos."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from enum import StrEnum
from typing import Final

from core.config import LIMIAR_ALERTA_ORCAMENTO, LIMIAR_LIMITE_ORCAMENTO
from models.item import ErroValidacaoDominio, ItemCompra

TAMANHO_MAXIMO_ESTABELECIMENTO: Final[int] = 80


class ErroValidacaoSessao(ErroValidacaoDominio):
    """Excecao lancada quando os atributos de uma sessao ou resumo sao invalidos."""


class StatusSessao(StrEnum):
    """Estados do ciclo de vida de uma sessao de compras."""

    EM_ANDAMENTO = "EM_ANDAMENTO"
    SALVA = "SALVA"
    DESCARTADA = "DESCARTADA"


def _validar_inteiro_sessao(valor: object, nome_campo: str) -> int:
    """Garante que o campo seja um int puro (rejeitando bool e float)."""
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise ErroValidacaoSessao(
            f"O campo '{nome_campo}' deve ser um numero inteiro valido."
        )
    return valor


def _validar_data_iso8601(valor: object, nome_campo: str) -> str:
    """Valida se o texto informado corresponde a uma data/hora ISO-8601 valida."""
    if not isinstance(valor, str) or not valor.strip():
        raise ErroValidacaoSessao(
            f"O campo '{nome_campo}' deve ser uma string ISO-8601 nao vazia."
        )
    texto = valor.strip()
    try:
        datetime.fromisoformat(texto)
    except ValueError as erro:
        raise ErroValidacaoSessao(
            f"O campo '{nome_campo}' nao esta em formato ISO-8601 valido: '{valor}'."
        ) from erro
    return texto


def _converter_status_sessao(valor: object) -> StatusSessao:
    """Converte e valida um valor para o enum StatusSessao."""
    if isinstance(valor, StatusSessao):
        return valor
    if isinstance(valor, str):
        try:
            return StatusSessao(valor.strip())
        except ValueError as erro:
            raise ErroValidacaoSessao(
                f"Status de sessao invalido: '{valor}'."
            ) from erro
    raise ErroValidacaoSessao(
        "O status da sessao deve ser uma instancia de StatusSessao."
    )


def normalizar_estabelecimento(valor: object) -> str | None:
    """Valida e normaliza o nome opcional do estabelecimento da compra.

    Strings vazias ou compostas apenas por espacos sao normalizadas para None.
    """
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise ErroValidacaoSessao(
            "O nome do estabelecimento deve ser texto ou None."
        )
    limpo = " ".join(valor.strip().split())
    if not limpo:
        return None
    if len(limpo) > TAMANHO_MAXIMO_ESTABELECIMENTO:
        raise ErroValidacaoSessao(
            "O nome do estabelecimento deve ter no maximo "
            f"{TAMANHO_MAXIMO_ESTABELECIMENTO} caracteres."
        )
    return limpo


@dataclass(frozen=True, slots=True)
class SessaoCompra:
    """Representacao imutavel e validada de uma sessao de compras no supermercado."""

    data_inicio: str
    status: StatusSessao = StatusSessao.EM_ANDAMENTO
    total_gasto_centavos: int = 0
    total_economizado_centavos: int = 0
    limite_centavos: int | None = None
    data_fim: str | None = None
    id: int | None = None
    estabelecimento: str | None = None
    ajuste_caixa_centavos: int = 0

    def __post_init__(self) -> None:
        """Executa validacoes de integridade nos campos da sessao."""
        inicio_normalizado = _validar_data_iso8601(self.data_inicio, "data_inicio")
        object.__setattr__(self, "data_inicio", inicio_normalizado)

        if self.data_fim is not None:
            fim_normalizado = _validar_data_iso8601(self.data_fim, "data_fim")
            object.__setattr__(self, "data_fim", fim_normalizado)

        status_normalizado = _converter_status_sessao(self.status)
        object.__setattr__(self, "status", status_normalizado)

        gasto = _validar_inteiro_sessao(
            self.total_gasto_centavos, "total_gasto_centavos"
        )
        if gasto < 0:
            raise ErroValidacaoSessao(
                "O total gasto em centavos nao pode ser negativo."
            )

        economizado = _validar_inteiro_sessao(
            self.total_economizado_centavos, "total_economizado_centavos"
        )
        if economizado < 0:
            raise ErroValidacaoSessao(
                "O total economizado em centavos nao pode ser negativo."
            )

        if self.limite_centavos is not None:
            limite = _validar_inteiro_sessao(
                self.limite_centavos, "limite_centavos"
            )
            if limite < 0:
                raise ErroValidacaoSessao(
                    "O limite de orcamento em centavos nao pode ser negativo."
                )

        if self.id is not None:
            id_validado = _validar_inteiro_sessao(self.id, "id")
            if id_validado <= 0:
                raise ErroValidacaoSessao(
                    "O id da sessao deve ser maior que zero."
                )

        estabelecimento_norm = normalizar_estabelecimento(self.estabelecimento)
        object.__setattr__(self, "estabelecimento", estabelecimento_norm)

        _validar_inteiro_sessao(
            self.ajuste_caixa_centavos, "ajuste_caixa_centavos"
        )

    @property
    def total_bruto_centavos(self) -> int:
        """Retorna o valor total bruto sem descontos em centavos."""
        return self.total_gasto_centavos + self.total_economizado_centavos

    @property
    def saldo_orcamento_centavos(self) -> int | None:
        """Retorna o saldo restante do orcamento em centavos, ou None se sem limite."""
        if self.limite_centavos is None:
            return None
        return self.limite_centavos - self.total_gasto_centavos


@dataclass(frozen=True, slots=True)
class ResumoAnalitico:
    """Indicadores financeiros e de orcamento consolidados de uma sessao de compras."""

    total_gasto_centavos: int
    total_economizado_centavos: int
    total_bruto_centavos: int = -1
    quantidade_itens_distintos: int = 0
    quantidade_unidades_total: int = 0
    percentual_economia: Decimal = Decimal("0.00")
    limite_centavos: int | None = None
    saldo_restante_centavos: int | None = None
    proporcao_orcamento_utilizado: Decimal | None = None
    alerta_orcamento_atingido: bool = False
    limite_orcamento_estourado: bool = False

    def __post_init__(self) -> None:
        """Valida consistencia dos indicadores e rejeita uso de float."""
        gasto = _validar_inteiro_sessao(
            self.total_gasto_centavos, "total_gasto_centavos"
        )
        economizado = _validar_inteiro_sessao(
            self.total_economizado_centavos, "total_economizado_centavos"
        )
        if gasto < 0 or economizado < 0:
            raise ErroValidacaoSessao(
                "Os totais financeiros do resumo analitico nao podem ser negativos."
            )

        bruto_esperado = gasto + economizado
        if self.total_bruto_centavos == -1:
            object.__setattr__(self, "total_bruto_centavos", bruto_esperado)
        else:
            bruto = _validar_inteiro_sessao(
                self.total_bruto_centavos, "total_bruto_centavos"
            )
            if bruto != bruto_esperado:
                raise ErroValidacaoSessao(
                    "total_bruto_centavos deve corresponder a "
                    "total_gasto_centavos + total_economizado_centavos."
                )

        itens_distintos = _validar_inteiro_sessao(
            self.quantidade_itens_distintos, "quantidade_itens_distintos"
        )
        unidades_total = _validar_inteiro_sessao(
            self.quantidade_unidades_total, "quantidade_unidades_total"
        )
        if itens_distintos < 0 or unidades_total < 0:
            raise ErroValidacaoSessao(
                "As quantidades do resumo analitico nao podem ser negativas."
            )

        if not isinstance(self.percentual_economia, Decimal) or not (
            self.percentual_economia.is_finite()
        ):
            raise ErroValidacaoSessao(
                "percentual_economia deve ser uma instancia finita de Decimal."
            )
        if self.percentual_economia < Decimal("0"):
            raise ErroValidacaoSessao(
                "percentual_economia nao pode ser negativo."
            )

        if self.limite_centavos is not None:
            limite = _validar_inteiro_sessao(
                self.limite_centavos, "limite_centavos"
            )
            if limite < 0:
                raise ErroValidacaoSessao(
                    "limite_centavos nao pode ser negativo."
                )

        if self.saldo_restante_centavos is not None:
            _validar_inteiro_sessao(
                self.saldo_restante_centavos, "saldo_restante_centavos"
            )

        if self.proporcao_orcamento_utilizado is not None:
            if not isinstance(
                self.proporcao_orcamento_utilizado, Decimal
            ) or not self.proporcao_orcamento_utilizado.is_finite():
                raise ErroValidacaoSessao(
                    "proporcao_orcamento_utilizado deve ser um Decimal finito ou None."
                )
            if self.proporcao_orcamento_utilizado < Decimal("0"):
                raise ErroValidacaoSessao(
                    "proporcao_orcamento_utilizado nao pode ser negativa."
                )

        if not isinstance(self.alerta_orcamento_atingido, bool) or not isinstance(
            self.limite_orcamento_estourado, bool
        ):
            raise ErroValidacaoSessao(
                "Os sinalizadores de orcamento devem ser booleanos."
            )

    @classmethod
    def a_partir_da_sessao(
        cls,
        sessao: SessaoCompra,
        itens: Sequence[ItemCompra] | None = None,
    ) -> ResumoAnalitico:
        """Constroi um resumo analitico completo com precisao Decimal.

        Args:
            sessao: Sessao de compra avaliada.
            itens: Lista opcional de itens da sessao para contagem de volume.

        Returns:
            Instancia validada de ResumoAnalitico.
        """
        lista_itens = list(itens) if itens is not None else []
        qtd_distintos = len(lista_itens)
        qtd_unidades = sum(item.quantidade for item in lista_itens)

        gasto = sessao.total_gasto_centavos
        economizado = sessao.total_economizado_centavos
        bruto = gasto + economizado

        if bruto > 0:
            percentual_economia = (
                (Decimal(economizado) * Decimal("100")) / Decimal(bruto)
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        else:
            percentual_economia = Decimal("0.00")

        limite = sessao.limite_centavos
        saldo_restante: int | None = None
        proporcao_orcamento: Decimal | None = None
        alerta_atingido = False
        limite_estourado = False

        if limite is not None:
            saldo_restante = limite - gasto
            if limite > 0:
                proporcao_orcamento = (
                    Decimal(gasto) / Decimal(limite)
                ).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
                alerta_atingido = proporcao_orcamento >= LIMIAR_ALERTA_ORCAMENTO
                limite_estourado = proporcao_orcamento >= LIMIAR_LIMITE_ORCAMENTO
            elif gasto > 0:
                proporcao_orcamento = LIMIAR_LIMITE_ORCAMENTO
                alerta_atingido = True
                limite_estourado = True
            else:
                proporcao_orcamento = Decimal("0.0000")

        return cls(
            total_gasto_centavos=gasto,
            total_economizado_centavos=economizado,
            total_bruto_centavos=bruto,
            quantidade_itens_distintos=qtd_distintos,
            quantidade_unidades_total=qtd_unidades,
            percentual_economia=percentual_economia,
            limite_centavos=limite,
            saldo_restante_centavos=saldo_restante,
            proporcao_orcamento_utilizado=proporcao_orcamento,
            alerta_orcamento_atingido=alerta_atingido,
            limite_orcamento_estourado=limite_estourado,
        )


__all__ = [
    "ErroValidacaoSessao",
    "ResumoAnalitico",
    "SessaoCompra",
    "StatusSessao",
    "TAMANHO_MAXIMO_ESTABELECIMENTO",
    "normalizar_estabelecimento",
]
