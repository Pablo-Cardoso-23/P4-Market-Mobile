"""Configuracoes globais, caminhos seguros e constantes visuais do P4 Market."""

from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path
from typing import Final

NOME_APLICACAO: Final[str] = "P4 Market"
NOME_ARQUIVO_BANCO: Final[str] = "p4_market.db"

DIRETORIO_RAIZ: Final[Path] = Path(__file__).resolve().parent.parent


def obter_diretorio_dados() -> Path:
    """Resolve o diretorio seguro para armazenamento local offline.

    Prioriza variaveis de ambiente de armazenamento de aplicativo mobile
    (como FLET_APP_STORAGE_DATA no Android/iOS) sem acoplar ao pacote Flet.
    Caso ausentes, utiliza a pasta 'data' na raiz do projeto.
    """
    caminho_ambiente = os.environ.get("P4_MARKET_DATA_DIR") or os.environ.get(
        "FLET_APP_STORAGE_DATA"
    )
    if caminho_ambiente and caminho_ambiente.strip():
        return Path(caminho_ambiente).expanduser().resolve()
    return (DIRETORIO_RAIZ / "data").resolve()


DIRETORIO_DADOS: Final[Path] = obter_diretorio_dados()
DB_PATH: Final[Path] = DIRETORIO_DADOS / NOME_ARQUIVO_BANCO
CAMINHO_BANCO: Final[Path] = DB_PATH

# Paleta de cores (Dark Mode futurista)
BG_PRINCIPAL: Final[str] = "#0D0A14"
SUPERFICIE_CARD: Final[str] = "#181224"
BORDA_SUTIL: Final[str] = "#2E1F47"
ROXO_PRIMARIO: Final[str] = "#520075"
ROXO_NEON: Final[str] = "#9D00FF"
STATUS_ECONOMIA: Final[str] = "#00E676"
STATUS_ALERTA: Final[str] = "#FFB300"
STATUS_LIMITE: Final[str] = "#FF2E63"

# Limiares de orcamento
LIMIAR_ALERTA_ORCAMENTO: Final[Decimal] = Decimal("0.80")
LIMIAR_LIMITE_ORCAMENTO: Final[Decimal] = Decimal("1.00")

__all__ = [
    "BG_PRINCIPAL",
    "BORDA_SUTIL",
    "CAMINHO_BANCO",
    "DB_PATH",
    "DIRETORIO_DADOS",
    "DIRETORIO_RAIZ",
    "LIMIAR_ALERTA_ORCAMENTO",
    "LIMIAR_LIMITE_ORCAMENTO",
    "NOME_APLICACAO",
    "NOME_ARQUIVO_BANCO",
    "ROXO_NEON",
    "ROXO_PRIMARIO",
    "STATUS_ALERTA",
    "STATUS_ECONOMIA",
    "STATUS_LIMITE",
    "SUPERFICIE_CARD",
    "obter_diretorio_dados",
]
