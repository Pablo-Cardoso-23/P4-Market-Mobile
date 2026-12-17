"""Modelos de dominio para preferencias e configuracoes do aplicativo."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Final

from core.config import LIMIAR_ALERTA_ORCAMENTO
from models.item import ErroValidacaoDominio

LIMIAR_ALERTA_MINIMO: Final[Decimal] = Decimal("0.50")
LIMIAR_ALERTA_MAXIMO: Final[Decimal] = Decimal("0.95")
LIMIARES_ALERTA_SUGERIDOS: Final[tuple[Decimal, ...]] = (
    Decimal("0.70"),
    Decimal("0.75"),
    Decimal("0.80"),
    Decimal("0.85"),
    Decimal("0.90"),
)


class ErroValidacaoConfiguracao(ErroValidacaoDominio):
    """Excecao lancada quando uma preferencia ou configuracao e invalida."""


class ModoTema(StrEnum):
    """Modos de aparencia suportados pelo P4 Market."""

    SISTEMA = "sistema"
    ESCURO = "escuro"
    CLARO = "claro"


def validar_limiar_alerta(limiar: object) -> Decimal:
    """Valida que o limiar de alerta e um Decimal dentro de [0.50, 0.95]."""
    if isinstance(limiar, bool) or not isinstance(limiar, Decimal):
        raise ErroValidacaoConfiguracao(
            "O limiar de alerta deve ser informado como Decimal."
        )
    if limiar < LIMIAR_ALERTA_MINIMO or limiar > LIMIAR_ALERTA_MAXIMO:
        raise ErroValidacaoConfiguracao(
            "O limiar de alerta deve estar entre 50% (0.50) e 95% (0.95)."
        )
    return limiar


@dataclass(frozen=True, slots=True)
class PreferenciasApp:
    """Preferencias persistidas do usuario para tema e alerta de orcamento."""

    modo_tema: ModoTema = ModoTema.SISTEMA
    limiar_alerta_orcamento: Decimal = LIMIAR_ALERTA_ORCAMENTO

    def __post_init__(self) -> None:
        if not isinstance(self.modo_tema, ModoTema):
            try:
                modo_convertido = ModoTema(str(self.modo_tema).strip().lower())
            except ValueError as erro:
                raise ErroValidacaoConfiguracao(
                    f"Modo de tema invalido: {self.modo_tema!r}."
                ) from erro
            object.__setattr__(self, "modo_tema", modo_convertido)

        limiar_validado = validar_limiar_alerta(self.limiar_alerta_orcamento)
        object.__setattr__(self, "limiar_alerta_orcamento", limiar_validado)


__all__ = [
    "ErroValidacaoConfiguracao",
    "LIMIARES_ALERTA_SUGERIDOS",
    "LIMIAR_ALERTA_MAXIMO",
    "LIMIAR_ALERTA_MINIMO",
    "ModoTema",
    "PreferenciasApp",
    "validar_limiar_alerta",
]
