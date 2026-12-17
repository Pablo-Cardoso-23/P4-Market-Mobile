"""Testes da Fase 2.5: Evolucao de Preco por Produto (Inflacao Pessoal)."""

from __future__ import annotations

import ast
from collections.abc import Generator
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import flet as ft
import pytest

from core import config
from core.database import obter_conexao
from models.item import (
    CategoriaItem,
    ErroValidacaoItem,
    ItemCompra,
    RegistroPrecoProduto,
    TipoUnidadeItem,
)
from repositories.compra_repository import CompraRepository
from services.historico_precos import (
    ErroHistoricoPreco,
    TendenciaPreco,
    analisar_evolucao_preco,
    formatar_inflacao_acumulada,
)
from ui.components.modal_evolucao_preco import (
    ALTURA_MAXIMA_BARRA_EVOLUCAO_PX,
    ALTURA_MINIMA_BARRA_EVOLUCAO_PX,
    ALTURA_MODAL_EVOLUCAO_PX,
    RESPIRO_INFERIOR_ROLAGEM_PX,
    calcular_altura_barra_evolucao_px,
    criar_bottom_sheet_evolucao_preco,
    formatar_data_completa_br,
)
from ui.theme import (
    ALTURA_ALVO_TOQUE_MINIMA,
    PALETA_CLARA,
    PALETA_ESCURA,
    PaletaTema,
    definir_paleta_ativa,
)
from ui.views.dashboard_view import DashboardView


@pytest.fixture(autouse=True)
def restaurar_paleta_padrao() -> Generator[None, None, None]:
    """Restaura PALETA_ESCURA apos cada teste para evitar vazamento de estado."""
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
    """Extrai textos de todos os ft.Text presentes na arvore do controle."""
    return [
        c.value
        for c in _coletar_controles(raiz)
        if isinstance(c, ft.Text) and isinstance(c.value, str)
    ]


def _evento_sintetico(controle: ft.Control) -> SimpleNamespace:
    """Cria objeto de evento sintetico para acionar callbacks de controles Flet."""
    return SimpleNamespace(control=controle, name="click", data="")


class TestModeloRegistroPrecoEDesacoplamento:
    """Valida invariantes de RegistroPrecoProduto e desacoplamento AST do servico."""

    def test_historico_precos_nao_importa_flet_nem_usa_float(self) -> None:
        """Garante via AST que services/historico_precos.py e 100% puro e sem float."""
        caminho = config.DIRETORIO_RAIZ / "services" / "historico_precos.py"
        arvore = ast.parse(caminho.read_text(encoding="utf-8"), filename=str(caminho))
        for no in ast.walk(arvore):
            if isinstance(no, ast.Import):
                for alias in no.names:
                    assert not alias.name.startswith("flet")
            elif isinstance(no, ast.ImportFrom) and no.module:
                assert not no.module.startswith("flet")
            elif isinstance(no, ast.Call) and isinstance(no.func, ast.Name):
                assert no.func.id != "float"

    def test_validacao_registro_preco_produto(self) -> None:
        """Normaliza espacos e rejeita precos invalidos, datas invalidas ou bool."""
        reg = RegistroPrecoProduto(
            nome="  Café Torrado  ",
            preco_unitario_centavos=1890,
            unidade=TipoUnidadeItem.UNIDADE,
            data_iso=" 2026-05-01T10:00:00+00:00 ",
            estabelecimento="   ",
            sessao_id=4,
        )
        assert reg.nome == "Café Torrado"
        assert reg.estabelecimento is None
        assert reg.sessao_id == 4

        with pytest.raises(ErroValidacaoItem):
            RegistroPrecoProduto(
                nome="",
                preco_unitario_centavos=1000,
                unidade=TipoUnidadeItem.UNIDADE,
                data_iso="2026-05-01T10:00:00+00:00",
            )
        with pytest.raises(ErroValidacaoItem):
            RegistroPrecoProduto(
                nome="Arroz",
                preco_unitario_centavos=0,
                unidade=TipoUnidadeItem.UNIDADE,
                data_iso="2026-05-01T10:00:00+00:00",
            )
        with pytest.raises(ErroValidacaoItem):
            RegistroPrecoProduto(
                nome="Arroz",
                preco_unitario_centavos=True,  # type: ignore[arg-type]
                unidade=TipoUnidadeItem.UNIDADE,
                data_iso="2026-05-01T10:00:00+00:00",
            )
        with pytest.raises(ErroValidacaoItem):
            RegistroPrecoProduto(
                nome="Arroz",
                preco_unitario_centavos=2000,
                unidade=TipoUnidadeItem.UNIDADE,
                data_iso="data-invalida",
            )


class TestRepositorioEvolucaoPreco:
    """Valida consultas parametrizadas de produtos e serie historica no SQLite."""

    def test_listar_produtos_frequencia_escape_like_e_filtro_status_salva(
        self,
        tmp_path: Path,
    ) -> None:
        """Ordena por frequencia, escapa % e _, e ignora EM_ANDAMENTO e DESCARTADA."""
        banco = tmp_path / "evolucao_repo.db"
        repo = CompraRepository(banco)

        # Compra 1 (SALVA) - Atacadao
        s1 = repo.obter_ou_criar_sessao_ativa()
        assert s1.id is not None
        repo.adicionar_item(
            s1.id,
            ItemCompra(
                nome="Café 500g",
                preco_unitario_centavos=1800,
                quantidade=1,
                categoria=CategoriaItem.MERCEARIA,
            ),
        )
        repo.adicionar_item(
            s1.id,
            ItemCompra(
                nome="Suco 100% Uva",
                preco_unitario_centavos=1490,
                quantidade=1,
                categoria=CategoriaItem.BEBIDAS,
            ),
        )
        repo.adicionar_item(
            s1.id,
            ItemCompra(
                nome="Patinho_Bovino",
                preco_unitario_centavos=3990,
                quantidade=1,
                unidade=TipoUnidadeItem.QUILOGRAMA,
                peso_gramas=800,
                categoria=CategoriaItem.ACOUGUE,
            ),
        )
        repo.finalizar_sessao(
            s1.id,
            salvar_no_historico=True,
            estabelecimento="Atacadão",
        )

        # Compra 2 (SALVA) - Assai (Cafe 500g comprado pela 2a vez)
        s2 = repo.obter_ou_criar_sessao_ativa()
        assert s2.id is not None
        repo.adicionar_item(
            s2.id,
            ItemCompra(
                nome="Café 500g",
                preco_unitario_centavos=2100,
                quantidade=1,
                categoria=CategoriaItem.MERCEARIA,
            ),
        )
        repo.finalizar_sessao(
            s2.id,
            salvar_no_historico=True,
            estabelecimento="Assaí",
        )

        # Sessao 3 (DESCARTADA) - nao pode entrar na listagem nem na serie
        s3 = repo.obter_ou_criar_sessao_ativa()
        assert s3.id is not None
        repo.adicionar_item(
            s3.id,
            ItemCompra(
                nome="Café 500g",
                preco_unitario_centavos=900,
                quantidade=1,
            ),
        )
        repo.adicionar_item(
            s3.id,
            ItemCompra(
                nome="Produto Descartado",
                preco_unitario_centavos=500,
                quantidade=1,
            ),
        )
        repo.finalizar_sessao(s3.id, salvar_no_historico=False)

        # Sessao 4 (EM_ANDAMENTO) - tambem nao pode entrar no historico salvo
        s4 = repo.obter_ou_criar_sessao_ativa()
        assert s4.id is not None
        repo.adicionar_item(
            s4.id,
            ItemCompra(
                nome="Produto Em Andamento",
                preco_unitario_centavos=750,
                quantidade=1,
            ),
        )

        todos = repo.listar_produtos_com_historico()
        nomes = [p.nome for p in todos]
        assert nomes[0] == "Café 500g"
        assert todos[0].vezes_comprado == 2
        assert todos[0].menor_preco_centavos == 1800
        assert todos[0].ultimo_preco_centavos == 2100
        assert "Produto Descartado" not in nomes
        assert "Produto Em Andamento" not in nomes

        # Escape seguro de '%' e '_' no LIKE
        busca_percentual = repo.listar_produtos_com_historico(termo="100%")
        assert [p.nome for p in busca_percentual] == ["Suco 100% Uva"]

        busca_underscore = repo.listar_produtos_com_historico(termo="Patinho_")
        assert [p.nome for p in busca_underscore] == ["Patinho_Bovino"]

        # Limites invalidos retornam vazio com seguranca
        assert repo.listar_produtos_com_historico(limite=0) == []
        assert repo.listar_produtos_com_historico(limite=True) == []  # type: ignore[arg-type]

    def test_listar_historico_preco_produto_ordem_cronologica_e_hidratacao(
        self,
        tmp_path: Path,
    ) -> None:
        """Retorna registros na ordem cronologica exata hidratando unidade e estabelecimento."""
        banco = tmp_path / "serie_cronologica.db"
        repo = CompraRepository(banco)

        entradas = [
            ("2026-01-10T10:00:00+00:00", 4490, "Carrefour"),
            ("2026-02-15T10:00:00+00:00", 3990, "Atacadão"),
            ("2026-03-20T10:00:00+00:00", 4190, None),
        ]
        for data_iso, preco, estab in entradas:
            sessao = repo.obter_ou_criar_sessao_ativa()
            assert sessao.id is not None
            repo.adicionar_item(
                sessao.id,
                ItemCompra(
                    nome="Alcatra Bovina",
                    preco_unitario_centavos=preco,
                    quantidade=1,
                    unidade=TipoUnidadeItem.QUILOGRAMA,
                    peso_gramas=1200,
                    categoria=CategoriaItem.ACOUGUE,
                ),
            )
            repo.finalizar_sessao(
                sessao.id,
                salvar_no_historico=True,
                estabelecimento=estab,
            )
            with obter_conexao(banco) as conexao:
                conexao.execute(
                    "UPDATE sessoes_compra SET data_inicio = ?, data_fim = ? WHERE id = ?",
                    (data_iso, data_iso, sessao.id),
                )

        serie = repo.listar_historico_preco_produto("  alcatra bovina ")
        assert len(serie) == 3
        assert [r.preco_unitario_centavos for r in serie] == [4490, 3990, 4190]
        assert [r.estabelecimento for r in serie] == ["Carrefour", "Atacadão", None]
        assert all(r.unidade == TipoUnidadeItem.QUILOGRAMA for r in serie)
        assert repo.listar_historico_preco_produto("   ") == []


class TestServicoAnalisarEvolucaoPreco:
    """Valida agregacao estatistica, media ROUND_HALF_UP, melhor local e proporcoes."""

    def test_lista_vazia_e_registro_unico(self) -> None:
        """Retorna None para vazio e variacao_acumulada=None para 1 unico registro."""
        assert analisar_evolucao_preco([]) is None

        unico = RegistroPrecoProduto(
            nome="Azeite 500ml",
            preco_unitario_centavos=3890,
            unidade=TipoUnidadeItem.UNIDADE,
            data_iso="2026-04-01T12:00:00+00:00",
            estabelecimento="Assaí",
        )
        resumo = analisar_evolucao_preco([unico])
        assert resumo is not None
        assert resumo.total_registros == 1
        assert resumo.variacao_acumulada is None
        assert resumo.melhor_estabelecimento == "Assaí"
        assert resumo.pontos[0].proporcao_barra == Decimal("1.0000")
        assert resumo.pontos[0].variacao_anterior is None

        titulo, _sub = formatar_inflacao_acumulada(resumo)
        assert titulo == "Apenas 1 registro salvo até o momento"

        with pytest.raises(ErroHistoricoPreco):
            analisar_evolucao_preco("invalido")  # type: ignore[arg-type]

    def test_multiplos_registros_alta_queda_estabilidade_e_half_up(self) -> None:
        """Valida media ROUND_HALF_UP, melhor estabelecimento mais recente e variacoes."""
        # Media entre 1001 e 1002 = 1001.5 -> ROUND_HALF_UP = 1002
        r1 = RegistroPrecoProduto(
            nome="Arroz 5kg",
            preco_unitario_centavos=1001,
            unidade=TipoUnidadeItem.UNIDADE,
            data_iso="2026-01-05T10:00:00+00:00",
            estabelecimento="Mercado A",
        )
        r2 = RegistroPrecoProduto(
            nome="Arroz 5kg",
            preco_unitario_centavos=1002,
            unidade=TipoUnidadeItem.UNIDADE,
            data_iso="2026-02-05T10:00:00+00:00",
            estabelecimento="Mercado B",
        )
        resumo_half_up = analisar_evolucao_preco([r1, r2])
        assert resumo_half_up is not None
        assert resumo_half_up.preco_medio_centavos == 1002
        assert resumo_half_up.melhor_estabelecimento == "Mercado A"
        assert resumo_half_up.variacao_acumulada is not None
        assert resumo_half_up.variacao_acumulada.tendencia == TendenciaPreco.MAIS_CARO

        # Serie com empate no menor preco: deve escolher o estabelecimento MAIS RECENTE
        serie_kg = [
            RegistroPrecoProduto(
                nome="Frango Peito",
                preco_unitario_centavos=2000,
                unidade=TipoUnidadeItem.QUILOGRAMA,
                data_iso="2026-01-10T10:00:00+00:00",
                estabelecimento="Loja Antiga",
            ),
            RegistroPrecoProduto(
                nome="Frango Peito",
                preco_unitario_centavos=1600,
                unidade=TipoUnidadeItem.QUILOGRAMA,
                data_iso="2026-02-10T10:00:00+00:00",
                estabelecimento="Atacadão Sul",
            ),
            RegistroPrecoProduto(
                nome="Frango Peito",
                preco_unitario_centavos=1600,
                unidade=TipoUnidadeItem.QUILOGRAMA,
                data_iso="2026-03-10T10:00:00+00:00",
                estabelecimento="Assaí Norte",
            ),
        ]
        resumo_queda = analisar_evolucao_preco(serie_kg)
        assert resumo_queda is not None
        assert resumo_queda.unidade_predominante == TipoUnidadeItem.QUILOGRAMA
        assert resumo_queda.menor_preco_centavos == 1600
        assert resumo_queda.maior_preco_centavos == 2000
        assert resumo_queda.melhor_estabelecimento == "Assaí Norte"
        assert resumo_queda.variacao_acumulada is not None
        assert resumo_queda.variacao_acumulada.tendencia == TendenciaPreco.MAIS_BARATO
        assert resumo_queda.variacao_acumulada.percentual_variacao == Decimal("20.0")
        assert resumo_queda.pontos[1].proporcao_barra == Decimal("0.8000")
        assert resumo_queda.pontos[2].variacao_anterior is not None
        assert resumo_queda.pontos[2].variacao_anterior.tendencia == TendenciaPreco.IGUAL

        titulo_queda, _ = formatar_inflacao_acumulada(resumo_queda)
        assert "Queda acumulada de 20,0%" in titulo_queda
        assert "/kg" in titulo_queda

        # Serie estavel entre 1a e ultima compra
        serie_estavel = [
            RegistroPrecoProduto(
                nome="Sal 1kg",
                preco_unitario_centavos=400,
                unidade=TipoUnidadeItem.UNIDADE,
                data_iso="2026-01-01T10:00:00+00:00",
            ),
            RegistroPrecoProduto(
                nome="Sal 1kg",
                preco_unitario_centavos=500,
                unidade=TipoUnidadeItem.UNIDADE,
                data_iso="2026-02-01T10:00:00+00:00",
            ),
            RegistroPrecoProduto(
                nome="Sal 1kg",
                preco_unitario_centavos=400,
                unidade=TipoUnidadeItem.UNIDADE,
                data_iso="2026-03-01T10:00:00+00:00",
            ),
        ]
        resumo_estavel = analisar_evolucao_preco(serie_estavel)
        assert resumo_estavel is not None
        assert resumo_estavel.melhor_estabelecimento is None
        assert resumo_estavel.variacao_acumulada is not None
        assert resumo_estavel.variacao_acumulada.tendencia == TendenciaPreco.IGUAL
        titulo_est, _ = formatar_inflacao_acumulada(resumo_estavel)
        assert "Preço estável" in titulo_est


class TestUIModalEvolucaoPrecoEDashboard:
    """Smoke tests e testes de interacao do modal e DashboardView nos dois temas."""

    def test_helpers_formatacao_e_altura_barras(self) -> None:
        """Valida formatacao DD/MM/YYYY e limites de pixels sem float."""
        assert formatar_data_completa_br("2026-04-15T14:30:00+00:00") == "15/04/2026"
        assert (
            calcular_altura_barra_evolucao_px(Decimal("1.0000"))
            == ALTURA_MAXIMA_BARRA_EVOLUCAO_PX
        )
        assert (
            calcular_altura_barra_evolucao_px(Decimal("0"))
            == ALTURA_MINIMA_BARRA_EVOLUCAO_PX
        )

    @pytest.mark.parametrize("paleta", [PALETA_ESCURA, PALETA_CLARA])
    def test_modal_vazio_populado_busca_troca_produto_e_dashboard(
        self,
        tmp_path: Path,
        paleta: PaletaTema,
    ) -> None:
        """Valida estado vazio, selecao de chips, busca, unidade /kg e atalhos no Dashboard."""
        definir_paleta_ativa(paleta)
        sufixo_tema = "escuro" if paleta.eh_escuro else "claro"
        banco = tmp_path / f"ui_evolucao_{sufixo_tema}.db"
        repo = CompraRepository(banco)

        # 1. Estado vazio (sem compras salvas)
        fechou: list[bool] = []
        sheet_vazio = criar_bottom_sheet_evolucao_preco(
            listar_produtos=repo.listar_produtos_com_historico,
            listar_historico_produto=repo.listar_historico_preco_produto,
            on_fechar=lambda: fechou.append(True),
            paleta=paleta,
        )
        assert "Nenhum histórico de preços ainda" in _coletar_textos(sheet_vazio)

        # 2. Popula 2 compras salvas (Cafe com 2 registros e Queijo KG com 1 registro)
        s1 = repo.obter_ou_criar_sessao_ativa()
        assert s1.id is not None
        repo.adicionar_item(
            s1.id,
            ItemCompra(
                nome="Café Especial",
                preco_unitario_centavos=2000,
                quantidade=1,
            ),
        )
        repo.finalizar_sessao(
            s1.id,
            salvar_no_historico=True,
            estabelecimento="Atacadão",
        )

        s2 = repo.obter_ou_criar_sessao_ativa()
        assert s2.id is not None
        repo.adicionar_item(
            s2.id,
            ItemCompra(
                nome="Café Especial",
                preco_unitario_centavos=2300,
                quantidade=1,
            ),
        )
        repo.adicionar_item(
            s2.id,
            ItemCompra(
                nome="Queijo Prato",
                preco_unitario_centavos=5490,
                quantidade=1,
                unidade=TipoUnidadeItem.QUILOGRAMA,
                peso_gramas=400,
                categoria=CategoriaItem.LATICINIOS,
            ),
        )
        repo.finalizar_sessao(
            s2.id,
            salvar_no_historico=True,
            estabelecimento="Carrefour",
        )

        # 3. DashboardView disponibiliza botao 48 px e card de acao
        dashboard = DashboardView(repository=repo)
        controles_dash = _coletar_controles(dashboard)
        botao_topo = next(
            c
            for c in controles_dash
            if isinstance(c, ft.Container) and c.data == "botao_evolucao_precos"
        )
        assert isinstance(botao_topo.content, ft.IconButton)
        assert botao_topo.content.width == ALTURA_ALVO_TOQUE_MINIMA
        assert botao_topo.content.height == ALTURA_ALVO_TOQUE_MINIMA

        card_acao = next(
            c
            for c in controles_dash
            if isinstance(c, ft.Container) and c.data == "card_acao_evolucao_precos"
        )
        assert card_acao.on_click is not None

        sheet = dashboard.construir_modal_evolucao_precos()
        assert sheet.bgcolor == paleta.superficie_card
        textos_iniciais = " | ".join(_coletar_textos(sheet))
        assert "Evolução de Preços" in textos_iniciais
        assert "Alta acumulada de 15,0%" in textos_iniciais
        assert "Menor preço encontrado em: Atacadão" in textos_iniciais

        # 4. Troca para produto KG com 1 registro via chip clicavel
        controles_sheet = _coletar_controles(sheet)
        chip_queijo = next(
            c
            for c in controles_sheet
            if isinstance(c, ft.Container)
            and c.data == "chip_produto_evolucao:Queijo Prato"
        )
        assert chip_queijo.on_click is not None
        chip_queijo.on_click(_evento_sintetico(chip_queijo))

        textos_queijo = " | ".join(_coletar_textos(sheet))
        assert "Apenas 1 registro salvo até o momento" in textos_queijo
        assert "R$ 54,90/kg" in textos_queijo

        # 5. Busca textual sem resultados e limpeza rapida
        campo_busca = next(
            c
            for c in controles_sheet
            if isinstance(c, ft.TextField) and c.data == "campo_busca_evolucao"
        )
        botao_limpar = next(
            c
            for c in controles_sheet
            if isinstance(c, ft.IconButton)
            and c.data == "botao_limpar_busca_evolucao"
        )
        campo_busca.value = "InexistenteXYZ"
        assert campo_busca.on_change is not None
        campo_busca.on_change(_evento_sintetico(campo_busca))
        assert botao_limpar.visible is True
        assert "Nenhum produto encontrado para 'InexistenteXYZ'." in _coletar_textos(
            sheet
        )

        assert botao_limpar.on_click is not None
        botao_limpar.on_click(_evento_sintetico(botao_limpar))
        assert campo_busca.value == ""
        assert botao_limpar.visible is False

    @pytest.mark.parametrize("paleta", [PALETA_ESCURA, PALETA_CLARA])
    def test_modal_evolucao_configurado_com_rolagem_e_altura_limitada(
        self,
        tmp_path: Path,
        paleta: PaletaTema,
    ) -> None:
        """Garante cabecalho fixo, corpo rolavel com ScrollMode.AUTO e respiro inferior."""
        definir_paleta_ativa(paleta)
        banco = tmp_path / f"scroll_evolucao_{'escuro' if paleta.eh_escuro else 'claro'}.db"
        repo = CompraRepository(banco)

        for indice in range(8):
            sessao = repo.obter_ou_criar_sessao_ativa()
            assert sessao.id is not None
            repo.adicionar_item(
                sessao.id,
                ItemCompra(
                    nome="Arroz Branco 5kg",
                    preco_unitario_centavos=2200 + indice * 100,
                    quantidade=1,
                ),
            )
            repo.finalizar_sessao(
                sessao.id,
                salvar_no_historico=True,
                estabelecimento=f"Mercado {indice + 1}",
            )

        sheet = criar_bottom_sheet_evolucao_preco(
            listar_produtos=lambda termo: repo.listar_produtos_com_historico(termo=termo),
            listar_historico_produto=repo.listar_historico_preco_produto,
            on_fechar=lambda: None,
            paleta=paleta,
        )
        assert sheet.scrollable is True
        assert sheet.size_constraints is not None
        assert sheet.size_constraints.max_height is not None
        assert isinstance(sheet.content, ft.Container)
        assert sheet.content.height == ALTURA_MODAL_EVOLUCAO_PX

        controles = _coletar_controles(sheet)
        corpo_rolavel = next(
            c
            for c in controles
            if isinstance(c, ft.Column) and c.data == "corpo_rolavel_evolucao"
        )
        assert corpo_rolavel.scroll == ft.ScrollMode.AUTO
        assert corpo_rolavel.expand is True

        container_analise = next(
            c
            for c in controles
            if isinstance(c, ft.Container) and c.data == "container_analise_evolucao"
        )
        assert isinstance(container_analise.padding, ft.Padding)
        assert container_analise.padding.bottom >= 24
        assert RESPIRO_INFERIOR_ROLAGEM_PX >= 24
