"""Modal de configuracoes de aparencia e alerta de orcamento do P4 Market."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

import flet as ft

from models.configuracao import (
    LIMIARES_ALERTA_SUGERIDOS,
    ModoTema,
    PreferenciasApp,
)
from ui.theme import (
    ALTURA_ALVO_TOQUE_MINIMA,
    ESPACAMENTO_MD,
    ESPACAMENTO_SM,
    ESPACAMENTO_XS,
    PaletaTema,
    RAIO_BOTAO,
    RAIO_CARD,
    RAIO_CHIP,
    TAMANHO_CORPO,
    TAMANHO_LEGENDA,
    TAMANHO_SUBTITULO,
    TAMANHO_TITULO_SECAO,
    gradiente_primario,
    obter_paleta_ativa,
)


def _formatar_limiar_inteiro(limiar: Decimal) -> str:
    """Converte Decimal('0.80') para '80%'."""
    return f"{int((limiar * Decimal('100')).to_integral_value())}%"


def criar_bottom_sheet_configuracoes(
    preferencias_atuais: PreferenciasApp,
    on_alterar_tema: Callable[[ModoTema], None],
    on_alterar_limiar: Callable[[Decimal], None],
    on_fechar: Callable[[], None],
    paleta: PaletaTema | None = None,
) -> ft.BottomSheet:
    """Constroi BottomSheet de Configuracoes com troca imediata de tema e limiar."""
    paleta_atual: list[PaletaTema] = [
        paleta if paleta is not None else obter_paleta_ativa()
    ]
    modo_selecionado: list[ModoTema] = [preferencias_atuais.modo_tema]
    limiar_selecionado: list[Decimal] = [preferencias_atuais.limiar_alerta_orcamento]

    opcoes_tema: list[tuple[ModoTema, str, ft.IconData]] = [
        (ModoTema.SISTEMA, "Sistema", ft.Icons.BRIGHTNESS_AUTO_ROUNDED),
        (ModoTema.ESCURO, "Escuro", ft.Icons.DARK_MODE_ROUNDED),
        (ModoTema.CLARO, "Claro", ft.Icons.LIGHT_MODE_ROUNDED),
    ]

    pills_tema: dict[ModoTema, tuple[ft.Container, ft.Icon, ft.Text]] = {}
    pills_limiar: dict[Decimal, tuple[ft.Container, ft.Text]] = {}

    texto_titulo = ft.Text(
        "Configurações",
        size=TAMANHO_TITULO_SECAO,
        weight=ft.FontWeight.BOLD,
        color=paleta_atual[0].texto_principal,
    )
    botao_fechar_topo = ft.IconButton(
        icon=ft.Icons.CLOSE,
        icon_color=paleta_atual[0].texto_secundario,
        tooltip="Fechar configurações",
        width=ALTURA_ALVO_TOQUE_MINIMA,
        height=ALTURA_ALVO_TOQUE_MINIMA,
        on_click=lambda _e: on_fechar(),
    )
    texto_secao_aparencia = ft.Text(
        "Aparência",
        size=TAMANHO_SUBTITULO,
        weight=ft.FontWeight.W_600,
        color=paleta_atual[0].texto_principal,
    )
    texto_secao_alerta = ft.Text(
        "Alerta de Orçamento",
        size=TAMANHO_SUBTITULO,
        weight=ft.FontWeight.W_600,
        color=paleta_atual[0].texto_principal,
    )
    texto_explicacao_alerta = ft.Text(
        (
            "A barra entra na zona de atenção ao atingir "
            f"{_formatar_limiar_inteiro(limiar_selecionado[0])} do limite definido."
        ),
        size=TAMANHO_LEGENDA,
        color=paleta_atual[0].texto_secundario,
    )
    texto_versao = ft.Text(
        "P4 Market v2.0",
        size=TAMANHO_LEGENDA,
        color=paleta_atual[0].texto_secundario,
    )
    divisor = ft.Divider(height=12, color=paleta_atual[0].borda_sutil)
    texto_botao_concluir = ft.Text(
        "Concluir",
        size=TAMANHO_SUBTITULO,
        weight=ft.FontWeight.BOLD,
        color=paleta_atual[0].texto_sobre_primaria,
    )
    botao_concluir = ft.Container(
        content=texto_botao_concluir,
        gradient=gradiente_primario(paleta_atual[0]),
        border_radius=ft.BorderRadius.all(RAIO_BOTAO),
        height=ALTURA_ALVO_TOQUE_MINIMA,
        alignment=ft.Alignment.CENTER,
        ink=True,
        on_click=lambda _e: on_fechar(),
    )

    container_raiz = ft.Container(
        bgcolor=paleta_atual[0].superficie_card,
        border=ft.Border.all(1, paleta_atual[0].borda_sutil),
        border_radius=ft.BorderRadius.only(
            top_left=RAIO_CARD + 4,
            top_right=RAIO_CARD + 4,
        ),
        padding=ft.Padding.all(ESPACAMENTO_MD),
    )

    sheet = ft.BottomSheet(
        content=container_raiz,
        show_drag_handle=True,
        use_safe_area=True,
        bgcolor=paleta_atual[0].superficie_card,
        on_dismiss=lambda _e: None,
    )

    def _atualizar_estilos_visuais() -> None:
        pal = obter_paleta_ativa() if paleta is None else paleta_atual[0]
        paleta_atual[0] = pal

        sheet.bgcolor = pal.superficie_card
        container_raiz.bgcolor = pal.superficie_card
        container_raiz.border = ft.Border.all(1, pal.borda_sutil)
        divisor.color = pal.borda_sutil
        texto_titulo.color = pal.texto_principal
        botao_fechar_topo.icon_color = pal.texto_secundario
        texto_secao_aparencia.color = pal.texto_principal
        texto_secao_alerta.color = pal.texto_principal
        texto_explicacao_alerta.color = pal.texto_secundario
        texto_explicacao_alerta.value = (
            "A barra entra na zona de atenção ao atingir "
            f"{_formatar_limiar_inteiro(limiar_selecionado[0])} do limite definido."
        )
        texto_versao.color = pal.texto_secundario
        texto_botao_concluir.color = pal.texto_sobre_primaria
        botao_concluir.gradient = gradiente_primario(pal)

        for modo, (pill, icone, rotulo) in pills_tema.items():
            ativo = modo == modo_selecionado[0]
            pill.bgcolor = pal.roxo_suave_fundo if ativo else pal.superficie_elevada
            pill.border = ft.Border.all(
                1.5 if ativo else 1,
                pal.roxo_neon if ativo else pal.borda_sutil,
            )
            icone.color = pal.roxo_neon if ativo else pal.texto_secundario
            rotulo.color = pal.texto_principal if ativo else pal.texto_secundario
            rotulo.weight = ft.FontWeight.W_600 if ativo else ft.FontWeight.NORMAL

        for limiar_opt, (pill_lim, rotulo_lim) in pills_limiar.items():
            ativo = limiar_opt == limiar_selecionado[0]
            pill_lim.bgcolor = (
                pal.roxo_suave_fundo if ativo else pal.superficie_elevada
            )
            pill_lim.border = ft.Border.all(
                1.5 if ativo else 1,
                pal.roxo_neon if ativo else pal.borda_sutil,
            )
            rotulo_lim.color = pal.texto_principal if ativo else pal.texto_secundario
            rotulo_lim.weight = (
                ft.FontWeight.BOLD if ativo else ft.FontWeight.NORMAL
            )

    def _ao_tocar_tema(modo: ModoTema) -> None:
        modo_selecionado[0] = modo
        on_alterar_tema(modo)
        paleta_atual[0] = obter_paleta_ativa()
        _atualizar_estilos_visuais()
        try:
            if sheet.page is not None:
                sheet.update()
        except RuntimeError:
            pass

    def _ao_tocar_limiar(limiar: Decimal) -> None:
        limiar_selecionado[0] = limiar
        on_alterar_limiar(limiar)
        _atualizar_estilos_visuais()
        try:
            if sheet.page is not None:
                sheet.update()
        except RuntimeError:
            pass

    linha_tema = ft.Row(spacing=ESPACAMENTO_SM)
    for modo, texto_modo, icone_modo in opcoes_tema:
        icone_ctrl = ft.Icon(icone_modo, size=18)
        texto_ctrl = ft.Text(texto_modo, size=TAMANHO_CORPO)
        pill_ctrl = ft.Container(
            content=ft.Row(
                controls=[icone_ctrl, texto_ctrl],
                alignment=ft.MainAxisAlignment.CENTER,
                spacing=ESPACAMENTO_XS + 2,
                tight=True,
            ),
            height=ALTURA_ALVO_TOQUE_MINIMA,
            border_radius=ft.BorderRadius.all(RAIO_CHIP),
            alignment=ft.Alignment.CENTER,
            expand=True,
            ink=True,
            data=f"tema_{modo.value}",
            on_click=lambda _e, m=modo: _ao_tocar_tema(m),
        )
        pills_tema[modo] = (pill_ctrl, icone_ctrl, texto_ctrl)
        linha_tema.controls.append(pill_ctrl)

    linha_limiares = ft.Row(spacing=ESPACAMENTO_XS + 2)
    for limiar_opt in LIMIARES_ALERTA_SUGERIDOS:
        rotulo_lim = ft.Text(
            _formatar_limiar_inteiro(limiar_opt),
            size=TAMANHO_CORPO,
        )
        pill_lim = ft.Container(
            content=rotulo_lim,
            height=ALTURA_ALVO_TOQUE_MINIMA,
            border_radius=ft.BorderRadius.all(RAIO_CHIP),
            alignment=ft.Alignment.CENTER,
            expand=True,
            ink=True,
            data=f"limiar_{limiar_opt}",
            on_click=lambda _e, lim=limiar_opt: _ao_tocar_limiar(lim),
        )
        pills_limiar[limiar_opt] = (pill_lim, rotulo_lim)
        linha_limiares.controls.append(pill_lim)

    _atualizar_estilos_visuais()

    container_raiz.content = ft.Column(
        controls=[
            ft.Row(
                controls=[texto_titulo, botao_fechar_topo],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            texto_secao_aparencia,
            linha_tema,
            divisor,
            texto_secao_alerta,
            linha_limiares,
            texto_explicacao_alerta,
            ft.Row(
                controls=[texto_versao],
                alignment=ft.MainAxisAlignment.CENTER,
            ),
            botao_concluir,
        ],
        spacing=ESPACAMENTO_SM,
        tight=True,
    )

    return sheet


__all__ = ["criar_bottom_sheet_configuracoes"]
