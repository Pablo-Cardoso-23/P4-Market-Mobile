"""Testes unitarios e de integracao para a Busca Rapida no Carrinho Ativo."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import flet as ft
import pytest

from models.item import ItemCompra, TipoPromocao
from repositories.compra_repository import CompraRepository
from ui.components.card_item import CardItemCarrinho
from ui.theme import PALETA_CLARA, PALETA_ESCURA, definir_paleta_ativa
from ui.views.carrinho_view import CarrinhoView, filtrar_itens_carrinho


@pytest.fixture(autouse=True)
def _restaurar_paleta_padrao() -> Iterator[None]:
    """Garante restauracao da PALETA_ESCURA ao final de cada teste."""
    definir_paleta_ativa(PALETA_ESCURA)
    try:
        yield
    finally:
        definir_paleta_ativa(PALETA_ESCURA)


def _criar_itens_exemplo() -> list[ItemCompra]:
    """Constroi lista variada com acentuacao PT-BR para testes de filtro."""
    return [
        ItemCompra(
            id=1,
            sessao_id=1,
            nome="Açúcar Cristal 1kg",
            preco_unitario_centavos=500,
            quantidade=1,
        ),
        ItemCompra(
            id=2,
            sessao_id=1,
            nome="Pão Francês",
            preco_unitario_centavos=1200,
            quantidade=1,
        ),
        ItemCompra(
            id=3,
            sessao_id=1,
            nome="Café Torrado 500g",
            preco_unitario_centavos=2000,
            quantidade=2,
            tipo_promocao=TipoPromocao.DESCONTO_PERCENTUAL,
            parametro_promocao="10",
        ),
    ]


class TestFiltrarItensCarrinho:
    """Valida a funcao pura filtrar_itens_carrinho."""

    def test_termo_vazio_ou_espacos_retorna_lista_completa(self) -> None:
        """Retorna todos os itens na ordem original quando o termo e vazio."""
        itens = _criar_itens_exemplo()
        assert filtrar_itens_carrinho(itens, "") == itens
        assert filtrar_itens_carrinho(itens, "   ") == itens

    def test_busca_ignora_maiusculas_e_acentos(self) -> None:
        """Encontra itens com cedilha, til e acentos usando termo sem acento."""
        itens = _criar_itens_exemplo()

        res_acucar = filtrar_itens_carrinho(itens, "acucar")
        assert [i.nome for i in res_acucar] == ["Açúcar Cristal 1kg"]

        res_pao = filtrar_itens_carrinho(itens, "PAO")
        assert [i.nome for i in res_pao] == ["Pão Francês"]

        res_cafe = filtrar_itens_carrinho(itens, "cafe")
        assert [i.nome for i in res_cafe] == ["Café Torrado 500g"]

    def test_correspondencia_parcial_e_ausencia_de_resultados(self) -> None:
        """Suporta busca parcial e retorna lista vazia quando nao ha correspondencia."""
        itens = _criar_itens_exemplo()
        assert [i.nome for i in filtrar_itens_carrinho(itens, "fran")] == [
            "Pão Francês"
        ]
        assert filtrar_itens_carrinho(itens, "chocolate") == []


class TestBuscaRapidaNaCarrinhoView:
    """Valida comportamento reativo, rodape, temas e reset da busca na CarrinhoView."""

    @pytest.mark.parametrize("paleta", [PALETA_ESCURA, PALETA_CLARA])
    def test_busca_mantem_totais_integros_preserva_filtro_e_reseta_ao_fechar(
        self,
        tmp_path: Path,
        paleta: object,
    ) -> None:
        """Valida visibilidade, filtro, rodape integro, tema dinamico e limpeza."""
        definir_paleta_ativa(paleta)  # type: ignore[arg-type]

        repo = CompraRepository(
            tmp_path / f"busca_{getattr(paleta, 'eh_escuro')}.db"
        )
        view = CarrinhoView(repository=repo)

        # Carrinho vazio: barra de busca oculta
        assert view._barra_busca.visible is False

        assert view._sessao.id is not None
        repo.atualizar_limite_sessao(view._sessao.id, 10000)
        for item in _criar_itens_exemplo():
            repo.adicionar_item(
                view._sessao.id,
                ItemCompra(
                    id=None,
                    sessao_id=view._sessao.id,
                    nome=item.nome,
                    preco_unitario_centavos=item.preco_unitario_centavos,
                    quantidade=item.quantidade,
                    tipo_promocao=item.tipo_promocao,
                    parametro_promocao=item.parametro_promocao,
                ),
            )
        view.recarregar_estado(atualizar_tela=False)

        # Total da sessao: 500 + 1200 + 3600 = 5300 (R$ 53,00), economia 400 (R$ 4,00)
        assert view._barra_busca.visible is True
        assert view._texto_total_rodape.value == "R$ 53,00"
        assert view._texto_economia_rodape.value == "R$ 4,00"
        assert len(view._lista_itens.controls) == 3

        # Filtra por "cafe" (sem acento) -> exibe 1 card, mas rodape mantem R$ 53,00
        view._campo_busca.value = "cafe"
        view._ao_alterar_busca(
            SimpleNamespace(control=view._campo_busca)  # type: ignore[arg-type]
        )
        assert view._botao_limpar_busca.visible is True
        assert view._texto_contador_busca.visible is True
        assert view._texto_contador_busca.value == "Exibindo 1 de 3 itens"
        assert len(view._lista_itens.controls) == 1
        assert isinstance(view._lista_itens.controls[0], CardItemCarrinho)
        assert view._lista_itens.controls[0]._item.nome == "Café Torrado 500g"
        assert view._texto_total_rodape.value == "R$ 53,00"
        assert view._texto_economia_rodape.value == "R$ 4,00"
        assert view._barra_orcamento._texto_percentual.value == "53,00%"

        # Alterar quantidade preserva o filtro ativo e atualiza totais reais
        cafe_item = view._lista_itens.controls[0]._item
        view._alterar_quantidade_item(cafe_item, 3)
        assert view._termo_busca == "cafe"
        assert len(view._lista_itens.controls) == 1
        assert view._texto_total_rodape.value == "R$ 71,00"

        # Busca sem resultado exibe estado vazio especifico
        view._campo_busca.value = "inexistente"
        view._ao_alterar_busca(
            SimpleNamespace(control=view._campo_busca)  # type: ignore[arg-type]
        )
        assert view._texto_contador_busca.value == "Exibindo 0 de 3 itens"
        assert len(view._lista_itens.controls) == 1
        assert view._lista_itens.controls[0].data == "estado_vazio_busca"

        # Aplica tema dinamico mantendo cores coerentes
        outra_paleta = PALETA_CLARA if getattr(paleta, "eh_escuro") else PALETA_ESCURA
        view.aplicar_tema(outra_paleta, atualizar_tela=False)
        assert view._campo_busca.bgcolor == outra_paleta.superficie_card
        assert view._campo_busca.color == outra_paleta.texto_principal

        # Limpar busca restaura todos os 3 cards
        view._ao_limpar_busca(None)  # type: ignore[arg-type]
        assert view._termo_busca == ""
        assert view._campo_busca.value == ""
        assert view._texto_contador_busca.visible is False
        assert len(view._lista_itens.controls) == 3

        # Aplica filtro novamente e finaliza compra -> nova sessao inicia limpa
        view._campo_busca.value = "acucar"
        view._ao_alterar_busca(
            SimpleNamespace(control=view._campo_busca)  # type: ignore[arg-type]
        )
        assert view._termo_busca == "acucar"
        view._processar_fechamento(salvar_no_historico=False)
        assert view._termo_busca == ""
        assert view._campo_busca.value == ""
        assert view._barra_busca.visible is False
