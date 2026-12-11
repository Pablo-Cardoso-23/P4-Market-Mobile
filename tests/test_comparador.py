"""Testes unitarios do servico comparador e smoke tests do modal no Flet 1.1.4."""

from __future__ import annotations

import ast
from decimal import Decimal
from pathlib import Path

import flet as ft
import pytest

from core import config
from repositories.compra_repository import CompraRepository
from services.comparador import (
    ErroComparacaoInvalida,
    OpcaoProduto,
    UnidadeMedida,
    comparar_opcoes,
)
from ui.components.modal_comparador import (
    converter_quantidade_decimal_ui,
    criar_bottom_sheet_comparador,
)
from ui.views.carrinho_view import CarrinhoView


def _coletar_controles(raiz: ft.Control) -> list[ft.Control]:
    """Percorre recursivamente uma arvore Flet para inspecao em smoke tests."""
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


class TestComparadorServico:
    """Valida normalizacao em Decimal e regras de dominio de services/comparador.py."""

    def test_comparacao_massa_unidades_diferentes_g_vs_kg(self) -> None:
        """Compara 800 g por R$ 14,90 contra 1,2 kg por R$ 21,50."""
        opcao_a = OpcaoProduto(
            rotulo="Opção A",
            preco_centavos=1490,
            quantidade=Decimal("800"),
            unidade=UnidadeMedida.G,
        )
        opcao_b = OpcaoProduto(
            rotulo="Opção B",
            preco_centavos=2150,
            quantidade=Decimal("1.2"),
            unidade=UnidadeMedida.KG,
        )

        resultado = comparar_opcoes(opcao_a, opcao_b)
        assert resultado.vencedora == "B"
        assert resultado.rotulo_unidade_base == "kg"
        # 14.90 / 0.8 = 18.625 -> 18.63
        assert resultado.preco_base_a == Decimal("18.63")
        # 21.50 / 1.2 = 17.9166... -> 17.92
        assert resultado.preco_base_b == Decimal("17.92")
        # (18.625 - 17.916666...) / 18.625 * 100 = 3.803... -> 3.8
        assert resultado.percentual_economia == Decimal("3.8")
        assert "Opção B compensa mais" in resultado.resumo_texto
        assert "3,8%" in resultado.resumo_texto
        assert "kg" in resultado.resumo_texto

    def test_comparacao_volume_ml_vs_l(self) -> None:
        """Compara 350 ml por R$ 4,50 contra 2 L por R$ 11,00."""
        opcao_a = OpcaoProduto(
            rotulo="Opção A",
            preco_centavos=450,
            quantidade=Decimal("350"),
            unidade=UnidadeMedida.ML,
        )
        opcao_b = OpcaoProduto(
            rotulo="Opção B",
            preco_centavos=1100,
            quantidade=Decimal("2"),
            unidade=UnidadeMedida.L,
        )

        resultado = comparar_opcoes(opcao_a, opcao_b)
        assert resultado.vencedora == "B"
        assert resultado.rotulo_unidade_base == "L"
        assert resultado.preco_base_a == Decimal("12.86")
        assert resultado.preco_base_b == Decimal("5.50")
        assert resultado.percentual_economia == Decimal("57.2")

    def test_comparacao_contagem_unidades(self) -> None:
        """Compara 12 un por R$ 18,00 contra 18 un por R$ 28,80."""
        opcao_a = OpcaoProduto(
            rotulo="Opção A",
            preco_centavos=1800,
            quantidade=Decimal("12"),
            unidade=UnidadeMedida.UN,
        )
        opcao_b = OpcaoProduto(
            rotulo="Opção B",
            preco_centavos=2880,
            quantidade=Decimal("18"),
            unidade=UnidadeMedida.UN,
        )

        resultado = comparar_opcoes(opcao_a, opcao_b)
        assert resultado.vencedora == "A"
        assert resultado.rotulo_unidade_base == "un"
        assert resultado.preco_base_a == Decimal("1.50")
        assert resultado.preco_base_b == Decimal("1.60")
        # (1.60 - 1.50) / 1.60 * 100 = 6.25 -> ROUND_HALF_UP = 6.3
        assert resultado.percentual_economia == Decimal("6.3")

    def test_empate_exato_500g_vs_1kg(self) -> None:
        """Identifica empate exato entre 500 g a R$ 10,00 e 1 kg a R$ 20,00."""
        opcao_a = OpcaoProduto(
            rotulo="Opção A",
            preco_centavos=1000,
            quantidade=Decimal("500"),
            unidade=UnidadeMedida.G,
        )
        opcao_b = OpcaoProduto(
            rotulo="Opção B",
            preco_centavos=2000,
            quantidade=Decimal("1"),
            unidade=UnidadeMedida.KG,
        )

        resultado = comparar_opcoes(opcao_a, opcao_b)
        assert resultado.vencedora is None
        assert resultado.preco_base_a == Decimal("20.00")
        assert resultado.preco_base_b == Decimal("20.00")
        assert resultado.percentual_economia == Decimal("0.0")
        assert "Empate exato" in resultado.resumo_texto

    def test_rejeita_unidades_incompativeis(self) -> None:
        """Lanca ErroComparacaoInvalida ao comparar kg com L."""
        opcao_massa = OpcaoProduto(
            rotulo="Opção A",
            preco_centavos=1000,
            quantidade=Decimal("1"),
            unidade=UnidadeMedida.KG,
        )
        opcao_volume = OpcaoProduto(
            rotulo="Opção B",
            preco_centavos=1000,
            quantidade=Decimal("1"),
            unidade=UnidadeMedida.L,
        )

        with pytest.raises(ErroComparacaoInvalida):
            comparar_opcoes(opcao_massa, opcao_volume)

    @pytest.mark.parametrize("preco_invalido", [0, -100, 10.5, True])
    def test_rejeita_preco_invalido_ou_nao_positivo(
        self,
        preco_invalido: object,
    ) -> None:
        """Rejeita preco <= 0, float e bool em OpcaoProduto."""
        with pytest.raises(ErroComparacaoInvalida):
            OpcaoProduto(
                rotulo="Opção A",
                preco_centavos=preco_invalido,  # type: ignore[arg-type]
                quantidade=Decimal("1"),
                unidade=UnidadeMedida.KG,
            )

    @pytest.mark.parametrize(
        "qtd_invalida",
        [Decimal("0"), Decimal("-5"), Decimal("NaN"), 1.5, True],
    )
    def test_rejeita_quantidade_invalida_ou_float(
        self,
        qtd_invalida: object,
    ) -> None:
        """Rejeita quantidade <= 0, NaN, float e bool em OpcaoProduto."""
        with pytest.raises(ErroComparacaoInvalida):
            OpcaoProduto(
                rotulo="Opção A",
                preco_centavos=1000,
                quantidade=qtd_invalida,  # type: ignore[arg-type]
                unidade=UnidadeMedida.KG,
            )


class TestDesacoplamentoComparador:
    """Garante via AST que services/comparador.py nao importa flet."""

    def test_comparador_nao_importa_flet(self) -> None:
        """Proibe qualquer importacao do pacote flet em services/comparador.py."""
        caminho = config.DIRETORIO_RAIZ / "services" / "comparador.py"
        arvore = ast.parse(caminho.read_text(encoding="utf-8"), filename=str(caminho))
        for no in ast.walk(arvore):
            if isinstance(no, ast.Import):
                for alias in no.names:
                    assert not alias.name.startswith("flet")
            elif isinstance(no, ast.ImportFrom) and no.module:
                assert not no.module.startswith("flet")


class TestModalComparadorECarrinho:
    """Smoke tests do modal_comparador.py e do botao na CarrinhoView."""

    def test_parser_quantidade_decimal_ui(self) -> None:
        """Aceita virgula ou ponto e rejeita entradas vazias ou <= 0."""
        assert converter_quantidade_decimal_ui("1,2") == Decimal("1.2")
        assert converter_quantidade_decimal_ui("800") == Decimal("800")
        with pytest.raises(ErroComparacaoInvalida):
            converter_quantidade_decimal_ui("")
        with pytest.raises(ErroComparacaoInvalida):
            converter_quantidade_decimal_ui("0")

    def test_smoke_modal_comparador_e_troca_familia(self) -> None:
        """Instancia modal_comparador sem Dropdown e valida calculo em tempo real."""
        sheet = criar_bottom_sheet_comparador(on_fechar=lambda: None)
        assert isinstance(sheet, ft.BottomSheet)

        controles = _coletar_controles(sheet)
        assert not any(isinstance(c, ft.Dropdown) for c in controles)

        campos_preco = [
            c for c in controles if isinstance(c, ft.TextField) and c.label == "Preço"
        ]
        campos_qtd = [
            c
            for c in controles
            if isinstance(c, ft.TextField) and c.label == "Quantidade"
        ]
        assert len(campos_preco) == 2
        assert len(campos_qtd) == 2

        # Preenche 800 g por R$ 14,90 (A) vs 1,2 kg por R$ 21,50 (B)
        campos_preco[0].value = "14,90"
        campos_qtd[0].value = "800"
        campos_preco[1].value = "21,50"
        campos_qtd[1].value = "1,2"
        assert callable(campos_qtd[1].on_change)
        campos_qtd[1].on_change(None)  # type: ignore[arg-type]

        textos = [
            c.value
            for c in controles
            if isinstance(c, ft.Text) and isinstance(c.value, str)
        ]
        assert any("Opção B compensa mais" in t for t in textos)

        # Testa troca para familia VOLUME via pill
        pill_volume = next(
            c
            for c in controles
            if isinstance(c, ft.Container) and c.data == "FAMILIA:VOLUME"
        )
        assert callable(pill_volume.on_click)
        pill_volume.on_click(None)  # type: ignore[arg-type]

    def test_carrinho_view_possui_botao_comparador(self, tmp_path: Path) -> None:
        """Verifica presenca do botao discreto de 48 px na CarrinhoView."""
        repo = CompraRepository(tmp_path / "carrinho_comparador.db")
        view = CarrinhoView(repository=repo)
        controles = _coletar_controles(view)

        botao_container = next(
            c
            for c in controles
            if isinstance(c, ft.Container) and c.data == "botao_comparador"
        )
        assert isinstance(botao_container.content, ft.IconButton)
        assert botao_container.content.tooltip == "Comparar preços"
        assert botao_container.content.width == 48
        assert botao_container.content.height == 48
