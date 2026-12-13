"""Testes da Fase 5: itens vendidos por peso (KG), migracao, calculo, CRUD e UI."""

from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

import flet as ft
import pytest

from core.database import inicializar_banco, obter_conexao
from models.item import (
    ErroParametroPromocao,
    ErroValidacaoItem,
    ItemCompra,
    TipoPromocao,
    TipoUnidadeItem,
)
from models.sessao import SessaoCompra, StatusSessao
from repositories.compra_repository import CompraRepository
from services.calculadora import (
    PesoInvalidoError,
    PromocaoInvalidaError,
    QuantidadeInvalidaError,
    calcular_item,
    converter_entrada_peso_para_gramas,
    formatar_peso,
)
from services.exportacao import gerar_csv_historico, gerar_resumo_texto_compra
from services.gamificacao import gerar_feedback_compra
from ui.components.card_item import CardItemCarrinho
from ui.components.modal_detalhe_compra import criar_dialogo_detalhe_compra
from ui.components.modal_item import (
    construir_item_do_formulario,
    criar_bottom_sheet_item,
)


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


class TestMigracaoItensPesoSQLite:
    """Valida migracao idempotente de itens_compra preservando itens legados como UN."""

    def test_migracao_itens_legados_preserva_como_un(self, tmp_path: Path) -> None:
        """Cria banco legado sem unidade/peso_gramas e verifica hidratacao como UN."""
        banco = tmp_path / "legado_itens.db"

        conn = sqlite3.connect(banco)
        conn.execute(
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
            """
        )
        conn.execute(
            """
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
            """
        )
        conn.execute(
            "INSERT INTO sessoes_compra (data_inicio, status, total_gasto_centavos) VALUES (?, ?, ?);",
            ("2026-12-10T10:00:00+00:00", StatusSessao.EM_ANDAMENTO.value, 5000),
        )
        conn.execute(
            """
            INSERT INTO itens_compra (
                sessao_id, nome, preco_unitario_centavos, quantidade,
                tipo_promocao, parametro_promocao, subtotal_centavos, economia_centavos
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (1, "Arroz Legado", 2500, 2, "NENHUMA", None, 5000, 0),
        )
        conn.commit()
        conn.close()

        # Roda duas vezes para confirmar idempotencia
        inicializar_banco(banco)
        inicializar_banco(banco)

        with obter_conexao(banco) as conexao:
            colunas = {
                str(r["name"])
                for r in conexao.execute("PRAGMA table_info(itens_compra);").fetchall()
            }
        assert "unidade" in colunas
        assert "peso_gramas" in colunas

        repo = CompraRepository(banco)
        itens = repo.listar_itens_sessao(1)
        assert len(itens) == 1
        assert itens[0].nome == "Arroz Legado"
        assert itens[0].unidade == TipoUnidadeItem.UNIDADE
        assert itens[0].peso_gramas is None


class TestConversaoFormatacaoECalculoPeso:
    """Valida helpers de peso e motor de calculo financeiro para itens KG."""

    @pytest.mark.parametrize(
        ("gramas", "esperado"),
        [
            (85, "85 g"),
            (650, "650 g"),
            (999, "999 g"),
            (1000, "1 kg"),
            (1050, "1,050 kg"),
            (1250, "1,250 kg"),
            (2000, "2 kg"),
        ],
    )
    def test_formatar_peso_valores_validos(
        self,
        gramas: int,
        esperado: str,
    ) -> None:
        """Formata gramas abaixo e a partir de 1000 g no padrao PT-BR."""
        assert formatar_peso(gramas) == esperado

    @pytest.mark.parametrize("invalido", [0, -100, 1.5, True, "650"])
    def test_formatar_peso_rejeita_invalidos(self, invalido: object) -> None:
        """Rejeita valores <= 0 ou tipos nao inteiros em formatar_peso."""
        with pytest.raises(PesoInvalidoError):
            formatar_peso(invalido)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("texto", "em_kg", "gramas_esp"),
        [
            ("0,650", True, 650),
            ("0.650", True, 650),
            ("1,25", True, 1250),
            ("0,3335", True, 334),
            ("650", False, 650),
            ("1250", False, 1250),
        ],
    )
    def test_converter_entrada_peso_para_gramas(
        self,
        texto: str,
        em_kg: bool,
        gramas_esp: int,
    ) -> None:
        """Converte strings PT-BR em kg ou g para gramas inteiras com ROUND_HALF_UP."""
        assert converter_entrada_peso_para_gramas(texto, em_kg) == gramas_esp

    @pytest.mark.parametrize("texto_inv", ["", "   ", "0", "-0,5", "abc", "1.2,3"])
    def test_converter_entrada_peso_rejeita_invalidos(self, texto_inv: str) -> None:
        """Rejeita entradas vazias, negativas, zeradas ou malformadas."""
        with pytest.raises(PesoInvalidoError):
            converter_entrada_peso_para_gramas(texto_inv, em_quilogramas=True)

    def test_calcular_item_kg_nenhuma_e_arredondamento_half_up(self) -> None:
        """Calcula preco proporcional ao peso com arredondamento ROUND_HALF_UP."""
        # 650 g a R$ 39,90/kg -> 3990 * 0.650 = 2593.5 -> ROUND_HALF_UP = 2594
        calc = calcular_item(
            preco_unitario_centavos=3990,
            quantidade=1,
            tipo_promocao=TipoPromocao.NENHUMA,
            unidade=TipoUnidadeItem.QUILOGRAMA,
            peso_gramas=650,
        )
        assert calc.total_bruto_centavos == 2594
        assert calc.subtotal_centavos == 2594
        assert calc.economia_centavos == 0

        # Dizima: 333 g a R$ 10,00/kg -> 1000 * 0.333 = 333
        calc_diz = calcular_item(
            preco_unitario_centavos=1000,
            quantidade=1,
            unidade=TipoUnidadeItem.QUILOGRAMA,
            peso_gramas=333,
        )
        assert calc_diz.subtotal_centavos == 333

    def test_calcular_item_kg_desconto_percentual_e_preco_promocional(self) -> None:
        """Aplica percentual e preco promocional/kg mantendo subtotal + economia == bruto."""
        # 1,250 kg a R$ 40,00/kg (4000) -> bruto = 5000; 15% OFF -> economia 750, subtotal 4250
        calc_perc = calcular_item(
            preco_unitario_centavos=4000,
            quantidade=1,
            tipo_promocao=TipoPromocao.DESCONTO_PERCENTUAL,
            parametro_promocao="15",
            unidade=TipoUnidadeItem.QUILOGRAMA,
            peso_gramas=1250,
        )
        assert calc_perc.total_bruto_centavos == 5000
        assert calc_perc.economia_centavos == 750
        assert calc_perc.subtotal_centavos == 4250

        # 800 g de R$ 50,00/kg por R$ 42,50/kg -> bruto 4000, promo 3400, economia 600
        calc_promo = calcular_item(
            preco_unitario_centavos=5000,
            quantidade=1,
            tipo_promocao=TipoPromocao.PRECO_PROMOCIONAL,
            parametro_promocao="4250",
            unidade=TipoUnidadeItem.QUILOGRAMA,
            peso_gramas=800,
        )
        assert calc_promo.total_bruto_centavos == 4000
        assert calc_promo.subtotal_centavos == 3400
        assert calc_promo.economia_centavos == 600

    def test_rejeita_leve_x_pague_y_e_invariantes_invalidas_em_kg(self) -> None:
        """Bloqueia Leve X Pague Y, peso <= 0 e quantidade != 1 para itens KG."""
        with pytest.raises(PromocaoInvalidaError):
            calcular_item(
                preco_unitario_centavos=3000,
                quantidade=1,
                tipo_promocao=TipoPromocao.LEVE_X_PAGUE_Y,
                parametro_promocao="3:2",
                unidade=TipoUnidadeItem.QUILOGRAMA,
                peso_gramas=1000,
            )

        with pytest.raises(ErroParametroPromocao):
            ItemCompra(
                nome="Queijo Prato",
                preco_unitario_centavos=4500,
                quantidade=1,
                tipo_promocao=TipoPromocao.LEVE_X_PAGUE_Y,
                parametro_promocao="3:2",
                unidade=TipoUnidadeItem.QUILOGRAMA,
                peso_gramas=500,
            )

        with pytest.raises(PesoInvalidoError):
            calcular_item(
                preco_unitario_centavos=3000,
                quantidade=1,
                unidade=TipoUnidadeItem.QUILOGRAMA,
                peso_gramas=0,
            )

        with pytest.raises(QuantidadeInvalidaError):
            calcular_item(
                preco_unitario_centavos=3000,
                quantidade=2,
                unidade=TipoUnidadeItem.QUILOGRAMA,
                peso_gramas=500,
            )

        with pytest.raises(ErroValidacaoItem):
            ItemCompra(
                nome="Arroz",
                preco_unitario_centavos=2500,
                quantidade=1,
                unidade=TipoUnidadeItem.UNIDADE,
                peso_gramas=500,
            )


class TestRepositorioEExportacaoPeso:
    """Valida persistencia mista (UN + KG) e exportacao textual/CSV."""

    def test_crud_sessao_mista_un_e_kg_e_exportacao(self, tmp_path: Path) -> None:
        """Persiste, atualiza peso e exporta resumo/CSV de sessao com UN e KG."""
        repo = CompraRepository(tmp_path / "misto_peso.db")
        sessao = repo.obter_ou_criar_sessao_ativa()
        assert sessao.id is not None

        # Item 1 (UN): 2x R$ 10,00 = 2000
        repo.adicionar_item(
            sessao.id,
            ItemCompra(nome="Pão de Forma", preco_unitario_centavos=1000, quantidade=2),
        )

        # Item 2 (KG): 650 g a R$ 39,90/kg = 2594
        id_carne = repo.adicionar_item(
            sessao.id,
            ItemCompra(
                nome="Alcatra Bovina",
                preco_unitario_centavos=3990,
                quantidade=1,
                unidade=TipoUnidadeItem.QUILOGRAMA,
                peso_gramas=650,
            ),
        )

        sessao_pos_add = repo.obter_sessao_por_id(sessao.id)
        assert sessao_pos_add.total_gasto_centavos == 4594

        # Atualiza peso da Alcatra para 1000 g (1 kg) -> 3990 + 2000 = 5990
        repo.atualizar_item(
            ItemCompra(
                id=id_carne,
                sessao_id=sessao.id,
                nome="Alcatra Bovina",
                preco_unitario_centavos=3990,
                quantidade=1,
                unidade=TipoUnidadeItem.QUILOGRAMA,
                peso_gramas=1000,
            )
        )
        itens = repo.listar_itens_sessao(sessao.id)
        sessao_atualizada = repo.obter_sessao_por_id(sessao.id)
        assert sessao_atualizada.total_gasto_centavos == 5990
        assert itens[1].unidade == TipoUnidadeItem.QUILOGRAMA
        assert itens[1].peso_gramas == 1000

        resumo = gerar_resumo_texto_compra(sessao_atualizada, itens)
        assert "1. Pão de Forma - 2x R$ 10,00 = R$ 20,00" in resumo
        assert "2. Alcatra Bovina - 1 kg x R$ 39,90/kg = R$ 39,90" in resumo

        csv_texto = gerar_csv_historico(
            [sessao_atualizada],
            {sessao.id: itens},
        )
        linhas = list(csv.reader(csv_texto.splitlines(), delimiter=";"))
        idx_un = linhas[0].index("unidade")
        idx_peso = linhas[0].index("peso_gramas")
        assert linhas[1][idx_un] == "UN"
        assert linhas[1][idx_peso] == ""
        assert linhas[2][idx_un] == "KG"
        assert linhas[2][idx_peso] == "1000"


class TestSmokeUIItensPeso:
    """Smoke tests de modal_item, card_item e modal_detalhe_compra com itens KG."""

    def test_modal_item_alterna_para_peso_desabilita_leve_pague_e_edita_kg(
        self,
    ) -> None:
        """Verifica pills de peso, bloqueio de Leve X Pague Y e modo edicao KG."""
        item_form, calc_form = construir_item_do_formulario(
            nome_texto="Mussarela Fatiada",
            preco_texto="49,90",
            quantidade_texto="1",
            tipo_promocao=TipoPromocao.NENHUMA,
            unidade=TipoUnidadeItem.QUILOGRAMA,
            peso_texto="300",
            peso_em_kg=False,
        )
        assert item_form.unidade == TipoUnidadeItem.QUILOGRAMA
        assert item_form.peso_gramas == 300
        assert calc_form.subtotal_centavos == 1497

        sheet = criar_bottom_sheet_item(
            on_salvar=lambda _i: None,
            on_cancelar=lambda: None,
        )
        controles = _coletar_controles(sheet)

        card_leve = next(
            c
            for c in controles
            if isinstance(c, ft.Container)
            and c.data == TipoPromocao.LEVE_X_PAGUE_Y.value
        )
        # Seleciona Leve X Pague Y enquanto ainda esta em UN
        assert callable(card_leve.on_click)
        card_leve.on_click(None)  # type: ignore[arg-type]
        assert card_leve.bgcolor == "#2A1245"

        # Alterna para modo Por peso (KG): deve resetar promocao para NENHUMA e desabilitar card
        pill_kg = next(
            c
            for c in controles
            if isinstance(c, ft.Container) and c.data == "modo_unidade:KG"
        )
        assert callable(pill_kg.on_click)
        pill_kg.on_click(None)  # type: ignore[arg-type]

        assert card_leve.opacity == 0.38
        assert card_leve.bgcolor == "#181224"

        # Modo edicao de um item KG (650 g) deve abrir pre-selecionado em KG e escala 'g'
        item_kg = ItemCompra(
            id=5,
            sessao_id=1,
            nome="Presunto",
            preco_unitario_centavos=3800,
            quantidade=1,
            unidade=TipoUnidadeItem.QUILOGRAMA,
            peso_gramas=650,
        )
        sheet_edicao = criar_bottom_sheet_item(
            on_salvar=lambda _i: None,
            on_cancelar=lambda: None,
            item_existente=item_kg,
            sessao_id=1,
        )
        controles_ed = _coletar_controles(sheet_edicao)
        campo_peso_ed = next(
            c
            for c in controles_ed
            if isinstance(c, ft.TextField) and c.data == "campo_peso"
        )
        assert campo_peso_ed.value == "650"

    def test_card_item_e_modal_detalhe_exibem_peso_e_preco_por_kg(self) -> None:
        """Oculta botoes -/+ no CardItemCarrinho KG e exibe '/kg' no detalhe."""
        item_kg = ItemCompra(
            id=7,
            sessao_id=1,
            nome="Banana Prata",
            preco_unitario_centavos=690,
            quantidade=1,
            unidade=TipoUnidadeItem.QUILOGRAMA,
            peso_gramas=1250,
        )
        card = CardItemCarrinho(
            item=item_kg,
            on_alterar_quantidade=lambda _i, _q: None,
            on_editar=lambda _i: None,
            on_excluir=lambda _i: None,
        )
        controles_card = _coletar_controles(card)
        assert any(
            isinstance(c, ft.Container) and c.data == "badge_peso_item"
            for c in controles_card
        )
        # Nao deve renderizar botoes de aumentar/diminuir contagem inteira
        tooltips = [
            c.tooltip for c in controles_card if isinstance(c, ft.IconButton)
        ]
        assert "Diminuir quantidade" not in tooltips
        assert "Aumentar quantidade" not in tooltips

        textos_card = [
            c.value
            for c in controles_card
            if isinstance(c, ft.Text) and isinstance(c.value, str)
        ]
        assert any("/kg" in t for t in textos_card)
        assert "1,250 kg" in textos_card

        sessao = SessaoCompra(
            id=1,
            data_inicio="2026-12-13T10:00:00+00:00",
            data_fim="2026-12-13T10:20:00+00:00",
            total_gasto_centavos=item_kg.subtotal_centavos,
            status=StatusSessao.SALVA,
        )
        dialogo = criar_dialogo_detalhe_compra(
            sessao=sessao,
            itens=[item_kg],
            feedback=gerar_feedback_compra(sessao),
            on_fechar=lambda: None,
        )
        textos_detalhe = [
            c.value
            for c in _coletar_controles(dialogo)
            if isinstance(c, ft.Text) and isinstance(c.value, str)
        ]
        assert any("1,250 kg x R$ 6,90/kg" in t for t in textos_detalhe)
