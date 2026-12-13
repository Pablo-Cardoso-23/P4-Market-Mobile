"""Testes da Fase 6: Lista de Compras Previa, CRUD, conversao ao carrinho e UI."""

from __future__ import annotations

import ast
from pathlib import Path

import flet as ft
import pytest

import main as app_main
from core import config
from core.database import inicializar_banco, obter_conexao
from models.item import ItemCompra
from models.lista import (
    ErroValidacaoLista,
    ItemListaCompras,
    TAMANHO_MAXIMO_NOME_LISTA,
    TAMANHO_MAXIMO_OBSERVACAO_LISTA,
)
from repositories.compra_repository import CompraRepository
from repositories.lista_repository import (
    ItemListaNaoEncontradoError,
    ListaRepository,
)
from ui.components.modal_item import criar_bottom_sheet_item
from ui.views.lista_view import ListaView


def _coletar_controles(raiz: ft.Control) -> list[ft.Control]:
    """Percorre recursivamente uma arvore Flet para inspecao em testes."""
    acumulados: list[ft.Control] = [raiz]
    conteudo = getattr(raiz, "content", None)
    if isinstance(conteudo, ft.Control):
        acumulados.extend(_coletar_controles(conteudo))
    for atributo in ("controls", "actions"):
        lista = getattr(raiz, atributo, None)
        if isinstance(lista, list):
            for filho in lista:
                if isinstance(filho, ft.Control):
                    acumulados.extend(_coletar_controles(filho))
    return acumulados


class TestBancoEModeloListaCompras:
    """Valida criacao idempotente da tabela e invariantes de ItemListaCompras."""

    def test_criacao_idempotente_tabela_itens_lista_compras(
        self,
        tmp_path: Path,
    ) -> None:
        """Cria tabela itens_lista_compras sem afetar sessoes_compra e itens_compra."""
        banco = tmp_path / "lista_schema.db"
        inicializar_banco(banco)
        inicializar_banco(banco)

        with obter_conexao(banco) as conexao:
            tabelas = {
                str(r["name"])
                for r in conexao.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table';"
                ).fetchall()
            }
            colunas = {
                str(r["name"])
                for r in conexao.execute(
                    "PRAGMA table_info(itens_lista_compras);"
                ).fetchall()
            }

        assert "sessoes_compra" in tabelas
        assert "itens_compra" in tabelas
        assert "itens_lista_compras" in tabelas
        assert colunas == {"id", "nome", "observacao", "comprado", "criado_em"}

    def test_validacoes_item_lista_compras(self) -> None:
        """Valida trim, limites de caracteres, observacao vazia -> None e tipos."""
        item = ItemListaCompras(
            id=1,
            nome="  Leite Integral  ",
            observacao="  2 caixas  ",
            comprado=False,
            criado_em="2026-12-13T10:30:00+00:00",
        )
        assert item.nome == "Leite Integral"
        assert item.observacao == "2 caixas"

        sem_obs = ItemListaCompras(id=None, nome="Café", observacao="   ")
        assert sem_obs.observacao is None

        with pytest.raises(ErroValidacaoLista):
            ItemListaCompras(id=None, nome="   ")

        with pytest.raises(ErroValidacaoLista):
            ItemListaCompras(
                id=None,
                nome="A" * (TAMANHO_MAXIMO_NOME_LISTA + 1),
            )

        with pytest.raises(ErroValidacaoLista):
            ItemListaCompras(
                id=None,
                nome="Pão",
                observacao="B" * (TAMANHO_MAXIMO_OBSERVACAO_LISTA + 1),
            )

        with pytest.raises(ErroValidacaoLista):
            ItemListaCompras(id=0, nome="Pão")

        with pytest.raises(ErroValidacaoLista):
            ItemListaCompras(
                id=1,
                nome="Pão",
                comprado=1,  # type: ignore[arg-type]
            )

        with pytest.raises(ErroValidacaoLista):
            ItemListaCompras(id=1, nome="Pão", criado_em="data-invalida")


class TestListaRepositoryCRUD:
    """Valida todas as operacoes parametrizadas de ListaRepository."""

    def test_crud_completo_e_ordenacao_pendentes_primeiro(
        self,
        tmp_path: Path,
    ) -> None:
        """Verifica adicao, ordenacao (comprado ASC, id DESC), toggle, remocao e limpeza."""
        repo = ListaRepository(tmp_path / "lista_crud.db")

        i1 = repo.adicionar_item("Arroz", "5kg")
        i2 = repo.adicionar_item("Feijão")
        i3 = repo.adicionar_item("Café", "Torrado")
        assert i1.id is not None and i2.id is not None and i3.id is not None

        # Pendentes mais recentes primeiro: Café (3), Feijão (2), Arroz (1)
        assert [i.nome for i in repo.listar_itens()] == [
            "Café",
            "Feijão",
            "Arroz",
        ]

        # Marca Café como comprado -> vai para o final da listagem
        repo.alternar_comprado(i3.id, True)
        itens_pos_toggle = repo.listar_itens()
        assert [i.nome for i in itens_pos_toggle] == [
            "Feijão",
            "Arroz",
            "Café",
        ]
        assert itens_pos_toggle[-1].comprado is True

        # Remove Arroz individualmente
        repo.remover_item(i1.id)
        assert [i.nome for i in repo.listar_itens()] == ["Feijão", "Café"]

        # Limpa apenas comprados (remove Café, mantem Feijão)
        removidos_comprados = repo.limpar_comprados()
        assert removidos_comprados == 1
        restantes = repo.listar_itens()
        assert len(restantes) == 1
        assert restantes[0].nome == "Feijão"

        # Limpa todos
        removidos_todos = repo.limpar_todos()
        assert removidos_todos == 1
        assert repo.listar_itens() == []

    def test_excecoes_item_inexistente(self, tmp_path: Path) -> None:
        """Lanca ItemListaNaoEncontradoError ao alterar ou excluir ID ausente."""
        repo = ListaRepository(tmp_path / "lista_erros.db")

        with pytest.raises(ItemListaNaoEncontradoError):
            repo.alternar_comprado(999, True)

        with pytest.raises(ItemListaNaoEncontradoError):
            repo.remover_item(999)


class TestDesacoplamentoLista:
    """Garante via AST que models/lista.py e repositories/lista_repository.py nao importam flet."""

    @pytest.mark.parametrize(
        "caminho_relativo",
        [
            Path("models/lista.py"),
            Path("repositories/lista_repository.py"),
        ],
    )
    def test_modulos_base_lista_nao_importam_flet(
        self,
        caminho_relativo: Path,
    ) -> None:
        """Inspeciona AST proibindo qualquer dependencia do pacote flet."""
        caminho = config.DIRETORIO_RAIZ / caminho_relativo
        arvore = ast.parse(caminho.read_text(encoding="utf-8"), filename=str(caminho))
        for no in ast.walk(arvore):
            if isinstance(no, ast.Import):
                for alias in no.names:
                    assert not alias.name.startswith("flet")
            elif isinstance(no, ast.ImportFrom) and no.module:
                assert not no.module.startswith("flet")


class TestFluxoConversaoESmokeUI:
    """Valida conversao da Lista para o Carrinho, nome_inicial no modal e 3 abas no main.py."""

    def test_conversao_lista_para_carrinho_sincroniza_carrinho_view(
        self,
        tmp_path: Path,
    ) -> None:
        """Enviar item da ListaView adiciona na sessao ativa, marca comprado e sincroniza CarrinhoView."""
        banco = tmp_path / "fluxo_integrado.db"
        compra_repo = CompraRepository(banco)
        lista_repo = ListaRepository(banco)

        carrinho, lista_view, _dashboard = app_main.criar_conjunto_views(
            compra_repository=compra_repo,
            lista_repository=lista_repo,
        )

        # Inclusao rapida via ListaView (valida tambem rejeicao de vazio sem crash)
        assert lista_view.adicionar_rapido("   ", atualizar_tela=False) is None
        item_planejado = lista_view.adicionar_rapido(
            "Azeite Extra Virgem",
            "500ml",
            atualizar_tela=False,
        )
        assert item_planejado is not None
        assert item_planejado.comprado is False
        assert len(carrinho.itens_ativos) == 0

        # Converte item planejado em compra real na sessao ativa
        item_compra = ItemCompra(
            nome=item_planejado.nome,
            preco_unitario_centavos=3890,
            quantidade=1,
        )
        lista_view.converter_item_para_carrinho(
            item_lista=item_planejado,
            item_compra=item_compra,
            atualizar_tela=False,
        )

        # Item na lista deve estar marcado como comprado
        assert len(lista_view.itens) == 1
        assert lista_view.itens[0].comprado is True

        # CarrinhoView deve ter sido recarregada automaticamente via callback
        assert len(carrinho.itens_ativos) == 1
        assert carrinho.itens_ativos[0].nome == "Azeite Extra Virgem"
        assert carrinho.sessao_ativa.total_gasto_centavos == 3890

    def test_modal_item_com_nome_inicial_e_historico_e_navbar_3_abas(
        self,
        tmp_path: Path,
    ) -> None:
        """Valida pre-preenchimento de nome_inicial + ultimo preco e NavigationBar com 3 abas."""
        repo = CompraRepository(tmp_path / "modal_nome_inicial.db")
        s1 = repo.obter_ou_criar_sessao_ativa()
        assert s1.id is not None
        repo.adicionar_item(
            s1.id,
            ItemCompra(
                nome="Leite Integral",
                preco_unitario_centavos=549,
                quantidade=1,
            ),
        )
        repo.finalizar_sessao(s1.id, salvar_no_historico=True)

        sheet = criar_bottom_sheet_item(
            on_salvar=lambda _i: None,
            on_cancelar=lambda: None,
            nome_inicial="Leite Integral",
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
        assert campo_nome.value == "Leite Integral"
        assert campo_preco.value == "5,49"

        barra_nav = app_main.criar_barra_navegacao(on_change=lambda _e: None)
        assert isinstance(barra_nav, ft.NavigationBar)
        assert barra_nav.selected_index == 0
        rotulos_abas = [d.label for d in barra_nav.destinations]
        assert rotulos_abas == ["Carrinho", "Lista", "Dashboard"]

        lista_view = ListaView(
            lista_repository=ListaRepository(tmp_path / "smoke_lista.db"),
            compra_repository=repo,
        )
        assert isinstance(lista_view, ft.Column)
