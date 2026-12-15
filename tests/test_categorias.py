"""Testes da Fase 2.4: Categorias de itens e Raio-X de gastos por categoria."""

from __future__ import annotations

import ast
from collections.abc import Generator
import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import io
from pathlib import Path
from types import SimpleNamespace

import flet as ft
import pytest

from core import config
from core.database import inicializar_banco, obter_conexao
from models.item import (
    CategoriaItem,
    ErroValidacaoDominio,
    ErroValidacaoItem,
    ItemCompra,
    SugestaoProduto,
    TipoPromocao,
)
from repositories.compra_repository import CompraRepository, ValidacaoRepositorioError
from services.categorias import (
    ErroCategoriaAnalitica,
    ItemRaioXCategoria,
    calcular_raiox_categorias,
    formatar_percentual_categoria_pt_br,
    obter_rotulo_categoria,
)
from services.exportacao import gerar_csv_historico
from services.gamificacao import gerar_feedback_compra
from ui.components.card_item import CardItemCarrinho
from ui.components.grafico_categorias import GraficoCategorias
from ui.components.modal_detalhe_compra import criar_dialogo_detalhe_compra
from ui.components.modal_item import construir_item_do_formulario, criar_bottom_sheet_item
from ui.theme import PALETA_CLARA, PALETA_ESCURA, PaletaTema, definir_paleta_ativa
from ui.views.carrinho_view import CarrinhoView
from ui.views.dashboard_view import DashboardView


@pytest.fixture(autouse=True)
def restaurar_paleta_padrao() -> Generator[None, None, None]:
    """Garante restauracao da PALETA_ESCURA apos cada teste."""
    definir_paleta_ativa(PALETA_ESCURA)
    try:
        yield
    finally:
        definir_paleta_ativa(PALETA_ESCURA)


def _coletar_controles(raiz: ft.Control) -> list[ft.Control]:
    """Percorre recursivamente a arvore Flet retornando todos os controles."""
    visitados: list[ft.Control] = []
    fila: list[ft.Control] = [raiz]
    while fila:
        atual = fila.pop(0)
        visitados.append(atual)
        for attr in ("content", "title", "leading", "trailing"):
            filho = getattr(atual, attr, None)
            if isinstance(filho, ft.Control):
                fila.append(filho)
        for attr_lista in ("controls", "actions"):
            lista = getattr(atual, attr_lista, None)
            if isinstance(lista, list):
                for elem in lista:
                    if isinstance(elem, ft.Control):
                        fila.append(elem)
    return visitados


def _coletar_textos(raiz: ft.Control) -> list[str]:
    """Extrai todos os valores textuais de controles ft.Text na arvore."""
    return [
        c.value
        for c in _coletar_controles(raiz)
        if isinstance(c, ft.Text) and isinstance(c.value, str)
    ]


import sqlite3


def _criar_evento_falso(controle: ft.Control) -> SimpleNamespace:
    """Cria evento sintetico compativel com handlers on_click/on_change no Flet 1.1.4."""
    return SimpleNamespace(control=controle, name="click", data="")


class TestMigracaoSchemaCategoria:
    """Valida migracao idempotente da coluna categoria em bancos SQLite legados."""

    def test_migracao_banco_legado_sem_coluna_categoria_preserva_itens(
        self,
        tmp_path: Path,
    ) -> None:
        """Banco antigo sem coluna categoria ganha DEFAULT 'outros' sem perder dados."""
        banco_legado = tmp_path / "legado_sem_categoria.db"

        conexao_raw = sqlite3.connect(banco_legado)
        try:
            conexao_raw.executescript(
                """
                CREATE TABLE sessoes_compra (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    data_inicio TEXT NOT NULL,
                    data_fim TEXT,
                    limite_centavos INTEGER,
                    total_gasto_centavos INTEGER NOT NULL DEFAULT 0,
                    total_economizado_centavos INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL
                );
                CREATE TABLE itens_compra (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sessao_id INTEGER NOT NULL,
                    nome TEXT NOT NULL,
                    preco_unitario_centavos INTEGER NOT NULL,
                    quantidade INTEGER NOT NULL,
                    tipo_promocao TEXT NOT NULL,
                    parametro_promocao TEXT,
                    subtotal_centavos INTEGER NOT NULL,
                    economia_centavos INTEGER NOT NULL,
                    FOREIGN KEY (sessao_id) REFERENCES sessoes_compra(id) ON DELETE CASCADE
                );
                INSERT INTO sessoes_compra (
                    id, data_inicio, data_fim, limite_centavos,
                    total_gasto_centavos, total_economizado_centavos, status
                ) VALUES (1, '2026-03-01T10:00:00+00:00', '2026-03-01T10:30:00+00:00', 10000, 2500, 0, 'SALVA');
                INSERT INTO itens_compra (
                    id, sessao_id, nome, preco_unitario_centavos, quantidade,
                    tipo_promocao, parametro_promocao, subtotal_centavos, economia_centavos
                ) VALUES (1, 1, 'Item Legado', 1250, 2, 'NENHUMA', NULL, 2500, 0);
                """
            )
            conexao_raw.commit()
        finally:
            conexao_raw.close()

        # Executa inicializar_banco duas vezes para provar idempotencia
        inicializar_banco(banco_legado)
        inicializar_banco(banco_legado)

        with obter_conexao(banco_legado) as conexao:
            colunas = {
                str(linha["name"])
                for linha in conexao.execute("PRAGMA table_info(itens_compra)").fetchall()
            }
            assert "categoria" in colunas
            assert "unidade" in colunas
            assert "peso_gramas" in colunas

        repo = CompraRepository(banco_legado)
        itens = repo.listar_itens_sessao(1)
        assert len(itens) == 1
        assert itens[0].nome == "Item Legado"
        assert itens[0].categoria == CategoriaItem.OUTROS


class TestModelosEServicoCategorias:
    """Valida modelos, rotulos PT-BR, calculos em Decimal e desacoplamento do Flet."""

    def test_servico_categorias_nao_importa_flet_nem_usa_float(self) -> None:
        """Audita AST de services/categorias.py garantindo zero import de flet e zero float."""
        caminho = config.DIRETORIO_RAIZ / "services" / "categorias.py"
        arvore = ast.parse(caminho.read_text(encoding="utf-8"), filename=str(caminho))
        for no in ast.walk(arvore):
            if isinstance(no, ast.Import):
                for alias in no.names:
                    assert not alias.name.startswith("flet")
            elif isinstance(no, ast.ImportFrom) and no.module:
                assert not no.module.startswith("flet")
            elif isinstance(no, ast.Call) and isinstance(no.func, ast.Name):
                assert no.func.id != "float"

    def test_rotulos_todas_categorias_e_validacao_modelo(self) -> None:
        """Confirma rotulos acentuados em PT-BR e validacao de ItemCompra/SugestaoProduto."""
        esperados = {
            CategoriaItem.MERCEARIA: "Mercearia",
            CategoriaItem.ACOUGUE: "Açougue",
            CategoriaItem.HORTIFRUTI: "Hortifruti",
            CategoriaItem.LATICINIOS: "Laticínios",
            CategoriaItem.PADARIA: "Padaria",
            CategoriaItem.BEBIDAS: "Bebidas",
            CategoriaItem.LIMPEZA: "Limpeza",
            CategoriaItem.HIGIENE: "Higiene",
            CategoriaItem.OUTROS: "Outros",
        }
        for cat, rotulo in esperados.items():
            assert obter_rotulo_categoria(cat) == rotulo

        item_padrao = ItemCompra(nome="Sal", preco_unitario_centavos=350, quantidade=1)
        assert item_padrao.categoria == CategoriaItem.OUTROS

        sug_padrao = SugestaoProduto(
            nome="Sal",
            ultimo_preco_centavos=350,
            menor_preco_centavos=320,
            ultima_data_iso="2026-04-01T10:00:00+00:00",
            vezes_comprado=2,
        )
        assert sug_padrao.categoria == CategoriaItem.OUTROS

        with pytest.raises(ErroValidacaoItem):
            ItemCompra(
                nome="Invalido",
                preco_unitario_centavos=100,
                quantidade=1,
                categoria="eletronicos",  # type: ignore[arg-type]
            )

        with pytest.raises(ErroValidacaoDominio):
            obter_rotulo_categoria(123)  # type: ignore[arg-type]

    def test_calcular_raiox_categorias_ordenacao_empate_e_precisao_decimal(self) -> None:
        """Valida soma por categoria, ordenacao decrescente, desempate alfabetico e Decimal."""
        assert calcular_raiox_categorias([]) == []

        itens = [
            ItemCompra(
                nome="Picanha",
                preco_unitario_centavos=6000,
                quantidade=1,
                subtotal_centavos=6000,
                categoria=CategoriaItem.ACOUGUE,
            ),
            ItemCompra(
                nome="Suco Uva",
                preco_unitario_centavos=1500,
                quantidade=1,
                subtotal_centavos=1500,
                categoria=CategoriaItem.BEBIDAS,
            ),
            ItemCompra(
                nome="Agua",
                preco_unitario_centavos=500,
                quantidade=1,
                subtotal_centavos=500,
                categoria=CategoriaItem.BEBIDAS,
            ),
            ItemCompra(
                nome="Queijo",
                preco_unitario_centavos=2000,
                quantidade=1,
                subtotal_centavos=2000,
                categoria=CategoriaItem.LATICINIOS,
            ),
        ]
        raiox = calcular_raiox_categorias(itens)
        assert len(raiox) == 3

        # 1o: Acougue (6000 = 60,0%, proporcao 1.0000)
        assert raiox[0] == ItemRaioXCategoria(
            categoria=CategoriaItem.ACOUGUE,
            rotulo="Açougue",
            total_centavos=6000,
            percentual=Decimal("60.0"),
            proporcao_barra=Decimal("1.0000"),
            quantidade_itens=1,
        )
        # Empate em 2000 centavos entre Bebidas ("Bebidas") e Laticinios ("Laticínios"):
        # desempate alfabetico pelo rotulo coloca "Bebidas" antes de "Laticínios"
        assert raiox[1].categoria == CategoriaItem.BEBIDAS
        assert raiox[1].total_centavos == 2000
        assert raiox[1].quantidade_itens == 2
        assert raiox[1].percentual == Decimal("20.0")
        assert raiox[1].proporcao_barra == Decimal("0.3333")

        assert raiox[2].categoria == CategoriaItem.LATICINIOS
        assert raiox[2].total_centavos == 2000
        assert raiox[2].quantidade_itens == 1
        assert raiox[2].percentual == Decimal("20.0")

        assert formatar_percentual_categoria_pt_br(Decimal("32.54")) == "32,5%"
        assert formatar_percentual_categoria_pt_br(Decimal("32.55")) == "32,6%"

        itens_zerados = [
            ItemCompra(
                nome="Amostra Gratis",
                preco_unitario_centavos=100,
                quantidade=1,
                tipo_promocao=TipoPromocao.DESCONTO_PERCENTUAL,
                parametro_promocao="100",
                subtotal_centavos=0,
                economia_centavos=100,
                categoria=CategoriaItem.OUTROS,
            )
        ]
        assert calcular_raiox_categorias(itens_zerados) == []

        with pytest.raises(ErroCategoriaAnalitica):
            formatar_percentual_categoria_pt_br(32.5)  # type: ignore[arg-type]
        with pytest.raises(ErroCategoriaAnalitica):
            calcular_raiox_categorias("invalido")  # type: ignore[arg-type]


class TestRepositorioEExportacaoCategorias:
    """Valida CRUD, consulta em lote por sessoes, sugestoes e exportacao CSV com categoria."""

    def test_crud_lote_sugestoes_e_fallback_categoria(self, tmp_path: Path) -> None:
        """Persiste categorias, busca em lote sem N+1 e recupera ultima categoria no historico."""
        banco = tmp_path / "repo_categorias.db"
        repo = CompraRepository(banco)

        s1 = repo.obter_ou_criar_sessao_ativa()
        assert s1.id is not None
        id_leite_antigo = repo.adicionar_item(
            s1.id,
            ItemCompra(
                nome="Leite Integral",
                preco_unitario_centavos=499,
                quantidade=2,
                categoria=CategoriaItem.MERCEARIA,
            ),
        )
        assert repo.listar_itens_sessao(s1.id)[0].categoria == CategoriaItem.MERCEARIA
        repo.finalizar_sessao(s1.id, salvar_no_historico=True)

        # Segunda sessao corrige Leite Integral para Laticinios e adiciona Carne
        s2 = repo.obter_ou_criar_sessao_ativa()
        assert s2.id is not None
        id_leite_novo = repo.adicionar_item(
            s2.id,
            ItemCompra(
                nome="Leite Integral",
                preco_unitario_centavos=549,
                quantidade=1,
                categoria=CategoriaItem.OUTROS,
            ),
        )
        repo.atualizar_item(
            ItemCompra(
                id=id_leite_novo,
                sessao_id=s2.id,
                nome="Leite Integral",
                preco_unitario_centavos=549,
                quantidade=1,
                categoria=CategoriaItem.LATICINIOS,
            )
        )
        assert repo.listar_itens_sessao(s2.id)[0].categoria == CategoriaItem.LATICINIOS

        repo.adicionar_item(
            s2.id,
            ItemCompra(
                nome="Alcatra",
                preco_unitario_centavos=4290,
                quantidade=1,
                categoria=CategoriaItem.ACOUGUE,
            ),
        )
        s2_salva = repo.finalizar_sessao(s2.id, salvar_no_historico=True)

        # Sugestao do historico deve trazer LATICINIOS (registro mais recente)
        sugestoes = repo.buscar_sugestoes_produtos("Leite")
        assert len(sugestoes) == 1
        assert sugestoes[0].categoria == CategoriaItem.LATICINIOS
        assert sugestoes[0].vezes_comprado == 2

        ultimo = repo.obter_ultimo_preco_produto("leite integral")
        assert ultimo is not None
        assert ultimo.categoria == CategoriaItem.LATICINIOS

        # Consulta em lote listar_itens_por_sessoes (com deduplicacao e lista vazia)
        assert repo.listar_itens_por_sessoes([]) == []
        itens_lote = repo.listar_itens_por_sessoes([s1.id, s2.id, s1.id])
        assert len(itens_lote) == 3
        assert [it.categoria for it in itens_lote] == [
            CategoriaItem.MERCEARIA,
            CategoriaItem.LATICINIOS,
            CategoriaItem.ACOUGUE,
        ]

        with pytest.raises(ValidacaoRepositorioError):
            repo.listar_itens_por_sessoes([0])

        # Fallback seguro caso o banco contenha string de categoria desconhecida
        with obter_conexao(banco) as conexao:
            conexao.execute(
                "UPDATE itens_compra SET categoria = ? WHERE id = ?",
                ("categoria_futura_desconhecida", id_leite_antigo),
            )
        itens_s1 = repo.listar_itens_sessao(s1.id)
        assert itens_s1[0].categoria == CategoriaItem.OUTROS

        # Exportacao CSV deve incluir coluna categoria sanitizada e acentuada
        itens_s2 = repo.listar_itens_sessao(s2.id)
        csv_gerado = gerar_csv_historico([s2_salva], {s2.id: itens_s2})
        leitor = list(csv.reader(io.StringIO(csv_gerado), delimiter=";"))
        cabecalho = leitor[0]
        assert "categoria" in cabecalho
        idx_cat = cabecalho.index("categoria")
        assert leitor[1][idx_cat] == "Laticínios"
        assert leitor[2][idx_cat] == "Açougue"


class TestUICategoriasEDashboard:
    """Smoke tests e testes de interacao dos componentes de categoria em ambos os temas."""

    @pytest.mark.parametrize("paleta", [PALETA_ESCURA, PALETA_CLARA])
    def test_modal_item_pills_categoria_edicao_e_autocomplete(
        self,
        paleta: PaletaTema,
    ) -> None:
        """Valida selecao 1 toque de categoria, modo edicao e auto-preenchimento por sugestao."""
        definir_paleta_ativa(paleta)
        salvos: list[ItemCompra] = []

        sugestao_cafe = SugestaoProduto(
            nome="Café Gourmet",
            ultimo_preco_centavos=2290,
            menor_preco_centavos=1990,
            ultima_data_iso="2026-04-10T10:00:00+00:00",
            vezes_comprado=3,
            categoria=CategoriaItem.MERCEARIA,
        )

        # 1. Modo criacao: autocomplete pre-seleciona MERCEARIA se usuario nao alterou
        sheet = criar_bottom_sheet_item(
            on_salvar=salvos.append,
            on_cancelar=lambda: None,
            buscar_sugestoes=lambda _t: [sugestao_cafe],
        )
        controles = _coletar_controles(sheet)
        campo_nome = next(
            c
            for c in controles
            if isinstance(c, ft.TextField) and c.label == "Nome do produto"
        )
        campo_nome.value = "Caf"
        assert campo_nome.on_change is not None
        campo_nome.on_change(_criar_evento_falso(campo_nome))

        controles_pos_busca = _coletar_controles(sheet)
        card_sug = next(
            c
            for c in controles_pos_busca
            if isinstance(c, ft.Container) and c.data == "sugestao:Café Gourmet"
        )
        assert card_sug.on_click is not None
        card_sug.on_click(_criar_evento_falso(card_sug))

        # Agora toca manualmente na pill BEBIDAS e salva
        pill_bebidas = next(
            c
            for c in controles
            if isinstance(c, ft.Container) and c.data == "pill_categoria:bebidas"
        )
        assert pill_bebidas.on_click is not None
        pill_bebidas.on_click(_criar_evento_falso(pill_bebidas))

        botao_salvar = next(
            c
            for c in controles
            if isinstance(c, ft.Container)
            and any(
                isinstance(t, ft.Text) and t.value == "Adicionar ao carrinho"
                for t in _coletar_controles(c)
            )
            and c.on_click is not None
        )
        assert botao_salvar.on_click is not None
        botao_salvar.on_click(_criar_evento_falso(botao_salvar))

        assert len(salvos) == 1
        assert salvos[0].categoria == CategoriaItem.BEBIDAS

        # 2. Modo edicao: mantem categoria existente do item editado
        item_existente = ItemCompra(
            id=10,
            sessao_id=1,
            nome="Sabão Líquido",
            preco_unitario_centavos=2490,
            quantidade=1,
            subtotal_centavos=2490,
            categoria=CategoriaItem.LIMPEZA,
        )
        editados: list[ItemCompra] = []
        sheet_edicao = criar_bottom_sheet_item(
            on_salvar=editados.append,
            on_cancelar=lambda: None,
            item_existente=item_existente,
        )
        controles_ed = _coletar_controles(sheet_edicao)
        botao_salvar_ed = next(
            c
            for c in controles_ed
            if isinstance(c, ft.Container)
            and any(
                isinstance(t, ft.Text) and t.value == "Salvar alterações"
                for t in _coletar_controles(c)
            )
            and c.on_click is not None
        )
        assert botao_salvar_ed.on_click is not None
        botao_salvar_ed.on_click(_criar_evento_falso(botao_salvar_ed))
        assert len(editados) == 1
        assert editados[0].categoria == CategoriaItem.LIMPEZA

    @pytest.mark.parametrize("paleta", [PALETA_ESCURA, PALETA_CLARA])
    def test_card_item_detalhe_compra_carrinho_e_dashboard_raiox(
        self,
        tmp_path: Path,
        paleta: PaletaTema,
    ) -> None:
        """Valida badge no CardItem, detalhe da compra, preservacao de categoria e Raio-X no Dashboard."""
        definir_paleta_ativa(paleta)
        banco = tmp_path / f"dashboard_raiox_{'escuro' if paleta.eh_escuro else 'claro'}.db"
        repo = CompraRepository(banco)

        # CarrinhoView preserva categoria ao ajustar quantidade (+ / -)
        carrinho = CarrinhoView(repository=repo)
        sessao_ativa = carrinho.sessao_ativa
        assert sessao_ativa.id is not None
        item_horti, _ = construir_item_do_formulario(
            nome_texto="Banana Prata",
            preco_texto="6,50",
            quantidade_texto="1",
            tipo_promocao=TipoPromocao.NENHUMA,
            sessao_id=sessao_ativa.id,
            categoria=CategoriaItem.HORTIFRUTI,
        )
        repo.adicionar_item(sessao_ativa.id, item_horti)
        carrinho.recarregar_estado(atualizar_tela=False)
        carrinho._alterar_quantidade_item(carrinho.itens_ativos[0], 2)
        assert carrinho.itens_ativos[0].quantidade == 2
        assert carrinho.itens_ativos[0].categoria == CategoriaItem.HORTIFRUTI

        card = CardItemCarrinho(
            item=carrinho.itens_ativos[0],
            on_alterar_quantidade=lambda _i, _d: None,
            on_editar=lambda _i: None,
            on_excluir=lambda _i: None,
        )
        assert "Hortifruti" in _coletar_textos(card)

        # Finaliza compra recente (hoje) com Hortifruti (13,00) + Acougue (37,00) = 50,00
        repo.adicionar_item(
            sessao_ativa.id,
            ItemCompra(
                nome="Contra Filé",
                preco_unitario_centavos=3700,
                quantidade=1,
                categoria=CategoriaItem.ACOUGUE,
            ),
        )
        sessao_recente = repo.finalizar_sessao(sessao_ativa.id, salvar_no_historico=True)

        # Cria uma compra antiga (20 dias atras) apenas de Limpeza (50,00)
        s_antiga = repo.obter_ou_criar_sessao_ativa()
        assert s_antiga.id is not None
        repo.adicionar_item(
            s_antiga.id,
            ItemCompra(
                nome="Detergente",
                preco_unitario_centavos=5000,
                quantidade=1,
                categoria=CategoriaItem.LIMPEZA,
            ),
        )
        repo.finalizar_sessao(s_antiga.id, salvar_no_historico=True)
        data_20_dias = (datetime.now(timezone.utc) - timedelta(days=20)).isoformat()
        with obter_conexao(banco) as conexao:
            conexao.execute(
                "UPDATE sessoes_compra SET data_inicio = ?, data_fim = ? WHERE id = ?",
                (data_20_dias, data_20_dias, s_antiga.id),
            )

        # Modal de detalhe da compra exibe rotulo da categoria
        itens_recente = repo.listar_itens_sessao(sessao_recente.id or 0)
        dialogo = criar_dialogo_detalhe_compra(
            sessao=sessao_recente,
            itens=itens_recente,
            feedback=gerar_feedback_compra(sessao_recente),
            on_fechar=lambda: None,
        )
        textos_dialogo = " | ".join(_coletar_textos(dialogo))
        assert "Hortifruti" in textos_dialogo
        assert "Açougue" in textos_dialogo

        # DashboardView: filtro Tudo inclui Limpeza, Acougue e Hortifruti
        dashboard = DashboardView(repository=repo)
        assert [r.categoria for r in dashboard.raiox_categorias] == [
            CategoriaItem.LIMPEZA,
            CategoriaItem.ACOUGUE,
            CategoriaItem.HORTIFRUTI,
        ]
        textos_dash_tudo = " | ".join(_coletar_textos(dashboard))
        assert "Raio-X por Categoria" in textos_dash_tudo
        assert "Limpeza" in textos_dash_tudo

        # Filtro 7 dias exclui a compra de 20 dias atras (Limpeza sai do Raio-X)
        dashboard.selecionar_periodo(7, atualizar_tela=False)
        assert [r.categoria for r in dashboard.raiox_categorias] == [
            CategoriaItem.ACOUGUE,
            CategoriaItem.HORTIFRUTI,
        ]
        assert dashboard.raiox_categorias[0].percentual == Decimal("74.0")
        assert dashboard.raiox_categorias[1].percentual == Decimal("26.0")

        # Troca de tema ao vivo no Dashboard e no GraficoCategorias vazio
        outra_paleta = PALETA_CLARA if paleta.eh_escuro else PALETA_ESCURA
        dashboard.aplicar_tema(outra_paleta, atualizar_tela=False)
        assert "74,0%" in " | ".join(_coletar_textos(dashboard))

        grafico_vazio = GraficoCategorias([])
        assert grafico_vazio.itens_raiox == []
        assert "Sem gastos categorizados no período" in _coletar_textos(grafico_vazio)
        grafico_vazio.aplicar_tema(paleta, atualizar_tela=False)
