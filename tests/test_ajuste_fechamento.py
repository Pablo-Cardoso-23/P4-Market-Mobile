"""Testes unitarios e de integracao para Ajuste de Fechamento e Conciliacao de Caixa."""

from __future__ import annotations

import csv
import sqlite3
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import flet as ft
import pytest

from core.database import inicializar_banco, obter_conexao
from models.item import ItemCompra, TipoPromocao
from models.sessao import ErroValidacaoSessao, SessaoCompra, StatusSessao
from repositories.compra_repository import (
    CompraRepository,
    ValidacaoRepositorioError,
)
from services.calculadora import (
    AjusteFechamentoInvalidoError,
    TipoAjusteFechamento,
    calcular_ajuste_fechamento,
)
from services.exportacao import gerar_csv_historico, gerar_resumo_texto_compra
from services.gamificacao import avaliar_orcamento_atual, gerar_feedback_compra
from ui.components.modal_detalhe_compra import criar_dialogo_detalhe_compra
from ui.components.modal_fechamento import criar_dialogo_fechamento
from ui.theme import PALETA_CLARA, PALETA_ESCURA, definir_paleta_ativa
from ui.views.carrinho_view import CarrinhoView
from ui.views.dashboard_view import DashboardView


@pytest.fixture(autouse=True)
def _restaurar_paleta_padrao() -> Iterator[None]:
    """Garante restauracao da PALETA_ESCURA ao final de cada teste."""
    definir_paleta_ativa(PALETA_ESCURA)
    try:
        yield
    finally:
        definir_paleta_ativa(PALETA_ESCURA)


def _buscar_controle_por_data(
    raiz: ft.Control,
    alvo_data: str,
) -> ft.Control | None:
    """Percorre recursivamente uma arvore Flet buscando controle pelo atributo data."""
    if getattr(raiz, "data", None) == alvo_data:
        return raiz

    filhos: list[ft.Control] = []
    conteudo = getattr(raiz, "content", None)
    if isinstance(conteudo, ft.Control):
        filhos.append(conteudo)
    controles = getattr(raiz, "controls", None)
    if isinstance(controles, list):
        filhos.extend(c for c in controles if isinstance(c, ft.Control))
    acoes = getattr(raiz, "actions", None)
    if isinstance(acoes, list):
        filhos.extend(c for c in acoes if isinstance(c, ft.Control))

    for filho in filhos:
        encontrado = _buscar_controle_por_data(filho, alvo_data)
        if encontrado is not None:
            return encontrado
    return None


class TestMigracaoESchemaAjuste:
    """Valida migracao idempotente de ajuste_caixa_centavos em bancos legados."""

    def test_migracao_idempotente_preserva_sessoes_legadas(
        self,
        tmp_path: Path,
    ) -> None:
        """Adiciona ajuste_caixa_centavos sem perder registros em banco antigo."""
        banco = tmp_path / "legado_sem_ajuste.db"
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
                status TEXT NOT NULL,
                estabelecimento TEXT
            );
            """
        )
        conn.execute(
            """
            INSERT INTO sessoes_compra (
                data_inicio, data_fim, limite_centavos,
                total_gasto_centavos, total_economizado_centavos,
                status, estabelecimento
            ) VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (
                "2026-12-01T10:00:00+00:00",
                "2026-12-01T10:30:00+00:00",
                15000,
                12000,
                1000,
                "SALVA",
                "Atacadão",
            ),
        )
        conn.commit()
        conn.close()

        inicializar_banco(banco)
        inicializar_banco(banco)

        with obter_conexao(banco) as conexao:
            colunas = {
                str(linha["name"])
                for linha in conexao.execute(
                    "PRAGMA table_info(sessoes_compra);"
                ).fetchall()
            }
        assert "ajuste_caixa_centavos" in colunas

        repo = CompraRepository(banco)
        salvas = repo.listar_sessoes_salvas()
        assert len(salvas) == 1
        assert salvas[0].estabelecimento == "Atacadão"
        assert salvas[0].total_gasto_centavos == 12000
        assert salvas[0].ajuste_caixa_centavos == 0

    def test_sessao_compra_rejeita_ajuste_nao_inteiro(self) -> None:
        """Rejeita bool e float no atributo ajuste_caixa_centavos de SessaoCompra."""
        with pytest.raises(ErroValidacaoSessao):
            SessaoCompra(
                data_inicio="2026-12-10T10:00:00+00:00",
                ajuste_caixa_centavos=True,  # type: ignore[arg-type]
            )
        with pytest.raises(ErroValidacaoSessao):
            SessaoCompra(
                data_inicio="2026-12-10T10:00:00+00:00",
                ajuste_caixa_centavos=-4.5,  # type: ignore[arg-type]
            )


class TestCalcularAjusteFechamento:
    """Valida todos os modos e regras de precisao de calcular_ajuste_fechamento."""

    def test_modo_nenhum(self) -> None:
        """Mantem subtotal e economia originais sem ajuste."""
        res = calcular_ajuste_fechamento(
            subtotal_itens_centavos=10000,
            economia_itens_centavos=500,
            tipo_ajuste=TipoAjusteFechamento.NENHUM,
        )
        assert res.ajuste_caixa_centavos == 0
        assert res.total_final_centavos == 10000
        assert res.economia_total_centavos == 500
        assert res.descricao_diferenca == "Sem ajuste"

    def test_modo_conferir_caixa_desconto_acrescimo_e_exato(self) -> None:
        """Identifica automaticamente desconto, acrescimo e valor exato no caixa."""
        res_desc = calcular_ajuste_fechamento(
            subtotal_itens_centavos=10000,
            economia_itens_centavos=300,
            tipo_ajuste=TipoAjusteFechamento.CONFERIR_CAIXA,
            valor_centavos=9550,
        )
        assert res_desc.ajuste_caixa_centavos == -450
        assert res_desc.total_final_centavos == 9550
        assert res_desc.economia_total_centavos == 750
        assert res_desc.descricao_diferenca == "Desconto no caixa de R$ 4,50"

        res_acr = calcular_ajuste_fechamento(
            subtotal_itens_centavos=10000,
            economia_itens_centavos=300,
            tipo_ajuste=TipoAjusteFechamento.CONFERIR_CAIXA,
            valor_centavos=10210,
        )
        assert res_acr.ajuste_caixa_centavos == 210
        assert res_acr.total_final_centavos == 10210
        assert res_acr.economia_total_centavos == 300
        assert res_acr.descricao_diferenca == "Acréscimo no caixa de R$ 2,10"

        res_exato = calcular_ajuste_fechamento(
            subtotal_itens_centavos=10000,
            economia_itens_centavos=300,
            tipo_ajuste=TipoAjusteFechamento.CONFERIR_CAIXA,
            valor_centavos=10000,
        )
        assert res_exato.ajuste_caixa_centavos == 0
        assert res_exato.total_final_centavos == 10000
        assert res_exato.economia_total_centavos == 300
        assert res_exato.descricao_diferenca == "Valor exato sem diferença"

    def test_modo_desconto_valor_e_percentual_com_half_up(self) -> None:
        """Valida desconto em reais e percentual com arredondamento ROUND_HALF_UP."""
        res_val = calcular_ajuste_fechamento(
            subtotal_itens_centavos=8000,
            economia_itens_centavos=200,
            tipo_ajuste=TipoAjusteFechamento.DESCONTO_VALOR,
            valor_centavos=1500,
        )
        assert res_val.ajuste_caixa_centavos == -1500
        assert res_val.total_final_centavos == 6500
        assert res_val.economia_total_centavos == 1700

        # 7,5% de R$ 33,33 (3333 centavos) = 249.975 -> 250 centavos (ROUND_HALF_UP)
        res_perc = calcular_ajuste_fechamento(
            subtotal_itens_centavos=3333,
            economia_itens_centavos=100,
            tipo_ajuste=TipoAjusteFechamento.DESCONTO_PERCENTUAL,
            percentual=Decimal("7.5"),
        )
        assert res_perc.ajuste_caixa_centavos == -250
        assert res_perc.total_final_centavos == 3083
        assert res_perc.economia_total_centavos == 350

        # 50% de 3 centavos = 1.5 -> 2 centavos (ROUND_HALF_UP)
        res_meio = calcular_ajuste_fechamento(
            subtotal_itens_centavos=3,
            economia_itens_centavos=0,
            tipo_ajuste=TipoAjusteFechamento.DESCONTO_PERCENTUAL,
            percentual=Decimal("50"),
        )
        assert res_meio.ajuste_caixa_centavos == -2
        assert res_meio.total_final_centavos == 1

    def test_modo_acrescimo_valor(self) -> None:
        """Aumenta total final sem alterar economia acumulada dos itens."""
        res = calcular_ajuste_fechamento(
            subtotal_itens_centavos=5000,
            economia_itens_centavos=400,
            tipo_ajuste=TipoAjusteFechamento.ACRESCIMO_VALOR,
            valor_centavos=350,
        )
        assert res.ajuste_caixa_centavos == 350
        assert res.total_final_centavos == 5350
        assert res.economia_total_centavos == 400
        assert res.descricao_diferenca == "Acréscimo no caixa de R$ 3,50"

    def test_rejeita_desconto_maior_que_subtotal_e_entradas_invalidas(self) -> None:
        """Rejeita desconto excedendo subtotal, negativos, float e percentuais fora da faixa."""
        with pytest.raises(AjusteFechamentoInvalidoError):
            calcular_ajuste_fechamento(
                5000, 0, TipoAjusteFechamento.DESCONTO_VALOR, valor_centavos=5001
            )
        with pytest.raises(AjusteFechamentoInvalidoError):
            calcular_ajuste_fechamento(
                5000, 0, TipoAjusteFechamento.CONFERIR_CAIXA, valor_centavos=-1
            )
        with pytest.raises(AjusteFechamentoInvalidoError):
            calcular_ajuste_fechamento(
                5000, 0, TipoAjusteFechamento.ACRESCIMO_VALOR, valor_centavos=-10
            )
        with pytest.raises(AjusteFechamentoInvalidoError):
            calcular_ajuste_fechamento(
                5000,
                0,
                TipoAjusteFechamento.DESCONTO_PERCENTUAL,
                percentual=Decimal("100.01"),
            )
        with pytest.raises(AjusteFechamentoInvalidoError):
            calcular_ajuste_fechamento(
                5000,
                0,
                TipoAjusteFechamento.DESCONTO_PERCENTUAL,
                percentual=10.0,  # type: ignore[arg-type]
            )
        with pytest.raises(AjusteFechamentoInvalidoError):
            calcular_ajuste_fechamento(
                -100, 0, TipoAjusteFechamento.NENHUM
            )


class TestRepositorioEExportacaoComAjuste:
    """Valida persistencia em CompraRepository e exportacao textual/CSV."""

    def test_finalizar_sessao_com_desconto_acrescimo_e_rejeicao_negativo(
        self,
        tmp_path: Path,
    ) -> None:
        """Persiste ajuste positivo/negativo e rejeita total final negativo."""
        repo = CompraRepository(tmp_path / "ajuste_repo.db")

        # Sessao 1: desconto no caixa de R$ 5,00 sobre R$ 45,00 (com R$ 5,00 de promo nos itens)
        s1 = repo.obter_ou_criar_sessao_ativa()
        assert s1.id is not None
        repo.adicionar_item(
            s1.id,
            ItemCompra(
                id=None,
                sessao_id=s1.id,
                nome="Arroz 5kg",
                preco_unitario_centavos=2500,
                quantidade=2,
                tipo_promocao=TipoPromocao.DESCONTO_PERCENTUAL,
                parametro_promocao="10",
            ),
        )
        # Rejeita desconto maior que R$ 45,00
        with pytest.raises(ValidacaoRepositorioError):
            repo.finalizar_sessao(
                s1.id,
                salvar_no_historico=True,
                ajuste_caixa_centavos=-4501,
            )

        s1_salva = repo.finalizar_sessao(
            s1.id,
            salvar_no_historico=True,
            estabelecimento="Assaí",
            ajuste_caixa_centavos=-500,
        )
        assert s1_salva.ajuste_caixa_centavos == -500
        assert s1_salva.total_gasto_centavos == 4000
        assert s1_salva.total_economizado_centavos == 1000

        # Sessao 2: acrescimo no caixa de R$ 2,50 sobre R$ 20,00
        s2 = repo.obter_ou_criar_sessao_ativa()
        assert s2.id is not None
        repo.adicionar_item(
            s2.id,
            ItemCompra(
                id=None,
                sessao_id=s2.id,
                nome="Feijão",
                preco_unitario_centavos=1000,
                quantidade=2,
            ),
        )
        s2_salva = repo.finalizar_sessao(
            s2.id,
            salvar_no_historico=True,
            ajuste_caixa_centavos=250,
        )
        assert s2_salva.ajuste_caixa_centavos == 250
        assert s2_salva.total_gasto_centavos == 2250
        assert s2_salva.total_economizado_centavos == 0

        salvas = repo.listar_sessoes_salvas()
        assert len(salvas) == 2
        por_id = {s.id: s for s in salvas}
        assert por_id[s1.id].ajuste_caixa_centavos == -500
        assert por_id[s2.id].ajuste_caixa_centavos == 250

    def test_resumo_texto_e_csv_incluem_desconto_e_acrescimo(self) -> None:
        """Valida formatacao de ajuste no resumo textual e coluna ajuste_caixa_brl no CSV."""
        s_desc = SessaoCompra(
            id=1,
            data_inicio="2026-12-12T10:00:00+00:00",
            data_fim="2026-12-12T10:20:00+00:00",
            total_gasto_centavos=9550,
            total_economizado_centavos=750,
            status=StatusSessao.SALVA,
            ajuste_caixa_centavos=-450,
        )
        s_acr = SessaoCompra(
            id=2,
            data_inicio="2026-12-13T10:00:00+00:00",
            data_fim="2026-12-13T10:20:00+00:00",
            total_gasto_centavos=10210,
            total_economizado_centavos=0,
            status=StatusSessao.SALVA,
            ajuste_caixa_centavos=210,
        )

        resumo_desc = gerar_resumo_texto_compra(s_desc, [])
        assert "Desconto no caixa: -R$ 4,50" in resumo_desc
        assert "*Total Gasto:* R$ 95,50" in resumo_desc

        resumo_acr = gerar_resumo_texto_compra(s_acr, [])
        assert "Acréscimo no caixa: +R$ 2,10" in resumo_acr
        assert "*Total Gasto:* R$ 102,10" in resumo_acr

        csv_txt = gerar_csv_historico([s_desc, s_acr], {1: [], 2: []})
        linhas = list(csv.reader(csv_txt.splitlines(), delimiter=";"))
        idx_ajuste = linhas[0].index("ajuste_caixa_brl")
        assert linhas[1][idx_ajuste] == "-R$ 4,50"
        assert linhas[2][idx_ajuste] == "+R$ 2,10"


class TestUIAjusteFechamentoEmAmbosTemas:
    """Smoke tests e interacao do modal de fechamento, detalhes e dashboard."""

    @pytest.mark.parametrize("paleta", [PALETA_ESCURA, PALETA_CLARA])
    def test_modal_fechamento_conferir_caixa_desconto_acrescimo_e_detalhes(
        self,
        tmp_path: Path,
        paleta: object,
    ) -> None:
        """Testa fluxo completo de ajuste no modal, CarrinhoView e DashboardView."""
        definir_paleta_ativa(paleta)  # type: ignore[arg-type]

        repo = CompraRepository(tmp_path / f"ui_ajuste_{getattr(paleta, 'eh_escuro')}.db")
        sessao = repo.obter_ou_criar_sessao_ativa()
        assert sessao.id is not None
        repo.atualizar_limite_sessao(sessao.id, 10000)
        repo.adicionar_item(
            sessao.id,
            ItemCompra(
                id=None,
                sessao_id=sessao.id,
                nome="Café Especial",
                preco_unitario_centavos=5000,
                quantidade=2,
            ),
        )
        sessao_atual = repo.obter_ou_criar_sessao_ativa()
        itens = repo.listar_itens_sessao(sessao.id)
        status = avaliar_orcamento_atual(
            sessao_atual.total_gasto_centavos,
            sessao_atual.limite_centavos,
        )

        confirmacoes: list[tuple[bool, str | None, int]] = []
        dialogo = criar_dialogo_fechamento(
            sessao=sessao_atual,
            itens=itens,
            status_orcamento=status,
            on_confirmar=lambda s, e, a: confirmacoes.append((s, e, a)),
            on_cancelar=lambda: None,
            estabelecimentos_sugeridos=["Atacadão"],
        )

        # Seleciona modo 'Conferir caixa' e informa R$ 94,00 (desconto de R$ 6,00)
        pill_conferir = _buscar_controle_por_data(dialogo, "pill_ajuste:conferir_caixa")
        campo_caixa = _buscar_controle_por_data(dialogo, "campo_valor_caixa")
        badge_dif = _buscar_controle_por_data(dialogo, "badge_diferenca_caixa")
        resumo_total = _buscar_controle_por_data(dialogo, "resumo_total_final")
        botao_salvar = _buscar_controle_por_data(dialogo, "botao_salvar_fechamento")

        assert pill_conferir is not None and isinstance(campo_caixa, ft.TextField)
        assert badge_dif is not None and isinstance(resumo_total, ft.Text)
        assert botao_salvar is not None

        pill_conferir.on_click(None)  # type: ignore[misc]
        campo_caixa.value = "94,00"
        campo_caixa.on_change(None)  # type: ignore[misc]
        assert resumo_total.value == "R$ 94,00"
        assert "Desconto no caixa de R$ 6,00" in (badge_dif.content.value or "")  # type: ignore[union-attr]

        # Testa validacao inline ao tentar desconto maior que o subtotal
        pill_desc = _buscar_controle_por_data(dialogo, "pill_ajuste:desconto")
        campo_desc = _buscar_controle_por_data(dialogo, "campo_valor_desconto")
        assert pill_desc is not None and isinstance(campo_desc, ft.TextField)
        pill_desc.on_click(None)  # type: ignore[misc]
        campo_desc.value = "150,00"
        campo_desc.on_change(None)  # type: ignore[misc]
        assert campo_desc.error is not None
        botao_salvar.on_click(None)  # type: ignore[misc]
        assert confirmacoes == []

        # Volta para 'Conferir caixa' com R$ 94,00 e salva
        pill_conferir.on_click(None)  # type: ignore[misc]
        botao_salvar.on_click(None)  # type: ignore[misc]
        assert confirmacoes == [(True, None, -600)]

        # Processa fechamento real na CarrinhoView e verifica Dashboard e Detalhes
        view_carrinho = CarrinhoView(repository=repo)
        view_carrinho._processar_fechamento(
            salvar_no_historico=True,
            estabelecimento="Atacadão",
            ajuste_caixa_centavos=-600,
        )

        salvas = repo.listar_sessoes_salvas()
        assert len(salvas) == 1
        assert salvas[0].total_gasto_centavos == 9400
        assert salvas[0].total_economizado_centavos == 600
        assert salvas[0].ajuste_caixa_centavos == -600

        # Verifica que feedback gamificado usa o valor final ajustado (9400 vs limite 10000)
        fb = gerar_feedback_compra(salvas[0])
        assert "R$ 6,00" in fb.mensagem

        view_dashboard = DashboardView(repository=repo)
        tag_ajuste = _buscar_controle_por_data(view_dashboard, "tag_ajuste_caixa")
        assert isinstance(tag_ajuste, ft.Text)
        assert "-R$ 6,00" in (tag_ajuste.value or "")

        dlg_detalhe = criar_dialogo_detalhe_compra(
            sessao=salvas[0],
            itens=itens,
            feedback=fb,
            on_fechar=lambda: None,
        )
        assert isinstance(dlg_detalhe, ft.AlertDialog)
