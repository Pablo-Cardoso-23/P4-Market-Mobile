"""Design System Dark Mode futurista em Flet para o P4 Market."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Final

import flet as ft

from core.config import (
    BG_PRINCIPAL,
    BORDA_SUTIL,
    ROXO_NEON,
    ROXO_PRIMARIO,
    STATUS_ALERTA,
    STATUS_ECONOMIA,
    STATUS_LIMITE,
    SUPERFICIE_CARD,
)

# Tokens complementares de texto e elevacao para alto contraste em Dark Mode
TEXTO_PRIMARIO: Final[str] = "#F5F0FF"
TEXTO_SECUNDARIO: Final[str] = "#B7ABC9"
TEXTO_TERCIARIO: Final[str] = "#7E7096"
SUPERFICIE_ELEVADA: Final[str] = "#221933"

# Espacamento e ergonomia mobile (alvos confortaveis para uso com uma mao)
ESPACAMENTO_XS: Final[int] = 4
ESPACAMENTO_SM: Final[int] = 8
ESPACAMENTO_MD: Final[int] = 16
ESPACAMENTO_LG: Final[int] = 24
ESPACAMENTO_XL: Final[int] = 32

RAIO_CARD: Final[int] = 16
RAIO_BOTAO: Final[int] = 14
RAIO_CHIP: Final[int] = 12
RAIO_CAMPO: Final[int] = 12

ALTURA_ALVO_TOQUE_MINIMA: Final[int] = 48
ALTURA_BOTAO_PRIMARIO: Final[int] = 52

# Escala tipografica mobile
TAMANHO_VALOR_DESTAQUE: Final[int] = 28
TAMANHO_TITULO_TELA: Final[int] = 22
TAMANHO_TITULO_SECAO: Final[int] = 18
TAMANHO_SUBTITULO: Final[int] = 15
TAMANHO_CORPO: Final[int] = 14
TAMANHO_LEGENDA: Final[int] = 12

ESTILO_VALOR_DESTAQUE: Final[ft.TextStyle] = ft.TextStyle(
    size=TAMANHO_VALOR_DESTAQUE,
    weight=ft.FontWeight.BOLD,
    color=TEXTO_PRIMARIO,
)

ESTILO_TITULO_TELA: Final[ft.TextStyle] = ft.TextStyle(
    size=TAMANHO_TITULO_TELA,
    weight=ft.FontWeight.BOLD,
    color=TEXTO_PRIMARIO,
)

ESTILO_TITULO_SECAO: Final[ft.TextStyle] = ft.TextStyle(
    size=TAMANHO_TITULO_SECAO,
    weight=ft.FontWeight.W_600,
    color=TEXTO_PRIMARIO,
)

ESTILO_CORPO: Final[ft.TextStyle] = ft.TextStyle(
    size=TAMANHO_CORPO,
    weight=ft.FontWeight.NORMAL,
    color=TEXTO_PRIMARIO,
)

ESTILO_LEGENDA: Final[ft.TextStyle] = ft.TextStyle(
    size=TAMANHO_LEGENDA,
    weight=ft.FontWeight.NORMAL,
    color=TEXTO_SECUNDARIO,
)

_MAPA_ICONES_GAMIFICACAO: Final[dict[str, ft.IconData]] = {
    "trophy": ft.Icons.EMOJI_EVENTS,
    "verified": ft.Icons.VERIFIED,
    "trending_up": ft.Icons.TRENDING_UP,
    "insights": ft.Icons.INSIGHTS,
}


def obter_tema_flet() -> ft.Theme:
    """Constroi o tema Dark Mode futurista baseado na paleta de core/config.py.

    Returns:
        Instancia de ft.Theme configurada para aplicacao na Page do Flet.
    """
    return ft.Theme(
        color_scheme_seed=ROXO_NEON,
        use_material3=True,
        scaffold_bgcolor=BG_PRINCIPAL,
        card_bgcolor=SUPERFICIE_CARD,
        divider_color=BORDA_SUTIL,
        color_scheme=ft.ColorScheme(
            primary=ROXO_NEON,
            on_primary=TEXTO_PRIMARIO,
            secondary=ROXO_PRIMARIO,
            on_secondary=TEXTO_PRIMARIO,
            surface=SUPERFICIE_CARD,
            on_surface=TEXTO_PRIMARIO,
            on_surface_variant=TEXTO_SECUNDARIO,
            outline=BORDA_SUTIL,
            error=STATUS_LIMITE,
            on_error=TEXTO_PRIMARIO,
        ),
    )


def gradiente_primario() -> ft.LinearGradient:
    """Retorna o degrade roxo neon padrao da marca (#520075 -> #9D00FF).

    Returns:
        Instancia de ft.LinearGradient em diagonal para botoes e cabecalhos.
    """
    return ft.LinearGradient(
        begin=ft.Alignment.TOP_LEFT,
        end=ft.Alignment.BOTTOM_RIGHT,
        colors=[ROXO_PRIMARIO, ROXO_NEON],
    )


def obter_decoracao_card(borda_cor: str | None = None) -> dict[str, Any]:
    """Retorna dicionario de propriedades padronizadas para cards Dark Mode.

    Args:
        borda_cor: Cor hexadecimal opcional para destacar a borda do card.
            Quando omitida, utiliza BORDA_SUTIL.

    Returns:
        Dicionario de argumentos nomeados compativeis com ft.Container.
    """
    cor_borda_efetiva = borda_cor if borda_cor is not None else BORDA_SUTIL
    return {
        "bgcolor": SUPERFICIE_CARD,
        "border": ft.Border.all(1, cor_borda_efetiva),
        "border_radius": ft.BorderRadius.all(RAIO_CARD),
        "padding": ft.Padding.all(ESPACAMENTO_MD),
    }


def criar_card(
    conteudo: ft.Control,
    borda_cor: str | None = None,
    padding: ft.Padding | int | None = None,
    on_click: Callable[..., Any] | None = None,
) -> ft.Container:
    """Cria um ft.Container padronizado com cantos arredondados e borda sutil.

    Args:
        conteudo: Controle Flet interno exibido no card.
        borda_cor: Cor opcional da borda (padrao BORDA_SUTIL).
        padding: Espacamento interno customizado em ft.Padding ou inteiro.
        on_click: Callback opcional para tornar o card clicavel.

    Returns:
        Instancia de ft.Container estilizada pelo Design System.
    """
    decoracao = obter_decoracao_card(borda_cor=borda_cor)
    if padding is not None:
        decoracao["padding"] = (
            ft.Padding.all(padding) if isinstance(padding, int) else padding
        )
    return ft.Container(
        content=conteudo,
        on_click=on_click,
        **decoracao,
    )


def obter_borda_campo_texto(
    cor_padrao: str = BORDA_SUTIL,
    cor_foco: str = ROXO_NEON,
    cor_erro: str = STATUS_LIMITE,
    raio: int = RAIO_CAMPO,
) -> dict[ft.ControlState, ft.InputBorder]:
    """Retorna mapa de bordas por estado para ft.TextField no Flet 1.1.4.

    Args:
        cor_padrao: Cor hexadecimal da borda no estado padrao.
        cor_foco: Cor hexadecimal da borda quando o campo esta focado.
        cor_erro: Cor hexadecimal da borda quando ha erro de validacao.
        raio: Raio de arredondamento dos cantos da borda em pixels.

    Returns:
        Dicionario mapeando ControlState (DEFAULT, FOCUSED, ERROR) para
        OutlineInputBorder compativel com ft.TextField(border=...).
    """
    raio_borda = ft.BorderRadius.all(raio)
    return {
        ft.ControlState.DEFAULT: ft.OutlineInputBorder(
            border_radius=raio_borda,
            side=ft.BorderSide(width=1, color=cor_padrao),
        ),
        ft.ControlState.FOCUSED: ft.OutlineInputBorder(
            border_radius=raio_borda,
            side=ft.BorderSide(width=1.5, color=cor_foco),
        ),
        ft.ControlState.ERROR: ft.OutlineInputBorder(
            border_radius=raio_borda,
            side=ft.BorderSide(width=1.5, color=cor_erro),
        ),
    }


def mapear_icone_gamificacao(icone_chave: str) -> ft.IconData:
    """Mapeia chaves semanticas de services/gamificacao.py para icones Flet.

    Args:
        icone_chave: Identificador textual retornado pelo motor de gamificacao
            (ex.: 'trophy', 'verified', 'trending_up', 'insights').

    Returns:
        IconData nativo correspondente do Flet.
    """
    chave_normalizada = icone_chave.strip().lower()
    return _MAPA_ICONES_GAMIFICACAO.get(chave_normalizada, ft.Icons.STAR)


__all__ = [
    "ALTURA_ALVO_TOQUE_MINIMA",
    "ALTURA_BOTAO_PRIMARIO",
    "BG_PRINCIPAL",
    "BORDA_SUTIL",
    "ESPACAMENTO_LG",
    "ESPACAMENTO_MD",
    "ESPACAMENTO_SM",
    "ESPACAMENTO_XL",
    "ESPACAMENTO_XS",
    "ESTILO_CORPO",
    "ESTILO_LEGENDA",
    "ESTILO_TITULO_SECAO",
    "ESTILO_TITULO_TELA",
    "ESTILO_VALOR_DESTAQUE",
    "RAIO_BOTAO",
    "RAIO_CAMPO",
    "RAIO_CARD",
    "RAIO_CHIP",
    "ROXO_NEON",
    "ROXO_PRIMARIO",
    "STATUS_ALERTA",
    "STATUS_ECONOMIA",
    "STATUS_LIMITE",
    "SUPERFICIE_CARD",
    "SUPERFICIE_ELEVADA",
    "TAMANHO_CORPO",
    "TAMANHO_LEGENDA",
    "TAMANHO_SUBTITULO",
    "TAMANHO_TITULO_SECAO",
    "TAMANHO_TITULO_TELA",
    "TAMANHO_VALOR_DESTAQUE",
    "TEXTO_PRIMARIO",
    "TEXTO_SECUNDARIO",
    "TEXTO_TERCIARIO",
    "criar_card",
    "gradiente_primario",
    "mapear_icone_gamificacao",
    "obter_borda_campo_texto",
    "obter_decoracao_card",
    "obter_tema_flet",
]
