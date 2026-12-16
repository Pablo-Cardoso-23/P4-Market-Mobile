"""Modal de configuracoes de aparencia, alerta de orcamento e backup JSON."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import flet as ft

from models.configuracao import (
    LIMIARES_ALERTA_SUGERIDOS,
    ModoTema,
    PreferenciasApp,
)
from repositories.backup_repository import ResumoRestauracao
from services.backup_json import (
    DadosBackupValidado,
    ErroBackupInvalido,
    TAMANHO_MAXIMO_BACKUP_BYTES,
    ler_arquivo_backup_json,
    validar_e_carregar_backup_json,
)
from ui.theme import (
    ALTURA_ALVO_TOQUE_MINIMA,
    ESPACAMENTO_MD,
    ESPACAMENTO_SM,
    ESPACAMENTO_XS,
    PALETA_CLARA,
    PALETA_ESCURA,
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
    resolver_paleta,
)


def _formatar_limiar_inteiro(limiar: Decimal) -> str:
    """Converte Decimal('0.80') para '80%'."""
    return f"{int((limiar * Decimal('100')).to_integral_value())}%"


def _obter_pagina_segura(controle: ft.Control) -> ft.Page | None:
    """Retorna a pagina associada ao controle ou None quando desanexado."""
    try:
        return controle.page
    except RuntimeError:
        return None


def _formatar_data_backup_legivel(data_iso: str) -> str:
    """Formata timestamp ISO-8601 de backup para 'DD/MM/YYYY HH:MM'."""
    try:
        return datetime.fromisoformat(data_iso).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return data_iso


def criar_dialogo_confirmacao_restauracao(
    dados: DadosBackupValidado,
    nome_origem: str,
    on_confirmar: Callable[[], None],
    on_cancelar: Callable[[], None],
    paleta: PaletaTema | None = None,
) -> ft.AlertDialog:
    """Constroi dialogo destrutivo exigindo confirmacao antes de sobrescrever o banco."""
    pal = paleta if paleta is not None else obter_paleta_ativa()
    total_sessoes = len(dados.sessoes)
    total_itens_compras = sum(len(sb.itens) for sb in dados.sessoes)
    total_lista = len(dados.itens_lista)

    rotulo_sessoes = (
        "1 compra registrada"
        if total_sessoes == 1
        else f"{total_sessoes} compras registradas"
    )
    rotulo_itens = (
        "1 item comprado"
        if total_itens_compras == 1
        else f"{total_itens_compras} itens comprados"
    )
    rotulo_lista = (
        "1 item na lista prévia"
        if total_lista == 1
        else f"{total_lista} itens na lista prévia"
    )

    bloco_resumo = ft.Container(
        content=ft.Column(
            controls=[
                ft.Text(
                    f"Arquivo: {nome_origem}",
                    size=TAMANHO_LEGENDA,
                    weight=ft.FontWeight.BOLD,
                    color=pal.texto_principal,
                ),
                ft.Text(
                    f"Gerado em: {_formatar_data_backup_legivel(dados.gerado_em)}",
                    size=TAMANHO_LEGENDA,
                    color=pal.texto_secundario,
                ),
                ft.Divider(height=8, color=pal.borda_sutil),
                ft.Text(
                    f"- {rotulo_sessoes} ({rotulo_itens})",
                    size=TAMANHO_CORPO,
                    color=pal.texto_principal,
                ),
                ft.Text(
                    f"- {rotulo_lista}",
                    size=TAMANHO_CORPO,
                    color=pal.texto_principal,
                ),
            ],
            spacing=4,
            tight=True,
        ),
        bgcolor=pal.superficie_elevada,
        border=ft.Border.all(1, pal.borda_sutil),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.all(ESPACAMENTO_SM + 2),
    )

    aviso_destrutivo = ft.Container(
        content=ft.Row(
            controls=[
                ft.Icon(
                    ft.Icons.WARNING_AMBER_ROUNDED,
                    color=pal.status_limite,
                    size=20,
                ),
                ft.Text(
                    "Atenção: todos os dados atuais do aplicativo serão "
                    "substituídos permanentemente por este backup.",
                    size=TAMANHO_LEGENDA,
                    weight=ft.FontWeight.W_600,
                    color=pal.status_limite,
                    expand=True,
                ),
            ],
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        bgcolor=ft.Colors.with_opacity(
            0.12 if pal.eh_escuro else 0.09,
            pal.status_limite,
        ),
        border=ft.Border.all(1, pal.status_limite),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.all(ESPACAMENTO_SM),
    )

    return ft.AlertDialog(
        modal=True,
        bgcolor=pal.superficie_card,
        shape=ft.RoundedRectangleBorder(radius=RAIO_CARD),
        data="dialogo_confirmar_restauracao",
        title=ft.Text(
            "Confirmar restauração",
            size=TAMANHO_TITULO_SECAO,
            weight=ft.FontWeight.BOLD,
            color=pal.texto_principal,
        ),
        content=ft.Column(
            controls=[bloco_resumo, aviso_destrutivo],
            spacing=ESPACAMENTO_SM,
            tight=True,
        ),
        actions=[
            ft.TextButton(
                content="Cancelar",
                height=ALTURA_ALVO_TOQUE_MINIMA,
                on_click=lambda _e: on_cancelar(),
                style=ft.ButtonStyle(color=pal.texto_secundario),
                data="botao_cancelar_restauracao_json",
            ),
            ft.FilledButton(
                content="Substituir e restaurar",
                height=ALTURA_ALVO_TOQUE_MINIMA,
                on_click=lambda _e: on_confirmar(),
                style=ft.ButtonStyle(
                    bgcolor=pal.status_limite,
                    color=pal.texto_sobre_primaria,
                    shape=ft.RoundedRectangleBorder(radius=RAIO_BOTAO),
                ),
                data="botao_confirmar_restauracao_json",
            ),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )


def criar_dialogo_selecao_backup_json(
    arquivos_locais: list[Path],
    on_selecionar_caminho: Callable[[Path], None],
    on_abrir_seletor_sistema: Callable[[], None] | None,
    on_fechar: Callable[[], None],
    paleta: PaletaTema | None = None,
) -> ft.AlertDialog:
    """Constroi dialogo para escolher um backup local em exports/ ou via FilePicker."""
    pal = paleta if paleta is not None else obter_paleta_ativa()
    controles_corpo: list[ft.Control] = []

    if on_abrir_seletor_sistema is not None:
        controles_corpo.append(
            ft.Container(
                content=ft.Row(
                    controls=[
                        ft.Icon(
                            ft.Icons.FOLDER_OPEN_ROUNDED,
                            color=pal.roxo_neon,
                            size=20,
                        ),
                        ft.Text(
                            "Escolher arquivo .json do dispositivo",
                            size=TAMANHO_CORPO,
                            weight=ft.FontWeight.W_600,
                            color=pal.texto_principal,
                            expand=True,
                        ),
                    ],
                    spacing=ESPACAMENTO_SM,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                height=ALTURA_ALVO_TOQUE_MINIMA,
                bgcolor=pal.roxo_suave_fundo,
                border=ft.Border.all(1.5, pal.roxo_neon),
                border_radius=ft.BorderRadius.all(RAIO_CHIP),
                padding=ft.Padding.symmetric(horizontal=12),
                ink=True,
                on_click=lambda _e: on_abrir_seletor_sistema(),
                data="botao_seletor_sistema_json",
            )
        )

    controles_corpo.append(
        ft.Text(
            "Backups locais encontrados (exports/)",
            size=TAMANHO_LEGENDA,
            weight=ft.FontWeight.W_600,
            color=pal.texto_secundario,
        )
    )

    if not arquivos_locais:
        controles_corpo.append(
            ft.Container(
                content=ft.Text(
                    "Nenhum arquivo .json encontrado na pasta local exports/.",
                    size=TAMANHO_LEGENDA,
                    color=pal.texto_secundario,
                ),
                bgcolor=pal.superficie_elevada,
                border=ft.Border.all(1, pal.borda_sutil),
                border_radius=ft.BorderRadius.all(RAIO_CHIP),
                padding=ft.Padding.all(ESPACAMENTO_SM + 2),
            )
        )
    else:
        itens_arquivos: list[ft.Control] = []
        for caminho_arq in arquivos_locais[:8]:
            itens_arquivos.append(
                ft.Container(
                    content=ft.Row(
                        controls=[
                            ft.Icon(
                                ft.Icons.DESCRIPTION_OUTLINED,
                                color=pal.roxo_neon,
                                size=18,
                            ),
                            ft.Text(
                                caminho_arq.name,
                                size=TAMANHO_LEGENDA,
                                weight=ft.FontWeight.W_600,
                                color=pal.texto_principal,
                                expand=True,
                                max_lines=1,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                        ],
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    height=ALTURA_ALVO_TOQUE_MINIMA,
                    bgcolor=pal.superficie_elevada,
                    border=ft.Border.all(1, pal.borda_sutil),
                    border_radius=ft.BorderRadius.all(RAIO_CHIP),
                    padding=ft.Padding.symmetric(horizontal=12),
                    ink=True,
                    on_click=lambda _e, p=caminho_arq: on_selecionar_caminho(p),
                    data=f"arquivo_backup_local:{caminho_arq.name}",
                )
            )
        controles_corpo.append(
            ft.Column(
                controls=itens_arquivos,
                spacing=6,
                scroll=ft.ScrollMode.AUTO,
                tight=True,
            )
        )

    return ft.AlertDialog(
        modal=True,
        bgcolor=pal.superficie_card,
        shape=ft.RoundedRectangleBorder(radius=RAIO_CARD),
        data="dialogo_selecionar_backup_json",
        title=ft.Text(
            "Restaurar backup (JSON)",
            size=TAMANHO_TITULO_SECAO,
            weight=ft.FontWeight.BOLD,
            color=pal.texto_principal,
        ),
        content=ft.Column(
            controls=controles_corpo,
            spacing=ESPACAMENTO_SM,
            tight=True,
        ),
        actions=[
            ft.TextButton(
                content="Fechar",
                height=ALTURA_ALVO_TOQUE_MINIMA,
                on_click=lambda _e: on_fechar(),
                style=ft.ButtonStyle(color=pal.texto_secundario),
            )
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )


def criar_bottom_sheet_configuracoes(
    preferencias_atuais: PreferenciasApp,
    on_alterar_tema: Callable[[ModoTema], None],
    on_alterar_limiar: Callable[[Decimal], None],
    on_fechar: Callable[[], None],
    paleta: PaletaTema | None = None,
    on_exportar_backup: Callable[[], Path] | None = None,
    on_listar_backups_locais: Callable[[], list[Path]] | None = None,
    on_carregar_backup_arquivo: Callable[[Path], DadosBackupValidado] | None = None,
    on_confirmar_restauracao: (
        Callable[[DadosBackupValidado], ResumoRestauracao] | None
    ) = None,
) -> ft.BottomSheet:
    """Constroi BottomSheet de Configuracoes com tema dinamico, limiar e backup JSON."""
    paleta_atual: list[PaletaTema] = [
        paleta if paleta is not None else obter_paleta_ativa()
    ]
    modo_selecionado: list[ModoTema] = [preferencias_atuais.modo_tema]
    limiar_selecionado: list[Decimal] = [
        preferencias_atuais.limiar_alerta_orcamento
    ]
    status_backup_eh_erro: list[bool] = [False]

    opcoes_tema: list[tuple[ModoTema, str, ft.IconData]] = [
        (ModoTema.SISTEMA, "Sistema", ft.Icons.BRIGHTNESS_AUTO_ROUNDED),
        (ModoTema.ESCURO, "Escuro", ft.Icons.DARK_MODE_ROUNDED),
        (ModoTema.CLARO, "Claro", ft.Icons.LIGHT_MODE_ROUNDED),
    ]

    pills_tema: dict[ModoTema, tuple[ft.Container, ft.Icon, ft.Text]] = {}
    pills_limiar: dict[Decimal, tuple[ft.Container, ft.Text]] = {}

    # Alca superior customizada dentro do container_raiz: garante que 100% da
    # superficie superior do BottomSheet troque de cor instantaneamente ao vivo.
    alca_arraste = ft.Container(
        width=40,
        height=4,
        border_radius=ft.BorderRadius.all(2),
        bgcolor=ft.Colors.with_opacity(0.40, paleta_atual[0].texto_secundario),
        data="alca_arraste_configuracoes",
    )
    linha_alca_arraste = ft.Row(
        controls=[alca_arraste],
        alignment=ft.MainAxisAlignment.CENTER,
    )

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
    cabecalho_modal = ft.Column(
        controls=[
            linha_alca_arraste,
            ft.Row(
                controls=[texto_titulo, botao_fechar_topo],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
        ],
        spacing=4,
        tight=True,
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

    divisor = ft.Divider(height=12, color=paleta_atual[0].borda_sutil)
    divisor_backup = ft.Divider(height=12, color=paleta_atual[0].borda_sutil)

    texto_secao_backup = ft.Text(
        "Backup e Dados",
        size=TAMANHO_SUBTITULO,
        weight=ft.FontWeight.W_600,
        color=paleta_atual[0].texto_principal,
    )
    texto_explicacao_backup = ft.Text(
        "Exporte ou restaure todas as compras, lista prévia e preferências em JSON.",
        size=TAMANHO_LEGENDA,
        color=paleta_atual[0].texto_secundario,
    )

    icone_exportar_json = ft.Icon(
        ft.Icons.SAVE_ALT_ROUNDED,
        size=18,
        color=paleta_atual[0].roxo_neon,
    )
    texto_exportar_json = ft.Text(
        "Exportar backup (JSON)",
        size=TAMANHO_CORPO,
        weight=ft.FontWeight.W_600,
        color=paleta_atual[0].texto_principal,
    )
    botao_exportar_json = ft.Container(
        content=ft.Row(
            controls=[icone_exportar_json, texto_exportar_json],
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=ESPACAMENTO_XS + 2,
            tight=True,
        ),
        height=ALTURA_ALVO_TOQUE_MINIMA,
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        alignment=ft.Alignment.CENTER,
        ink=True,
        data="botao_exportar_backup_json",
    )

    icone_restaurar_json = ft.Icon(
        ft.Icons.RESTORE_ROUNDED,
        size=18,
        color=paleta_atual[0].roxo_neon,
    )
    texto_restaurar_json = ft.Text(
        "Restaurar backup (JSON)",
        size=TAMANHO_CORPO,
        weight=ft.FontWeight.W_600,
        color=paleta_atual[0].texto_principal,
    )
    botao_restaurar_json = ft.Container(
        content=ft.Row(
            controls=[icone_restaurar_json, texto_restaurar_json],
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=ESPACAMENTO_XS + 2,
            tight=True,
        ),
        height=ALTURA_ALVO_TOQUE_MINIMA,
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        alignment=ft.Alignment.CENTER,
        ink=True,
        data="botao_restaurar_backup_json",
    )

    icone_feedback_backup = ft.Icon(
        ft.Icons.CHECK_CIRCLE_OUTLINE_ROUNDED,
        size=18,
        color=paleta_atual[0].status_economia,
    )
    texto_feedback_backup = ft.Text(
        "",
        size=TAMANHO_LEGENDA,
        weight=ft.FontWeight.W_600,
        color=paleta_atual[0].status_economia,
        expand=True,
    )
    banner_feedback_backup = ft.Container(
        content=ft.Row(
            controls=[icone_feedback_backup, texto_feedback_backup],
            spacing=6,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        border_radius=ft.BorderRadius.all(RAIO_CHIP),
        padding=ft.Padding.symmetric(horizontal=10, vertical=8),
        visible=False,
        data="banner_feedback_backup_json",
    )

    bloco_backup_dados = ft.Column(
        controls=[
            texto_secao_backup,
            texto_explicacao_backup,
            botao_exportar_json,
            botao_restaurar_json,
            banner_feedback_backup,
        ],
        spacing=ESPACAMENTO_XS + 2,
        tight=True,
        data="secao_backup_dados",
    )

    texto_versao = ft.Text(
        "P4 Market v2.0",
        size=TAMANHO_LEGENDA,
        color=paleta_atual[0].texto_secundario,
    )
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

    raio_topo = ft.BorderRadius.only(
        top_left=RAIO_CARD + 4,
        top_right=RAIO_CARD + 4,
    )
    container_raiz = ft.Container(
        bgcolor=paleta_atual[0].superficie_card,
        border_radius=raio_topo,
        padding=ft.Padding.only(
            left=ESPACAMENTO_MD,
            right=ESPACAMENTO_MD,
            top=ESPACAMENTO_SM + 2,
            bottom=ESPACAMENTO_MD,
        ),
    )

    sheet = ft.BottomSheet(
        content=container_raiz,
        show_drag_handle=False,
        scrollable=True,
        use_safe_area=True,
        bgcolor=paleta_atual[0].superficie_card,
        clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
        shape=ft.RoundedRectangleBorder(radius=raio_topo),
        on_dismiss=lambda _e: None,
    )

    def _resolver_paleta_apos_troca(modo: ModoTema) -> PaletaTema:
        if modo == ModoTema.ESCURO:
            return PALETA_ESCURA
        if modo == ModoTema.CLARO:
            return PALETA_CLARA
        pagina = _obter_pagina_segura(sheet)
        if pagina is not None and hasattr(pagina, "platform_brightness"):
            brilho = getattr(pagina, "platform_brightness", None)
            return resolver_paleta(
                ModoTema.SISTEMA,
                sistema_escuro=(brilho != ft.Brightness.LIGHT),
            )
        return obter_paleta_ativa()

    def _aplicar_cor_banner_feedback(pal: PaletaTema) -> None:
        cor_status = (
            pal.status_limite
            if status_backup_eh_erro[0]
            else pal.status_economia
        )
        icone_feedback_backup.icon = (
            ft.Icons.ERROR_OUTLINE_ROUNDED
            if status_backup_eh_erro[0]
            else ft.Icons.CHECK_CIRCLE_OUTLINE_ROUNDED
        )
        icone_feedback_backup.color = cor_status
        texto_feedback_backup.color = cor_status
        banner_feedback_backup.bgcolor = ft.Colors.with_opacity(
            0.12 if pal.eh_escuro else 0.09,
            cor_status,
        )
        banner_feedback_backup.border = ft.Border.all(1, cor_status)

    def _exibir_feedback_backup(mensagem: str, eh_erro: bool) -> None:
        status_backup_eh_erro[0] = eh_erro
        texto_feedback_backup.value = mensagem
        banner_feedback_backup.visible = True
        _aplicar_cor_banner_feedback(paleta_atual[0])
        if _obter_pagina_segura(sheet) is not None:
            sheet.update()

    def _atualizar_estilos_visuais(
        nova_paleta: PaletaTema | None = None,
    ) -> None:
        if nova_paleta is not None:
            pal = nova_paleta
        elif paleta is None:
            pal = obter_paleta_ativa()
        else:
            pal = paleta_atual[0]
        paleta_atual[0] = pal

        sheet.bgcolor = pal.superficie_card
        container_raiz.bgcolor = pal.superficie_card
        alca_arraste.bgcolor = ft.Colors.with_opacity(
            0.40, pal.texto_secundario
        )
        divisor.color = pal.borda_sutil
        divisor_backup.color = pal.borda_sutil
        texto_titulo.color = pal.texto_principal
        botao_fechar_topo.icon_color = pal.texto_secundario
        texto_secao_aparencia.color = pal.texto_principal
        texto_secao_alerta.color = pal.texto_principal
        texto_explicacao_alerta.color = pal.texto_secundario
        texto_explicacao_alerta.value = (
            "A barra entra na zona de atenção ao atingir "
            f"{_formatar_limiar_inteiro(limiar_selecionado[0])} do limite definido."
        )
        texto_secao_backup.color = pal.texto_principal
        texto_explicacao_backup.color = pal.texto_secundario

        for botao_bkp, icone_bkp, rotulo_bkp in (
            (botao_exportar_json, icone_exportar_json, texto_exportar_json),
            (botao_restaurar_json, icone_restaurar_json, texto_restaurar_json),
        ):
            botao_bkp.bgcolor = pal.superficie_elevada
            botao_bkp.border = ft.Border.all(1, pal.borda_sutil)
            icone_bkp.color = pal.roxo_neon
            rotulo_bkp.color = pal.texto_principal

        _aplicar_cor_banner_feedback(pal)

        texto_versao.color = pal.texto_secundario
        texto_botao_concluir.color = pal.texto_sobre_primaria
        botao_concluir.gradient = gradiente_primario(pal)

        for modo, (pill, icone, rotulo) in pills_tema.items():
            ativo = modo == modo_selecionado[0]
            pill.bgcolor = (
                pal.roxo_suave_fundo if ativo else pal.superficie_elevada
            )
            pill.border = ft.Border.all(
                1.5 if ativo else 1,
                pal.roxo_neon if ativo else pal.borda_sutil,
            )
            icone.color = pal.roxo_neon if ativo else pal.texto_secundario
            rotulo.color = pal.texto_principal if ativo else pal.texto_secundario
            rotulo.weight = (
                ft.FontWeight.W_600 if ativo else ft.FontWeight.NORMAL
            )

        for limiar_opt, (pill_lim, rotulo_lim) in pills_limiar.items():
            ativo = limiar_opt == limiar_selecionado[0]
            pill_lim.bgcolor = (
                pal.roxo_suave_fundo if ativo else pal.superficie_elevada
            )
            pill_lim.border = ft.Border.all(
                1.5 if ativo else 1,
                pal.roxo_neon if ativo else pal.borda_sutil,
            )
            rotulo_lim.color = (
                pal.texto_principal if ativo else pal.texto_secundario
            )
            rotulo_lim.weight = (
                ft.FontWeight.BOLD if ativo else ft.FontWeight.NORMAL
            )

    def _ao_tocar_tema(modo: ModoTema) -> None:
        modo_selecionado[0] = modo
        on_alterar_tema(modo)
        pal_resolvida = _resolver_paleta_apos_troca(modo)
        _atualizar_estilos_visuais(nova_paleta=pal_resolvida)
        if _obter_pagina_segura(sheet) is not None:
            sheet.update()

    def _ao_tocar_limiar(limiar: Decimal) -> None:
        limiar_selecionado[0] = limiar
        on_alterar_limiar(limiar)
        _atualizar_estilos_visuais(nova_paleta=paleta_atual[0])
        if _obter_pagina_segura(sheet) is not None:
            sheet.update()

    def _ao_clicar_exportar_json(_evento: ft.ControlEvent) -> None:
        if on_exportar_backup is None:
            return
        try:
            caminho_gerado = on_exportar_backup()
        except (ErroBackupInvalido, OSError) as erro:
            _exibir_feedback_backup(
                f"Falha ao exportar backup: {erro}",
                eh_erro=True,
            )
            return

        _exibir_feedback_backup(
            f"Backup salvo: {caminho_gerado.name}",
            eh_erro=False,
        )

    def _abrir_confirmacao_restauracao(
        dados_validados: DadosBackupValidado,
        nome_origem: str,
    ) -> None:
        pagina = _obter_pagina_segura(sheet)
        if on_confirmar_restauracao is None:
            return

        def _executar_restauracao_confirmada() -> None:
            if pagina is not None:
                pagina.pop_dialog()
            try:
                resumo = on_confirmar_restauracao(dados_validados)
            except (ErroBackupInvalido, OSError, RuntimeError) as erro:
                _exibir_feedback_backup(
                    f"Falha na restauração: {erro}",
                    eh_erro=True,
                )
                return

            modo_selecionado[0] = resumo.preferencias.modo_tema
            limiar_selecionado[0] = (
                resumo.preferencias.limiar_alerta_orcamento
            )
            pal_nova = _resolver_paleta_apos_troca(modo_selecionado[0])
            _atualizar_estilos_visuais(nova_paleta=pal_nova)
            _exibir_feedback_backup(
                f"Restauração concluída: {resumo.total_sessoes} compras e "
                f"{resumo.total_itens_lista} itens da lista restaurados.",
                eh_erro=False,
            )

        def _cancelar_confirmacao() -> None:
            if pagina is not None:
                pagina.pop_dialog()

        if pagina is None:
            _executar_restauracao_confirmada()
            return

        dialogo_conf = criar_dialogo_confirmacao_restauracao(
            dados=dados_validados,
            nome_origem=nome_origem,
            on_confirmar=_executar_restauracao_confirmada,
            on_cancelar=_cancelar_confirmacao,
            paleta=paleta_atual[0],
        )
        pagina.show_dialog(dialogo_conf)

    def _processar_caminho_backup(caminho: Path) -> None:
        carregador = (
            on_carregar_backup_arquivo
            if on_carregar_backup_arquivo is not None
            else ler_arquivo_backup_json
        )
        try:
            dados = carregador(caminho)
        except ErroBackupInvalido as erro:
            _exibir_feedback_backup(str(erro), eh_erro=True)
            return

        _abrir_confirmacao_restauracao(dados, caminho.name)

    def _acionar_file_picker_sistema(pagina: ft.Page) -> None:
        if not hasattr(pagina, "run_task"):
            return

        async def _selecionar_via_picker() -> None:
            picker = ft.FilePicker()
            servicos = getattr(pagina, "services", None)
            if isinstance(servicos, list) and picker not in servicos:
                servicos.append(picker)
                pagina.update()

            try:
                escolhidos = await picker.pick_files(
                    dialog_title="Selecionar backup JSON do P4 Market",
                    file_type=ft.FilePickerFileType.CUSTOM,
                    allowed_extensions=["json"],
                    allow_multiple=False,
                    with_data=True,
                )
            except Exception as erro:  # noqa: BLE001
                _exibir_feedback_backup(
                    f"Não foi possível abrir o seletor de arquivos: {erro}",
                    eh_erro=True,
                )
                return

            if not escolhidos:
                return

            arquivo = escolhidos[0]
            if arquivo.path and Path(arquivo.path).is_file():
                _processar_caminho_backup(Path(arquivo.path))
                return

            if arquivo.bytes is not None:
                if len(arquivo.bytes) > TAMANHO_MAXIMO_BACKUP_BYTES:
                    _exibir_feedback_backup(
                        "O arquivo selecionado excede o limite de 10 MB.",
                        eh_erro=True,
                    )
                    return
                try:
                    texto = arquivo.bytes.decode("utf-8-sig")
                    dados = validar_e_carregar_backup_json(texto)
                except (UnicodeDecodeError, ErroBackupInvalido) as erro:
                    _exibir_feedback_backup(
                        f"Backup inválido: {erro}",
                        eh_erro=True,
                    )
                    return
                _abrir_confirmacao_restauracao(
                    dados,
                    arquivo.name or "backup.json",
                )

        pagina.run_task(_selecionar_via_picker)

    def _ao_clicar_restaurar_json(_evento: ft.ControlEvent) -> None:
        if on_confirmar_restauracao is None:
            return
        pagina = _obter_pagina_segura(sheet)
        arquivos_locais = (
            on_listar_backups_locais()
            if on_listar_backups_locais is not None
            else []
        )

        if pagina is None:
            if arquivos_locais:
                _processar_caminho_backup(arquivos_locais[0])
            else:
                _exibir_feedback_backup(
                    "Nenhum arquivo .json encontrado para restaurar.",
                    eh_erro=True,
                )
            return

        def _escolher_local(caminho_escolhido: Path) -> None:
            pagina.pop_dialog()
            _processar_caminho_backup(caminho_escolhido)

        def _abrir_picker_e_fechar() -> None:
            pagina.pop_dialog()
            _acionar_file_picker_sistema(pagina)

        seletor_sistema_cb = (
            _abrir_picker_e_fechar if hasattr(pagina, "run_task") else None
        )
        dialogo_sel = criar_dialogo_selecao_backup_json(
            arquivos_locais=arquivos_locais,
            on_selecionar_caminho=_escolher_local,
            on_abrir_seletor_sistema=seletor_sistema_cb,
            on_fechar=lambda: pagina.pop_dialog(),
            paleta=paleta_atual[0],
        )
        pagina.show_dialog(dialogo_sel)

    botao_exportar_json.on_click = _ao_clicar_exportar_json
    botao_restaurar_json.on_click = _ao_clicar_restaurar_json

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
            cabecalho_modal,
            texto_secao_aparencia,
            linha_tema,
            divisor,
            texto_secao_alerta,
            linha_limiares,
            texto_explicacao_alerta,
            divisor_backup,
            bloco_backup_dados,
            ft.Row(
                controls=[texto_versao],
                alignment=ft.MainAxisAlignment.CENTER,
            ),
            botao_concluir,
        ],
        spacing=ESPACAMENTO_SM,
        scroll=ft.ScrollMode.AUTO,
        tight=True,
    )

    return sheet


__all__ = [
    "criar_bottom_sheet_configuracoes",
    "criar_dialogo_confirmacao_restauracao",
    "criar_dialogo_selecao_backup_json",
]
