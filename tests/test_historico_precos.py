"""Testes unitarios de autocomplete, historico de precos e smoke tests da UI."""

from __future__ import annotations

import ast
from decimal import Decimal
from pathlib import Path

import flet as ft
import pytest

from core import config
from models.item import ItemCompra
from repositories.compra_repository import CompraRepository
from services.historico_precos import (
    COR_PRECO_IGUAL,
    ErroHistoricoPreco,
    TendenciaPreco,
    avaliar_variacao_preco,
)
from ui.components.modal_item import criar_bottom_sheet_item
from ui.views.carrinho_view import CarrinhoView


def _coletar_controles(raiz: ft.Control) -> list[ft.Control]:
    """Percorre recursivamente uma arvore Flet para inspecao em testes."""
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


class TestRepositorioSugestoesHistorico:
    """Valida consultas parametrizadas de autocomplete e ultimo preco no SQLite."""

    def test_buscar_sugestoes_agrupamento_prefixo_e_ignora_descartadas(
        self,
        tmp_path: Path,
    ) -> None:
        """Agrupa por nome, retorna ultimo e menor preco, ordena prefixo e ignora DESCARTADA."""
        repo = CompraRepository(tmp_path / "sugestoes.db")

        # Sessao 1 (SALVA): Arroz mais barato e Leite Integral
        s1 = repo.obter_ou_criar_sessao_ativa()
        assert s1.id is not None
        repo.adicionar_item(
            s1.id,
            ItemCompra(nome="Arroz 5kg", preco_unitario_centavos=2100, quantidade=1),
        )
        repo.adicionar_item(
            s1.id,
            ItemCompra(
                nome="Biscoito de Arroz",
                preco_unitario_centavos=850,
                quantidade=1,
            ),
        )
        repo.finalizar_sessao(s1.id, salvar_no_historico=True)

        # Sessao 2 (DESCARTADA): nao deve influenciar sugestoes ou precos
        s2 = repo.obter_ou_criar_sessao_ativa()
        assert s2.id is not None
        repo.adicionar_item(
            s2.id,
            ItemCompra(
                nome="Arroz Descartado",
                preco_unitario_centavos=9999,
                quantidade=1,
            ),
        )
        repo.adicionar_item(
            s2.id,
            ItemCompra(nome="Arroz 5kg", preco_unitario_centavos=9999, quantidade=1),
        )
        repo.finalizar_sessao(s2.id, salvar_no_historico=False)

        # Sessao 3 (SALVA mais recente): mesmo produto com variacao de caixa e preco maior
        s3 = repo.obter_ou_criar_sessao_ativa()
        assert s3.id is not None
        repo.adicionar_item(
            s3.id,
            ItemCompra(nome="arroz 5kg", preco_unitario_centavos=2500, quantidade=1),
        )
        repo.finalizar_sessao(s3.id, salvar_no_historico=True)

        # Termo com menos de 2 caracteres ou limite <= 0 retorna vazio
        assert repo.buscar_sugestoes_produtos("a") == []
        assert repo.buscar_sugestoes_produtos("   ") == []
        assert repo.buscar_sugestoes_produtos("arroz", limite=0) == []

        sugestoes = repo.buscar_sugestoes_produtos("ARROZ", limite=4)
        assert len(sugestoes) == 2
        # Prefixo "arroz 5kg" deve vir antes de "Biscoito de Arroz"
        assert sugestoes[0].nome.lower() == "arroz 5kg"
        assert sugestoes[0].ultimo_preco_centavos == 2500
        assert sugestoes[0].menor_preco_centavos == 2100
        assert sugestoes[0].vezes_comprado == 2
        assert sugestoes[1].nome == "Biscoito de Arroz"

    def test_buscar_sugestoes_escape_seguro_like(self, tmp_path: Path) -> None:
        """Escapa corretamente '%' e '_' evitando correspondencias coringa indevidas."""
        repo = CompraRepository(tmp_path / "escape_like.db")
        s1 = repo.obter_ou_criar_sessao_ativa()
        assert s1.id is not None
        repo.adicionar_item(
            s1.id,
            ItemCompra(
                nome="Leite 100% Integral",
                preco_unitario_centavos=590,
                quantidade=1,
            ),
        )
        repo.adicionar_item(
            s1.id,
            ItemCompra(
                nome="Leite Desnatado",
                preco_unitario_centavos=520,
                quantidade=1,
            ),
        )
        repo.adicionar_item(
            s1.id,
            ItemCompra(
                nome="Item_Especial",
                preco_unitario_centavos=1200,
                quantidade=1,
            ),
        )
        repo.finalizar_sessao(s1.id, salvar_no_historico=True)

        # Buscar '%%' ou '__' nao deve retornar todos os itens
        assert repo.buscar_sugestoes_produtos("%%") == []
        assert repo.buscar_sugestoes_produtos("__") == []

        # Buscar '100%' deve casar apenas com o item literal que contem '%'
        com_percentual = repo.buscar_sugestoes_produtos("100%")
        assert [s.nome for s in com_percentual] == ["Leite 100% Integral"]

        com_underline = repo.buscar_sugestoes_produtos("Item_")
        assert [s.nome for s in com_underline] == ["Item_Especial"]

    def test_obter_ultimo_preco_produto_encontrado_e_ausente(
        self,
        tmp_path: Path,
    ) -> None:
        """Busca correspondencia exata case-insensitive ignorando sessoes descartadas."""
        repo = CompraRepository(tmp_path / "ultimo_preco.db")
        s1 = repo.obter_ou_criar_sessao_ativa()
        assert s1.id is not None
        repo.adicionar_item(
            s1.id,
            ItemCompra(nome="Cafe 500g", preco_unitario_centavos=1750, quantidade=1),
        )
        repo.finalizar_sessao(s1.id, salvar_no_historico=True)

        s2 = repo.obter_ou_criar_sessao_ativa()
        assert s2.id is not None
        repo.adicionar_item(
            s2.id,
            ItemCompra(nome="Cafe 500g", preco_unitario_centavos=1990, quantidade=1),
        )
        repo.finalizar_sessao(s2.id, salvar_no_historico=True)

        encontrado = repo.obter_ultimo_preco_produto("  cafe 500g ")
        assert encontrado is not None
        assert encontrado.ultimo_preco_centavos == 1990
        assert encontrado.menor_preco_centavos == 1750
        assert encontrado.vezes_comprado == 2

        assert repo.obter_ultimo_preco_produto("Produto Inexistente") is None
        assert repo.obter_ultimo_preco_produto("   ") is None


class TestAvaliarVariacaoPreco:
    """Valida calculo de variacao percentual em Decimal e cores semanticas."""

    def test_mais_barato(self) -> None:
        """Identifica reducao de preco com cor STATUS_ECONOMIA."""
        variacao = avaliar_variacao_preco(
            preco_atual_centavos=1800,
            ultimo_preco_centavos=2000,
        )
        assert variacao.tendencia == TendenciaPreco.MAIS_BARATO
        assert variacao.diferenca_centavos == 200
        assert variacao.percentual_variacao == Decimal("10.0")
        assert variacao.cor_hex == config.STATUS_ECONOMIA
        assert variacao.mensagem == "10,0% mais barato que o último (R$ 20,00)"

    def test_mais_caro_com_arredondamento_half_up(self) -> None:
        """Identifica aumento de preco com arredondamento ROUND_HALF_UP e STATUS_ALERTA."""
        # (2110 - 2000) / 2000 * 100 = 5.5%
        variacao = avaliar_variacao_preco(
            preco_atual_centavos=2110,
            ultimo_preco_centavos=2000,
        )
        assert variacao.tendencia == TendenciaPreco.MAIS_CARO
        assert variacao.diferenca_centavos == 110
        assert variacao.percentual_variacao == Decimal("5.5")
        assert variacao.cor_hex == config.STATUS_ALERTA
        assert variacao.mensagem == "5,5% mais caro que o último (R$ 20,00)"

    def test_preco_igual(self) -> None:
        """Identifica preco identico com cor neutra e percentual 0.0."""
        variacao = avaliar_variacao_preco(
            preco_atual_centavos=2000,
            ultimo_preco_centavos=2000,
        )
        assert variacao.tendencia == TendenciaPreco.IGUAL
        assert variacao.diferenca_centavos == 0
        assert variacao.percentual_variacao == Decimal("0.0")
        assert variacao.cor_hex == COR_PRECO_IGUAL
        assert variacao.mensagem == "Mesmo preço da última compra (R$ 20,00)"

    @pytest.mark.parametrize(
        ("atual", "ultimo"),
        [
            (0, 1000),
            (-100, 1000),
            (1000, 0),
            (1000, -50),
            (10.5, 1000),
            (1000, 20.0),
            (True, 1000),
            (1000, False),
        ],
    )
    def test_rejeita_entradas_invalidas(
        self,
        atual: object,
        ultimo: object,
    ) -> None:
        """Lanca ErroHistoricoPreco para precos <= 0, float ou bool."""
        with pytest.raises(ErroHistoricoPreco):
            avaliar_variacao_preco(
                atual,  # type: ignore[arg-type]
                ultimo,  # type: ignore[arg-type]
            )


class TestDesacoplamentoHistoricoPrecos:
    """Garante via AST que services/historico_precos.py nao importa flet."""

    def test_historico_precos_nao_importa_flet(self) -> None:
        """Proibe qualquer importacao do pacote flet em services/historico_precos.py."""
        caminho = config.DIRETORIO_RAIZ / "services" / "historico_precos.py"
        arvore = ast.parse(caminho.read_text(encoding="utf-8"), filename=str(caminho))
        for no in ast.walk(arvore):
            if isinstance(no, ast.Import):
                for alias in no.names:
                    assert not alias.name.startswith("flet")
            elif isinstance(no, ast.ImportFrom) and no.module:
                assert not no.module.startswith("flet")


class TestSmokeAutocompleteModalECarrinho:
    """Smoke tests do autocomplete e badge de variacao em modal_item e CarrinhoView."""

    def test_modal_item_autocomplete_preenche_preco_e_exibe_variacao(
        self,
        tmp_path: Path,
    ) -> None:
        """Digita no campo Nome, seleciona sugestao e verifica badge de variacao."""
        repo = CompraRepository(tmp_path / "modal_auto.db")
        s1 = repo.obter_ou_criar_sessao_ativa()
        assert s1.id is not None
        repo.adicionar_item(
            s1.id,
            ItemCompra(
                nome="Azeite Extra Virgem",
                preco_unitario_centavos=4000,
                quantidade=1,
            ),
        )
        repo.finalizar_sessao(s1.id, salvar_no_historico=True)

        sheet = criar_bottom_sheet_item(
            on_salvar=lambda _i: None,
            on_cancelar=lambda: None,
            item_existente=None,
            sessao_id=2,
            buscar_sugestoes=repo.buscar_sugestoes_produtos,
        )
        controles = _coletar_controles(sheet)

        campo_nome = next(
            c
            for c in controles
            if isinstance(c, ft.TextField) and c.label == "Nome do produto"
        )
        campo_preco = next(
            c
            for c in controles
            if isinstance(c, ft.TextField) and c.label == "Preço unitário"
        )
        painel_sug = next(
            c
            for c in controles
            if isinstance(c, ft.Container) and c.data == "painel_sugestoes"
        )
        badge_var = next(
            c
            for c in controles
            if isinstance(c, ft.Container) and c.data == "badge_variacao_preco"
        )

        # Digita 'Az' (>= 2 chars) para disparar sugestoes
        campo_nome.value = "Az"
        assert callable(campo_nome.on_change)
        campo_nome.on_change(None)  # type: ignore[arg-type]

        assert painel_sug.visible is True
        controles_sug = _coletar_controles(painel_sug)
        item_sug = next(
            c
            for c in controles_sug
            if isinstance(c, ft.Container)
            and c.data == "sugestao:Azeite Extra Virgem"
        )
        assert callable(item_sug.on_click)
        item_sug.on_click(None)  # type: ignore[arg-type]

        # Nome preenchido, preco pre-preenchido com ultimo pago e painel oculto
        assert campo_nome.value == "Azeite Extra Virgem"
        assert campo_preco.value == "40,00"
        assert painel_sug.visible is False
        assert badge_var.visible is True
        assert isinstance(badge_var.content, ft.Text)
        assert "Mesmo preço da última compra" in (badge_var.content.value or "")

        # Altera preco para 36,00 (10% mais barato) e verifica badge verde
        campo_preco.value = "36,00"
        assert callable(campo_preco.on_change)
        campo_preco.on_change(None)  # type: ignore[arg-type]
        assert badge_var.visible is True
        assert "10,0% mais barato" in (badge_var.content.value or "")
        assert badge_var.content.color == config.STATUS_ECONOMIA

    def test_carrinho_view_instanciacao_com_repositorio_historico(
        self,
        tmp_path: Path,
    ) -> None:
        """Garante instanciacao limpa da CarrinhoView no Flet 1.1.4."""
        repo = CompraRepository(tmp_path / "carrinho_auto.db")
        view = CarrinhoView(repository=repo)
        assert isinstance(view, ft.Column)
