"""Testes unitarios de validacao de entradas PT-BR e smoke tests da camada UI."""

from __future__ import annotations

from pathlib import Path

import flet as ft
import pytest

import main as app_main
from models.item import ItemCompra, TipoPromocao
from repositories.compra_repository import CompraRepository
from services.gamificacao import avaliar_orcamento_atual, gerar_feedback_compra
from ui.components.barra_orcamento import (
    BarraOrcamento,
    ErroEntradaOrcamento,
    converter_entrada_limite_brl,
)
from ui.components.card_item import CardItemCarrinho, formatar_rotulo_promocao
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
from ui.views.carrinho_view import CarrinhoView


class TestParsersEValidacoesUI:
    """Valida conversao defensiva de entradas PT-BR para a camada de servico."""

    @pytest.mark.parametrize(
        ("texto", "esperado"),
        [
            ("", None),
            ("   ", None),
            ("250", 25000),
            ("250,00", 25000),
            ("250.50", 25050),
            ("R$ 1.200,75", 120075),
        ],
    )
    def test_converter_entrada_limite_brl_validos(
        self,
        texto: str,
        esperado: int | None,
    ) -> None:
        """Converte limites em PT-BR para centavos ou None quando vazio."""
        assert converter_entrada_limite_brl(texto) == esperado

    @pytest.mark.parametrize("invalido", ["0", "0,00", "-10", "abc", "12,34,56"])
    def test_converter_entrada_limite_brl_rejeita_invalidos(
        self,
        invalido: str,
    ) -> None:
        """Rejeita limites zerados, negativos ou malformados."""
        with pytest.raises(ErroEntradaOrcamento):
            converter_entrada_limite_brl(invalido)

    @pytest.mark.parametrize(
        ("texto", "esperado"),
        [
            ("12,90", 1290),
            ("12.90", 1290),
            ("0,00", 0),
            ("R$ 1.234,56", 123456),
        ],
    )
    def test_converter_preco_brl_ui(self, texto: str, esperado: int) -> None:
        """Aceita virgula, ponto e prefixo R$ sem usar float."""
        assert converter_preco_brl_ui(texto) == esperado

    def test_converter_preco_e_quantidade_erros_com_campo(self) -> None:
        """Atribui o campo correto nas excecoes de validacao do formulario."""
        with pytest.raises(ErroFormularioItem) as exc_preco:
            converter_preco_brl_ui("")
        assert exc_preco.value.campo == "preco"

        with pytest.raises(ErroFormularioItem) as exc_qtd:
            converter_quantidade_ui("0")
        assert exc_qtd.value.campo == "quantidade"

    def test_construir_item_do_formulario_todas_promocoes(self) -> None:
        """Valida construcao e calculo de itens para todas as modalidades de promocao."""
        item_padrao, calc_padrao = construir_item_do_formulario(
            nome_texto="Cafe 500g",
            preco_texto="18,90",
            quantidade_texto="2",
            tipo_promocao=TipoPromocao.NENHUMA,
        )
        assert item_padrao.subtotal_centavos == 3780
        assert calc_padrao.economia_centavos == 0

        item_perc, calc_perc = construir_item_do_formulario(
            nome_texto="Azeite",
            preco_texto="40,00",
            quantidade_texto="1",
            tipo_promocao=TipoPromocao.DESCONTO_PERCENTUAL,
            texto_percentual="15",
        )
        assert item_perc.subtotal_centavos == 3400
        assert calc_perc.economia_centavos == 600

        item_promo, calc_promo = construir_item_do_formulario(
            nome_texto="Queijo",
            preco_texto="25,00",
            quantidade_texto="2",
            tipo_promocao=TipoPromocao.PRECO_PROMOCIONAL,
            texto_preco_promocional="19,90",
        )
        assert item_promo.parametro_promocao == "1990"
        assert calc_promo.subtotal_centavos == 3980
        assert calc_promo.economia_centavos == 1020

        item_leve, calc_leve = construir_item_do_formulario(
            nome_texto="Leite",
            preco_texto="5,00",
            quantidade_texto="5",
            tipo_promocao=TipoPromocao.LEVE_X_PAGUE_Y,
            texto_leve_x="3",
            texto_pague_y="2",
        )
        assert item_leve.parametro_promocao == "3:2"
        assert calc_leve.subtotal_centavos == 2000
        assert calc_leve.economia_centavos == 500

    def test_construir_item_rejeita_entradas_invalidas_sem_excecao_nao_tratada(
        self,
    ) -> None:
        """Retorna ErroFormularioItem com campo alvo para falhas de validacao."""
        with pytest.raises(ErroFormularioItem) as exc_nome:
            construir_item_do_formulario(
                nome_texto="   ",
                preco_texto="10,00",
                quantidade_texto="1",
                tipo_promocao=TipoPromocao.NENHUMA,
            )
        assert exc_nome.value.campo == "nome"

        with pytest.raises(ErroFormularioItem) as exc_promo:
            construir_item_do_formulario(
                nome_texto="Iogurte",
                preco_texto="10,00",
                quantidade_texto="3",
                tipo_promocao=TipoPromocao.LEVE_X_PAGUE_Y,
                texto_leve_x="3",
                texto_pague_y="3",
            )
        assert exc_promo.value.campo == "pague_y"

        assert (
            montar_parametro_promocao_ui(
                TipoPromocao.PRECO_PROMOCIONAL,
                texto_preco_promocional="7,50",
            )
            == "750"
        )


class TestSmokeComponentesEViewFlet:
    """Smoke tests garantindo instanciacao limpa dos componentes no Flet 1.1.4."""

    def test_instanciacao_componentes_e_modais(self, tmp_path: Path) -> None:
        """Instancia todos os componentes de ui/components/ sem erros ou warnings."""
        status = avaliar_orcamento_atual(5363, 10000)
        barra = BarraOrcamento(
            total_gasto_centavos=5363,
            limite_centavos=10000,
            status=status,
            on_alterar_limite=lambda _v: None,
        )
        assert isinstance(barra, ft.Container)
        assert barra._texto_percentual.value == "53,63%"
        assert "Orçamento seguro (53,63%)" in (barra._texto_aviso.value or "")

        item = ItemCompra(
            id=1,
            sessao_id=1,
            nome="Leite Integral",
            preco_unitario_centavos=500,
            quantidade=5,
            tipo_promocao=TipoPromocao.LEVE_X_PAGUE_Y,
            parametro_promocao="3:2",
            subtotal_centavos=2000,
            economia_centavos=500,
        )
        assert formatar_rotulo_promocao(item) == "Leve 3 Pague 2"

        card = CardItemCarrinho(
            item=item,
            on_alterar_quantidade=lambda _i, _q: None,
            on_editar=lambda _i: None,
            on_excluir=lambda _i: None,
        )
        assert isinstance(card, ft.Container)

        sheet_novo = criar_bottom_sheet_item(
            on_salvar=lambda _i: None,
            on_cancelar=lambda: None,
            item_existente=None,
            sessao_id=1,
        )
        sheet_edicao = criar_bottom_sheet_item(
            on_salvar=lambda _i: None,
            on_cancelar=lambda: None,
            item_existente=item,
            sessao_id=1,
        )
        assert isinstance(sheet_novo, ft.BottomSheet)
        assert isinstance(sheet_edicao, ft.BottomSheet)

        repo = CompraRepository(tmp_path / "smoke_modais.db")
        sessao = repo.obter_ou_criar_sessao_ativa()
        dialogo_fechamento = criar_dialogo_fechamento(
            sessao=sessao,
            itens=[item],
            status_orcamento=status,
            on_confirmar=lambda _salvar: None,
            on_cancelar=lambda: None,
        )
        assert isinstance(dialogo_fechamento, ft.AlertDialog)

        feedback = gerar_feedback_compra(sessao)
        dialogo_feedback = criar_dialogo_feedback_gamificacao(
            feedback=feedback,
            on_concluir=lambda: None,
        )
        assert isinstance(dialogo_feedback, ft.AlertDialog)

    def test_carrinho_view_fluxo_completo_e_main_placeholder(
        self,
        tmp_path: Path,
    ) -> None:
        """Instancia CarrinhoView e placeholder de main.py validando auto-save."""
        repo = CompraRepository(tmp_path / "smoke_carrinho.db")
        compras_salvas_notificadas: list[bool] = []

        view = CarrinhoView(
            repository=repo,
            on_compra_salva=lambda: compras_salvas_notificadas.append(True),
        )
        assert isinstance(view, ft.Column)
        assert view.sessao_ativa.id is not None
        assert len(view.itens_ativos) == 0

        # Simula inclusao via repositorio e recarregamento na view
        repo.adicionar_item(
            view.sessao_ativa.id,
            ItemCompra(
                nome="Arroz 5kg",
                preco_unitario_centavos=2500,
                quantidade=2,
            ),
        )
        view.recarregar_estado(atualizar_tela=False)
        assert len(view.itens_ativos) == 1
        assert view.sessao_ativa.total_gasto_centavos == 5000

        # Valida finalizacao salvando no historico e disparo de on_compra_salva
        view._processar_fechamento(salvar_no_historico=True)
        assert compras_salvas_notificadas == [True]
        assert len(repo.listar_sessoes_salvas()) == 1
        assert len(view.itens_ativos) == 0

        carrinho, dashboard = app_main.criar_views_principais(repo)
        assert isinstance(carrinho, CarrinhoView)
        assert isinstance(dashboard, ft.Column)
        assert callable(app_main.main)

    def test_seletor_promocao_grade_2x2_criacao_e_edicao(self) -> None:
        """Valida troca de TipoPromocao na grade 2x2 na criacao e na edicao."""

        def _coletar_controles(raiz: ft.Control) -> list[ft.Control]:
            acumulados: list[ft.Control] = [raiz]
            conteudo = getattr(raiz, "content", None)
            if isinstance(conteudo, ft.Control):
                acumulados.extend(_coletar_controles(conteudo))
            filhos = getattr(raiz, "controls", None)
            if isinstance(filhos, list):
                for filho in filhos:
                    if isinstance(filho, ft.Control):
                        acumulados.extend(_coletar_controles(filho))
            return acumulados

        sheet_novo = criar_bottom_sheet_item(
            on_salvar=lambda _i: None,
            on_cancelar=lambda: None,
            item_existente=None,
            sessao_id=1,
        )
        controles_novo = _coletar_controles(sheet_novo)
        assert not any(isinstance(c, ft.Dropdown) for c in controles_novo)

        cards_novo: dict[str, ft.Container] = {
            str(c.data): c
            for c in controles_novo
            if isinstance(c, ft.Container)
            and c.data in {t.value for t in TipoPromocao}
        }
        assert set(cards_novo.keys()) == {t.value for t in TipoPromocao}
        assert cards_novo[TipoPromocao.NENHUMA.value].bgcolor == "#2A1245"
        assert cards_novo[TipoPromocao.DESCONTO_PERCENTUAL.value].bgcolor == "#181224"

        campos_texto_novo = {
            c.label: c for c in controles_novo if isinstance(c, ft.TextField)
        }
        assert campos_texto_novo["Percentual de desconto"].visible is False
        assert campos_texto_novo["Preço promocional unitário"].visible is False

        # Simula clique no card de Desconto (%)
        clique_desconto = cards_novo[TipoPromocao.DESCONTO_PERCENTUAL.value].on_click
        assert callable(clique_desconto)
        clique_desconto(None)  # type: ignore[arg-type]

        assert cards_novo[TipoPromocao.DESCONTO_PERCENTUAL.value].bgcolor == "#2A1245"
        assert cards_novo[TipoPromocao.NENHUMA.value].bgcolor == "#181224"
        assert campos_texto_novo["Percentual de desconto"].visible is True
        assert campos_texto_novo["Preço promocional unitário"].visible is False

        # Simula clique no card de Preco promocional
        clique_promo = cards_novo[TipoPromocao.PRECO_PROMOCIONAL.value].on_click
        assert callable(clique_promo)
        clique_promo(None)  # type: ignore[arg-type]

        assert cards_novo[TipoPromocao.PRECO_PROMOCIONAL.value].bgcolor == "#2A1245"
        assert campos_texto_novo["Percentual de desconto"].visible is False
        assert campos_texto_novo["Preço promocional unitário"].visible is True

        # Modo edicao deve iniciar com a promocao do item ja selecionada
        item_editado = ItemCompra(
            id=10,
            sessao_id=1,
            nome="Iogurte",
            preco_unitario_centavos=600,
            quantidade=3,
            tipo_promocao=TipoPromocao.LEVE_X_PAGUE_Y,
            parametro_promocao="3:2",
            subtotal_centavos=1200,
            economia_centavos=600,
        )
        sheet_edicao = criar_bottom_sheet_item(
            on_salvar=lambda _i: None,
            on_cancelar=lambda: None,
            item_existente=item_editado,
            sessao_id=1,
        )
        controles_edicao = _coletar_controles(sheet_edicao)
        cards_edicao: dict[str, ft.Container] = {
            str(c.data): c
            for c in controles_edicao
            if isinstance(c, ft.Container)
            and c.data in {t.value for t in TipoPromocao}
        }
        assert cards_edicao[TipoPromocao.LEVE_X_PAGUE_Y.value].bgcolor == "#2A1245"
        assert cards_edicao[TipoPromocao.NENHUMA.value].bgcolor == "#181224"
        campos_edicao = {
            c.label: c for c in controles_edicao if isinstance(c, ft.TextField)
        }
        assert campos_edicao["Leve"].value == "3"
        assert campos_edicao["Pague"].value == "2"
