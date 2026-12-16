"""Design System dinamico (Escuro e Claro) em Flet para o P4 Market."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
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
from models.configuracao import ModoTema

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


@dataclass(frozen=True, slots=True)
class PaletaTema:
    """Tokens semanticos de cor para suportar tema escuro e tema claro."""

    eh_escuro: bool
    bg_principal: str
    superficie_card: str
    superficie_elevada: str
    borda_sutil: str
    roxo_primario: str
    roxo_neon: str
    roxo_suave_fundo: str
    texto_principal: str
    texto_secundario: str
    texto_sobre_primaria: str
    status_economia: str
    status_alerta: str
    status_limite: str
    cor_neutra: str


PALETA_ESCURA: Final[PaletaTema] = PaletaTema(
    eh_escuro=True,
    bg_principal=BG_PRINCIPAL,
    superficie_card=SUPERFICIE_CARD,
    superficie_elevada=SUPERFICIE_ELEVADA,
    borda_sutil=BORDA_SUTIL,
    roxo_primario=ROXO_PRIMARIO,
    roxo_neon=ROXO_NEON,
    roxo_suave_fundo="#2A1245",
    texto_principal=TEXTO_PRIMARIO,
    texto_secundario=TEXTO_SECUNDARIO,
    texto_sobre_primaria=TEXTO_PRIMARIO,
    status_economia=STATUS_ECONOMIA,
    status_alerta=STATUS_ALERTA,
    status_limite=STATUS_LIMITE,
    cor_neutra=TEXTO_SECUNDARIO,
)

PALETA_CLARA: Final[PaletaTema] = PaletaTema(
    eh_escuro=False,
    bg_principal="#F6F3FA",
    superficie_card="#FFFFFF",
    superficie_elevada="#EDE7F6",
    borda_sutil="#DDD2EE",
    roxo_primario=ROXO_PRIMARIO,
    roxo_neon="#7B1FA2",
    roxo_suave_fundo="#EFE4FA",
    texto_principal="#1A1026",
    texto_secundario="#5B4B70",
    texto_sobre_primaria="#FFFFFF",
    status_economia="#00994D",
    status_alerta="#C97A00",
    status_limite="#D91B4C",
    cor_neutra="#5B4B70",
)

_PALETA_ATIVA: list[PaletaTema] = [PALETA_ESCURA]


def obter_paleta_ativa() -> PaletaTema:
    """Retorna a paleta de cores atualmente ativa na aplicacao."""
    return _PALETA_ATIVA[0]


def definir_paleta_ativa(paleta: PaletaTema) -> None:
    """Define a paleta ativa globalmente para componentes e modais."""
    _PALETA_ATIVA[0] = paleta


def resolver_paleta(modo: ModoTema, sistema_escuro: bool) -> PaletaTema:
    """Resolve a paleta final a partir do ModoTema e do brilho do sistema.

    Args:
        modo: Preferencia de tema configurada pelo usuario.
        sistema_escuro: True quando o sistema operacional esta em Dark Mode.

    Returns:
        Instancia de PALETA_ESCURA ou PALETA_CLARA.
    """
    if modo == ModoTema.ESCURO:
        return PALETA_ESCURA
    if modo == ModoTema.CLARO:
        return PALETA_CLARA
    return PALETA_ESCURA if sistema_escuro else PALETA_CLARA


def resolver_theme_mode(modo: ModoTema) -> ft.ThemeMode:
    """Converte ModoTema do dominio para ft.ThemeMode do Flet."""
    if modo == ModoTema.ESCURO:
        return ft.ThemeMode.DARK
    if modo == ModoTema.CLARO:
        return ft.ThemeMode.LIGHT
    return ft.ThemeMode.SYSTEM


def adaptar_cor_status(
    cor_hex: str,
    paleta: PaletaTema | None = None,
) -> str:
    """Adapta cores semanticas de dominio para contraste AA na paleta ativa."""
    paleta_efetiva = paleta if paleta is not None else obter_paleta_ativa()
    if paleta_efetiva.eh_escuro:
        return cor_hex

    mapa_claro: dict[str, str] = {
        STATUS_ECONOMIA.upper(): paleta_efetiva.status_economia,
        STATUS_ALERTA.upper(): paleta_efetiva.status_alerta,
        STATUS_LIMITE.upper(): paleta_efetiva.status_limite,
        ROXO_NEON.upper(): paleta_efetiva.roxo_neon,
        TEXTO_SECUNDARIO.upper(): paleta_efetiva.texto_secundario,
    }
    return mapa_claro.get(cor_hex.upper(), cor_hex)


def _resolver_paleta_arg(paleta: PaletaTema | None) -> PaletaTema:
    """Retorna a paleta explicita ou a paleta ativa no momento."""
    return paleta if paleta is not None else obter_paleta_ativa()


def obter_tema_flet(paleta: PaletaTema = PALETA_ESCURA) -> ft.Theme:
    """Constroi o ft.Theme alinhado a PaletaTema informada.

    Args:
        paleta: PaletaTema (escura ou clara) para configurar cores do Material 3.

    Returns:
        Instancia de ft.Theme configurada para aplicacao na Page do Flet.
    """
    return ft.Theme(
        color_scheme_seed=paleta.roxo_neon,
        use_material3=True,
        scaffold_bgcolor=paleta.bg_principal,
        card_bgcolor=paleta.superficie_card,
        divider_color=paleta.borda_sutil,
        bottom_sheet_theme=ft.BottomSheetTheme(
            bgcolor=paleta.superficie_card,
            drag_handle_color=paleta.texto_secundario,
        ),
        color_scheme=ft.ColorScheme(
            primary=paleta.roxo_neon,
            on_primary=paleta.texto_sobre_primaria,
            secondary=paleta.roxo_primario,
            on_secondary=paleta.texto_sobre_primaria,
            secondary_container=paleta.roxo_suave_fundo,
            on_secondary_container=paleta.texto_principal,
            surface=paleta.superficie_card,
            surface_tint=ft.Colors.TRANSPARENT,
            on_surface=paleta.texto_principal,
            on_surface_variant=paleta.texto_secundario,
            outline=paleta.borda_sutil,
            error=paleta.status_limite,
            on_error=paleta.texto_sobre_primaria,
        ),
    )


def gradiente_primario(paleta: PaletaTema | None = None) -> ft.LinearGradient:
    """Retorna o degrade roxo neon padrao da marca (#520075 -> destaque).

    Returns:
        Instancia de ft.LinearGradient em diagonal para botoes e cabecalhos.
    """
    paleta_efetiva = _resolver_paleta_arg(paleta)
    return ft.LinearGradient(
        begin=ft.Alignment.TOP_LEFT,
        end=ft.Alignment.BOTTOM_RIGHT,
        colors=[paleta_efetiva.roxo_primario, paleta_efetiva.roxo_neon],
    )


def obter_decoracao_card(
    borda_cor: str | None = None,
    paleta: PaletaTema | None = None,
) -> dict[str, Any]:
    """Retorna dicionario de propriedades padronizadas para cards do tema.

    Args:
        borda_cor: Cor hexadecimal opcional para destacar a borda do card.
            Quando omitida, utiliza paleta.borda_sutil.
        paleta: Paleta opcional. Se omitida, usa a paleta ativa.

    Returns:
        Dicionario de argumentos nomeados compativeis com ft.Container.
    """
    paleta_efetiva = _resolver_paleta_arg(paleta)
    cor_borda_efetiva = (
        borda_cor if borda_cor is not None else paleta_efetiva.borda_sutil
    )
    return {
        "bgcolor": paleta_efetiva.superficie_card,
        "border": ft.Border.all(1, cor_borda_efetiva),
        "border_radius": ft.BorderRadius.all(RAIO_CARD),
        "padding": ft.Padding.all(ESPACAMENTO_MD),
    }


def criar_card(
    conteudo: ft.Control,
    borda_cor: str | None = None,
    padding: ft.Padding | int | None = None,
    on_click: Callable[..., Any] | None = None,
    paleta: PaletaTema | None = None,
) -> ft.Container:
    """Cria um ft.Container padronizado com cantos arredondados e borda sutil.

    Args:
        conteudo: Controle Flet interno exibido no card.
        borda_cor: Cor opcional da borda (padrao paleta.borda_sutil).
        padding: Espacamento interno customizado em ft.Padding ou inteiro.
        on_click: Callback opcional para tornar o card clicavel.
        paleta: Paleta opcional. Se omitida, usa a paleta ativa.

    Returns:
        Instancia de ft.Container estilizada pelo Design System.
    """
    decoracao = obter_decoracao_card(borda_cor=borda_cor, paleta=paleta)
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
    cor_padrao: str | None = None,
    cor_foco: str | None = None,
    cor_erro: str | None = None,
    raio: int = RAIO_CAMPO,
    paleta: PaletaTema | None = None,
) -> dict[ft.ControlState, ft.InputBorder]:
    """Retorna mapa de bordas por estado para ft.TextField no Flet 1.1.4.

    Args:
        cor_padrao: Cor hexadecimal da borda no estado padrao.
        cor_foco: Cor hexadecimal da borda quando o campo esta focado.
        cor_erro: Cor hexadecimal da borda quando ha erro de validacao.
        raio: Raio de arredondamento dos cantos da borda em pixels.
        paleta: Paleta opcional. Se omitida, usa a paleta ativa.

    Returns:
        Dicionario mapeando ControlState (DEFAULT, FOCUSED, ERROR) para
        OutlineInputBorder compativel com ft.TextField(border=...).
    """
    paleta_efetiva = _resolver_paleta_arg(paleta)
    cor_padrao_efetiva = (
        cor_padrao if cor_padrao is not None else paleta_efetiva.borda_sutil
    )
    cor_foco_efetiva = (
        cor_foco if cor_foco is not None else paleta_efetiva.roxo_neon
    )
    cor_erro_efetiva = (
        cor_erro if cor_erro is not None else paleta_efetiva.status_limite
    )
    raio_borda = ft.BorderRadius.all(raio)
    return {
        ft.ControlState.DEFAULT: ft.OutlineInputBorder(
            border_radius=raio_borda,
            side=ft.BorderSide(width=1, color=cor_padrao_efetiva),
        ),
        ft.ControlState.FOCUSED: ft.OutlineInputBorder(
            border_radius=raio_borda,
            side=ft.BorderSide(width=1.5, color=cor_foco_efetiva),
        ),
        ft.ControlState.ERROR: ft.OutlineInputBorder(
            border_radius=raio_borda,
            side=ft.BorderSide(width=1.5, color=cor_erro_efetiva),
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
    "PALETA_CLARA",
    "PALETA_ESCURA",
    "PaletaTema",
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
    "adaptar_cor_status",
    "criar_card",
    "definir_paleta_ativa",
    "gradiente_primario",
    "mapear_icone_gamificacao",
    "obter_borda_campo_texto",
    "obter_decoracao_card",
    "obter_paleta_ativa",
    "obter_tema_flet",
    "resolver_paleta",
    "resolver_theme_mode",
]
