"""Componentes reutilizaveis de interface do P4 Market."""

from ui.components.barra_orcamento import BarraOrcamento, converter_entrada_limite_brl
from ui.components.card_item import CardItemCarrinho, formatar_rotulo_promocao
from ui.components.grafico_categorias import GraficoCategorias
from ui.components.grafico_orcamento import (
    GraficoOrcamento,
    calcular_alturas_grafico,
    formatar_data_curta_br,
)
from ui.components.modal_comparador import (
    converter_quantidade_decimal_ui,
    criar_bottom_sheet_comparador,
)
from ui.components.modal_configuracoes import (
    criar_bottom_sheet_configuracoes,
    criar_dialogo_confirmacao_restauracao,
    criar_dialogo_selecao_backup_json,
)
from ui.components.modal_detalhe_compra import (
    criar_dialogo_detalhe_compra,
    formatar_data_hora_br,
)
from ui.components.modal_evolucao_preco import (
    calcular_altura_barra_evolucao_px,
    criar_bottom_sheet_evolucao_preco,
    formatar_data_completa_br,
)
from ui.components.modal_fechamento import (
    criar_dialogo_fechamento,
    criar_dialogo_feedback_gamificacao,
)
from ui.components.modal_item import (
    ErroFormularioItem,
    construir_item_do_formulario,
    converter_preco_brl_ui,
    converter_quantidade_ui,
    criar_bottom_sheet_item,
    montar_parametro_promocao_ui,
)
from ui.components.splash_screen import (
    DURACAO_PADRAO_SPLASH_MS,
    LARGURA_BARRA_ENERGIA_PX,
    SplashScreenP4Market,
)

__all__ = [
    "BarraOrcamento",
    "CardItemCarrinho",
    "DURACAO_PADRAO_SPLASH_MS",
    "ErroFormularioItem",
    "GraficoCategorias",
    "GraficoOrcamento",
    "LARGURA_BARRA_ENERGIA_PX",
    "SplashScreenP4Market",
    "calcular_alturas_grafico",
    "construir_item_do_formulario",
    "converter_entrada_limite_brl",
    "converter_preco_brl_ui",
    "converter_quantidade_decimal_ui",
    "converter_quantidade_ui",
    "criar_bottom_sheet_comparador",
    "criar_bottom_sheet_configuracoes",
    "criar_bottom_sheet_evolucao_preco",
    "criar_bottom_sheet_item",
    "criar_dialogo_confirmacao_restauracao",
    "criar_dialogo_detalhe_compra",
    "criar_dialogo_fechamento",
    "criar_dialogo_feedback_gamificacao",
    "criar_dialogo_selecao_backup_json",
    "calcular_altura_barra_evolucao_px",
    "formatar_data_completa_br",
    "formatar_data_curta_br",
    "formatar_data_hora_br",
    "formatar_rotulo_promocao",
    "montar_parametro_promocao_ui",
]
