"""Modelos de dominio do P4 Market."""

from models.configuracao import (
    ErroValidacaoConfiguracao,
    LIMIARES_ALERTA_SUGERIDOS,
    LIMIAR_ALERTA_MAXIMO,
    LIMIAR_ALERTA_MINIMO,
    ModoTema,
    PreferenciasApp,
    validar_limiar_alerta,
)

__all__ = [
    "ErroValidacaoConfiguracao",
    "LIMIARES_ALERTA_SUGERIDOS",
    "LIMIAR_ALERTA_MAXIMO",
    "LIMIAR_ALERTA_MINIMO",
    "ModoTema",
    "PreferenciasApp",
    "validar_limiar_alerta",
]
