"""Testes da Fase 2.6: Correcao de tema no BottomSheet e Backup/Restauracao JSON."""

from __future__ import annotations

import ast
from collections.abc import Callable, Coroutine, Generator
from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import flet as ft
import pytest

from core import config
from core.database import ErroBancoDados, obter_conexao
import main as app_main
from models.configuracao import ModoTema, PreferenciasApp
from models.item import (
    CategoriaItem,
    ItemCompra,
    TipoPromocao,
    TipoUnidadeItem,
)
from models.sessao import StatusSessao
from repositories.backup_repository import BackupRepository
from repositories.compra_repository import CompraRepository
from repositories.config_repository import ConfigRepository
from repositories.lista_repository import ListaRepository
from services.backup_json import (
    ErroBackupInvalido,
    TAMANHO_MAXIMO_BACKUP_BYTES,
    VERSAO_SCHEMA_BACKUP,
    ler_arquivo_backup_json,
    listar_backups_json_locais,
    salvar_backup_json,
    serializar_backup_json,
    validar_e_carregar_backup_json,
)
from ui.components.modal_configuracoes import (
    criar_bottom_sheet_configuracoes,
    criar_dialogo_confirmacao_restauracao,
    criar_dialogo_selecao_backup_json,
)
from ui.theme import (
    PALETA_CLARA,
    PALETA_ESCURA,
    PaletaTema,
    definir_paleta_ativa,
)
from ui.views.carrinho_view import CarrinhoView


@pytest.fixture(autouse=True)
def restaurar_paleta_padrao() -> Generator[None, None, None]:
    """Garante restauracao de PALETA_ESCURA apos cada teste."""
    definir_paleta_ativa(PALETA_ESCURA)
    try:
        yield
    finally:
        definir_paleta_ativa(PALETA_ESCURA)


def _coletar_controles(raiz: ft.Control) -> list[ft.Control]:
    """Percorre recursivamente uma arvore de controles Flet."""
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
    """Retorna todos os textos de controles ft.Text na arvore."""
    return [
        c.value
        for c in _coletar_controles(raiz)
        if isinstance(c, ft.Text) and isinstance(c.value, str)
    ]


def _evento_falso(controle: ft.Control) -> SimpleNamespace:
    """Cria objeto simples compativel com handlers on_click do Flet."""
    return SimpleNamespace(control=controle, name="click", data="")


class _PaginaFalsaBackup:
    """Dublê de ft.Page com pilha real de dialogos para testar fluxo de restauracao."""

    def __init__(self, brilho_inicial: ft.Brightness = ft.Brightness.DARK) -> None:
        self.title: str = ""
        self.theme_mode: ft.ThemeMode | None = None
        self.theme: ft.Theme | None = None
        self.dark_theme: ft.Theme | None = None
        self.bgcolor: str | None = None
        self.padding: ft.PaddingValue = None
        self.navigation_bar: ft.NavigationBar | None = None
        self.platform_brightness: ft.Brightness = brilho_inicial
        self.on_platform_brightness_change: Callable[[Any], None] | None = None
        self.window = SimpleNamespace(width=0, height=0)
        self.services: list[Any] = []
        self.controles_adicionados: list[ft.Control] = []
        self.dialogos_abertos: list[ft.Control] = []
        self.atualizacoes: int = 0

    def add(self, *controls: ft.Control) -> None:
        self.controles_adicionados.extend(controls)

    def update(self) -> None:
        self.atualizacoes += 1

    def show_dialog(self, dialogo: ft.Control) -> None:
        self.dialogos_abertos.append(dialogo)

    def pop_dialog(self) -> ft.Control | None:
        if self.dialogos_abertos:
            return self.dialogos_abertos.pop()
        return None

    def run_task(
        self,
        handler: Callable[..., Coroutine[Any, Any, Any]],
        *args: Any,
        **kwargs: Any,
    ) -> None:
        coro = handler(*args, **kwargs)
        coro.close()


class TestDesacoplamentoASTBackup:
    """Garante via AST que servico e repositorio de backup nao importam flet."""

    @pytest.mark.parametrize(
        "caminho_relativo",
        [
            Path("services/backup_json.py"),
            Path("repositories/backup_repository.py"),
        ],
    )
    def test_modulos_backup_nao_importam_flet_nem_usam_float(
        self,
        caminho_relativo: Path,
    ) -> None:
        """Inspeciona AST proibindo dependencia de flet e uso de float()."""
        caminho = config.DIRETORIO_RAIZ / caminho_relativo
        arvore = ast.parse(caminho.read_text(encoding="utf-8"), filename=str(caminho))
        for no in ast.walk(arvore):
            if isinstance(no, ast.Import):
                for alias in no.names:
                    assert not alias.name.startswith("flet")
            elif isinstance(no, ast.ImportFrom) and no.module:
                assert not no.module.startswith("flet")
            elif isinstance(no, ast.Call) and isinstance(no.func, ast.Name):
                assert no.func.id != "float"


class TestRoundTripCompletoBackupJSON:
    """Valida exportacao e restauracao de ponta a ponta preservando todos os dados."""

    def test_round_trip_completo_sessoes_itens_pesos_categorias_lista_e_preferencias(
        self,
        tmp_path: Path,
    ) -> None:
        """Popula banco completo, exporta JSON, sobrescreve banco e restaura identico."""
        banco_origem = tmp_path / "origem.db"
        pasta_exports = tmp_path / "exports"

        compra_repo = CompraRepository(banco_origem)
        lista_repo = ListaRepository(banco_origem)
        config_repo = ConfigRepository(banco_origem)
        backup_repo = BackupRepository(banco_origem)

        # 1. Configura preferencias customizadas
        config_repo.salvar_modo_tema(ModoTema.CLARO)
        config_repo.salvar_limiar_alerta(Decimal("0.75"))

        # 2. Popula lista de compras previa (pendente + comprado)
        item_l1 = lista_repo.adicionar_item("Leite Sem Lactose", "2 caixas")
        assert item_l1.id is not None
        lista_repo.alternar_comprado(item_l1.id, True)
        lista_repo.adicionar_item("Detergente Neutro", None)

        # 3. Sessao 1 (SALVA) com itens UN, KG, promocoes, categorias e ajuste de caixa
        s1 = compra_repo.obter_ou_criar_sessao_ativa()
        assert s1.id is not None
        compra_repo.atualizar_limite_sessao(s1.id, 25000)
        compra_repo.adicionar_item(
            s1.id,
            ItemCompra(
                nome="Café Torrado 500g",
                preco_unitario_centavos=2000,
                quantidade=2,
                tipo_promocao=TipoPromocao.DESCONTO_PERCENTUAL,
                parametro_promocao="15",
                categoria=CategoriaItem.MERCEARIA,
            ),
        )
        compra_repo.adicionar_item(
            s1.id,
            ItemCompra(
                nome="Alcatra Bovina",
                preco_unitario_centavos=4800,
                quantidade=1,
                tipo_promocao=TipoPromocao.PRECO_PROMOCIONAL,
                parametro_promocao="4200",
                unidade=TipoUnidadeItem.QUILOGRAMA,
                peso_gramas=850,
                categoria=CategoriaItem.ACOUGUE,
            ),
        )
        compra_repo.adicionar_item(
            s1.id,
            ItemCompra(
                nome="Iogurte Grego",
                preco_unitario_centavos=600,
                quantidade=3,
                tipo_promocao=TipoPromocao.LEVE_X_PAGUE_Y,
                parametro_promocao="3:2",
                categoria=CategoriaItem.LATICINIOS,
            ),
        )
        s1_salva = compra_repo.finalizar_sessao(
            s1.id,
            salvar_no_historico=True,
            estabelecimento="Atacadão",
            ajuste_caixa_centavos=-170,
        )

        # 4. Sessao 2 (EM_ANDAMENTO) com item por peso
        s2 = compra_repo.obter_ou_criar_sessao_ativa()
        assert s2.id is not None
        compra_repo.atualizar_limite_sessao(s2.id, 12000)
        compra_repo.atualizar_estabelecimento_sessao(s2.id, "Assaí")
        compra_repo.adicionar_item(
            s2.id,
            ItemCompra(
                nome="Banana Prata",
                preco_unitario_centavos=690,
                quantidade=1,
                unidade=TipoUnidadeItem.QUILOGRAMA,
                peso_gramas=1250,
                categoria=CategoriaItem.HORTIFRUTI,
            ),
        )

        # 5. Exporta backup JSON
        sessoes_exp, itens_map_exp, lista_exp, prefs_exp = (
            backup_repo.exportar_dados_completos()
        )
        referencia = datetime(2026, 6, 15, 14, 30, 0, tzinfo=timezone.utc)
        caminho_json = salvar_backup_json(
            sessoes=sessoes_exp,
            itens_por_sessao=itens_map_exp,
            itens_lista=lista_exp,
            preferencias=prefs_exp,
            diretorio_destino=pasta_exports,
            referencia=referencia,
        )
        assert caminho_json.exists()
        assert caminho_json.name == "p4_market_backup_20260615_143000.json"
        assert listar_backups_json_locais(pasta_exports) == [caminho_json]

        # 6. Suja/sobrescreve o banco com outros dados antes de restaurar
        config_repo.salvar_modo_tema(ModoTema.ESCURO)
        config_repo.salvar_limiar_alerta(Decimal("0.90"))
        lista_repo.limpar_todos()
        lista_repo.adicionar_item("Item Temporario Que Sera Apagado")
        compra_repo.finalizar_sessao(s2.id, salvar_no_historico=False)

        # 7. Carrega e restaura o backup JSON no banco
        dados_validados = ler_arquivo_backup_json(caminho_json)
        assert dados_validados.versao_schema == VERSAO_SCHEMA_BACKUP
        resumo = backup_repo.restaurar_dados_completos(dados_validados)

        assert resumo.total_sessoes == 2
        assert resumo.total_itens == 4
        assert resumo.total_itens_lista == 2
        assert resumo.preferencias == PreferenciasApp(
            modo_tema=ModoTema.CLARO,
            limiar_alerta_orcamento=Decimal("0.75"),
        )

        # 8. Confere fidelidade exata pos-restauracao
        assert config_repo.obter_preferencias() == resumo.preferencias

        itens_lista_rest = lista_repo.listar_itens()
        assert len(itens_lista_rest) == 2
        pendentes = [i for i in itens_lista_rest if not i.comprado]
        comprados = [i for i in itens_lista_rest if i.comprado]
        assert len(pendentes) == 1 and pendentes[0].nome == "Detergente Neutro"
        assert len(comprados) == 1
        assert comprados[0].nome == "Leite Sem Lactose"
        assert comprados[0].observacao == "2 caixas"

        salvas_rest = compra_repo.listar_sessoes_salvas()
        assert len(salvas_rest) == 1
        s1_rest = salvas_rest[0]
        assert s1_rest.estabelecimento == "Atacadão"
        assert s1_rest.ajuste_caixa_centavos == -170
        assert s1_rest.limite_centavos == 25000
        assert s1_rest.total_gasto_centavos == s1_salva.total_gasto_centavos
        assert s1_rest.total_economizado_centavos == s1_salva.total_economizado_centavos

        assert s1_rest.id is not None
        itens_s1_rest = compra_repo.listar_itens_sessao(s1_rest.id)
        assert [i.nome for i in itens_s1_rest] == [
            "Café Torrado 500g",
            "Alcatra Bovina",
            "Iogurte Grego",
        ]
        assert itens_s1_rest[1].unidade == TipoUnidadeItem.QUILOGRAMA
        assert itens_s1_rest[1].peso_gramas == 850
        assert itens_s1_rest[1].categoria == CategoriaItem.ACOUGUE

        ativa_rest = compra_repo.obter_ou_criar_sessao_ativa()
        assert ativa_rest.status == StatusSessao.EM_ANDAMENTO
        assert ativa_rest.estabelecimento == "Assaí"
        assert ativa_rest.limite_centavos == 12000
        assert ativa_rest.id is not None
        itens_ativa_rest = compra_repo.listar_itens_sessao(ativa_rest.id)
        assert len(itens_ativa_rest) == 1
        assert itens_ativa_rest[0].nome == "Banana Prata"
        assert itens_ativa_rest[0].peso_gramas == 1250
        assert itens_ativa_rest[0].categoria == CategoriaItem.HORTIFRUTI


class TestSegurancaERollbackBackupJSON:
    """Valida rejeicao de entradas maliciosas/invalidas e rollback atomico."""

    def _gerar_json_base_valido(self) -> dict[str, Any]:
        """Gera dicionario valido minimo para testes de mutacao negativa."""
        texto = serializar_backup_json(
            sessoes=[],
            itens_por_sessao={},
            itens_lista=[],
            preferencias=PreferenciasApp(),
            referencia=datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc),
        )
        return json.loads(texto)

    def test_rejeita_json_malformado_versao_invalida_float_enums_e_tamanho(
        self,
        tmp_path: Path,
    ) -> None:
        """Lanca ErroBackupInvalido para qualquer violacao estrutural ou de dominio."""
        # JSON malformado ou vazio
        with pytest.raises(ErroBackupInvalido):
            validar_e_carregar_backup_json("")
        with pytest.raises(ErroBackupInvalido):
            validar_e_carregar_backup_json("{json_quebrado")

        # Versao de schema incompativel ou booleana
        invalido_versao = self._gerar_json_base_valido()
        invalido_versao["versao_schema"] = 99
        with pytest.raises(ErroBackupInvalido):
            validar_e_carregar_backup_json(json.dumps(invalido_versao))

        invalido_bool = self._gerar_json_base_valido()
        invalido_bool["versao_schema"] = True
        with pytest.raises(ErroBackupInvalido):
            validar_e_carregar_backup_json(json.dumps(invalido_bool))

        # Float em campo monetario ou no JSON
        with pytest.raises(ErroBackupInvalido):
            validar_e_carregar_backup_json(
                '{"versao_schema": 1, "gerado_em": "2026-06-01T10:00:00+00:00", '
                '"preferencias": {"modo_tema": "escuro", "limiar_alerta_orcamento": 0.8}, '
                '"sessoes": [], "itens_lista": []}'
            )

        # Modo de tema invalido
        tema_inv = self._gerar_json_base_valido()
        tema_inv["preferencias"]["modo_tema"] = "neon_cyber"
        with pytest.raises(ErroBackupInvalido):
            validar_e_carregar_backup_json(json.dumps(tema_inv))

        # Item com preco negativo e item com categoria invalida
        item_base = {
            "id": 1,
            "nome": "Arroz",
            "preco_unitario_centavos": -500,
            "quantidade": 1,
            "tipo_promocao": "NENHUMA",
            "parametro_promocao": None,
            "subtotal_centavos": 500,
            "economia_centavos": 0,
            "unidade": "UN",
            "peso_gramas": None,
            "categoria": "mercearia",
        }
        sessao_base = {
            "id": 1,
            "data_inicio": "2026-06-01T10:00:00+00:00",
            "data_fim": "2026-06-01T10:30:00+00:00",
            "status": "SALVA",
            "limite_centavos": None,
            "total_gasto_centavos": 500,
            "total_economizado_centavos": 0,
            "estabelecimento": None,
            "ajuste_caixa_centavos": 0,
            "itens": [item_base],
        }
        preco_neg = self._gerar_json_base_valido()
        preco_neg["sessoes"] = [sessao_base]
        with pytest.raises(ErroBackupInvalido):
            validar_e_carregar_backup_json(json.dumps(preco_neg))

        cat_inv = self._gerar_json_base_valido()
        item_cat_inv = dict(item_base, preco_unitario_centavos=500, categoria="eletronicos")
        cat_inv["sessoes"] = [dict(sessao_base, itens=[item_cat_inv])]
        with pytest.raises(ErroBackupInvalido):
            validar_e_carregar_backup_json(json.dumps(cat_inv))

        # Arquivo inexistente, binario invalido e arquivo acima de 10 MB
        with pytest.raises(ErroBackupInvalido):
            ler_arquivo_backup_json(tmp_path / "nao_existe.json")

        arq_binario = tmp_path / "corrompido.json"
        arq_binario.write_bytes(b"\xff\xfe\x00\x81invalido")
        with pytest.raises(ErroBackupInvalido):
            ler_arquivo_backup_json(arq_binario)

        arq_gigante = tmp_path / "gigante.json"
        with arq_gigante.open("wb") as fp:
            fp.seek(TAMANHO_MAXIMO_BACKUP_BYTES + 10)
            fp.write(b"0")
        with pytest.raises(ErroBackupInvalido):
            ler_arquivo_backup_json(arq_gigante)

    def test_rollback_atomico_preserva_banco_em_falha_no_meio_da_restauracao(
        self,
        tmp_path: Path,
    ) -> None:
        """Se ocorrer erro apos os DELETEs, o rollback restaura 100% dos dados originais."""
        banco = tmp_path / "rollback_atomico.db"
        compra_repo = CompraRepository(banco)
        lista_repo = ListaRepository(banco)
        config_repo = ConfigRepository(banco)
        backup_repo = BackupRepository(banco)

        # Popula dados valiosos atuais do usuario
        config_repo.salvar_modo_tema(ModoTema.ESCURO)
        lista_repo.adicionar_item("Item Original Protegido")
        s_orig = compra_repo.obter_ou_criar_sessao_ativa()
        assert s_orig.id is not None
        compra_repo.adicionar_item(
            s_orig.id,
            ItemCompra(
                nome="Compra Original Salva",
                preco_unitario_centavos=5500,
                quantidade=1,
            ),
        )
        compra_repo.finalizar_sessao(s_orig.id, salvar_no_historico=True)

        # Prepara um backup valido diferente
        dados_novos = validar_e_carregar_backup_json(
            serializar_backup_json(
                sessoes=[],
                itens_por_sessao={},
                itens_lista=[],
                preferencias=PreferenciasApp(modo_tema=ModoTema.CLARO),
            )
        )

        # Cria trigger SQLite que forca abort na ultima etapa (INSERT em configuracoes),
        # DEPOIS que os 4 DELETEs ja executaram na mesma transacao!
        with obter_conexao(banco) as conexao:
            conexao.execute(
                """
                CREATE TRIGGER abortar_config_teste
                BEFORE INSERT ON configuracoes
                BEGIN
                    SELECT RAISE(ABORT, 'Falha simulada no fim da transacao');
                END;
                """
            )

        with pytest.raises(ErroBancoDados):
            backup_repo.restaurar_dados_completos(dados_novos)

        # Confere que NADA foi perdido: sessao, item, lista e tema originais intactos!
        sessoes_preservadas = compra_repo.listar_sessoes_salvas()
        assert len(sessoes_preservadas) == 1
        assert sessoes_preservadas[0].total_gasto_centavos == 5500
        itens_lista_preservados = lista_repo.listar_itens()
        assert len(itens_lista_preservados) == 1
        assert itens_lista_preservados[0].nome == "Item Original Protegido"
        assert config_repo.obter_preferencias().modo_tema == ModoTema.ESCURO


class TestUIModalConfiguracoesTemaEBackup:
    """Valida sincronizacao completa de bgcolor do BottomSheet e fluxo de backup na UI."""

    def test_bottom_sheet_sincroniza_bgcolor_e_alca_ao_alternar_temas(self) -> None:
        """Alternar entre Escuro, Claro e Sistema atualiza 100% da superficie do modal."""
        definir_paleta_ativa(PALETA_ESCURA)
        modos_aplicados: list[ModoTema] = []

        def _trocar_tema(novo_modo: ModoTema) -> None:
            modos_aplicados.append(novo_modo)
            definir_paleta_ativa(
                PALETA_CLARA if novo_modo == ModoTema.CLARO else PALETA_ESCURA
            )

        sheet = criar_bottom_sheet_configuracoes(
            preferencias_atuais=PreferenciasApp(modo_tema=ModoTema.ESCURO),
            on_alterar_tema=_trocar_tema,
            on_alterar_limiar=lambda _l: None,
            on_fechar=lambda: None,
        )
        assert sheet.show_drag_handle is False
        assert sheet.bgcolor == PALETA_ESCURA.superficie_card
        assert isinstance(sheet.content, ft.Container)
        assert sheet.content.bgcolor == PALETA_ESCURA.superficie_card

        controles = _coletar_controles(sheet)
        alca = next(
            c
            for c in controles
            if isinstance(c, ft.Container)
            and c.data == "alca_arraste_configuracoes"
        )
        pill_claro = next(
            c
            for c in controles
            if isinstance(c, ft.Container) and c.data == "tema_claro"
        )
        pill_escuro = next(
            c
            for c in controles
            if isinstance(c, ft.Container) and c.data == "tema_escuro"
        )

        # Troca para CLARO com modal aberto: sheet, container_raiz e alca atualizam juntos
        assert pill_claro.on_click is not None
        pill_claro.on_click(_evento_falso(pill_claro))
        assert sheet.bgcolor == PALETA_CLARA.superficie_card
        assert sheet.content.bgcolor == PALETA_CLARA.superficie_card
        assert PALETA_CLARA.texto_secundario in str(alca.bgcolor)

        # Volta para ESCURO com modal aberto
        assert pill_escuro.on_click is not None
        pill_escuro.on_click(_evento_falso(pill_escuro))
        assert sheet.bgcolor == PALETA_ESCURA.superficie_card
        assert sheet.content.bgcolor == PALETA_ESCURA.superficie_card
        assert modos_aplicados == [ModoTema.CLARO, ModoTema.ESCURO]

    @pytest.mark.parametrize("paleta", [PALETA_ESCURA, PALETA_CLARA])
    def test_dialogos_selecao_e_confirmacao_destrutiva_em_ambos_temas(
        self,
        tmp_path: Path,
        paleta: PaletaTema,
    ) -> None:
        """Smoke test dos dialogos de selecao e confirmacao de restauracao nos 2 temas."""
        definir_paleta_ativa(paleta)
        arq = tmp_path / "p4_market_backup_20260615_120000.json"
        arq.write_text(
            serializar_backup_json(
                sessoes=[],
                itens_por_sessao={},
                itens_lista=[],
                preferencias=PreferenciasApp(),
            ),
            encoding="utf-8",
        )
        dados = ler_arquivo_backup_json(arq)

        dlg_sel = criar_dialogo_selecao_backup_json(
            arquivos_locais=[arq],
            on_selecionar_caminho=lambda _p: None,
            on_abrir_seletor_sistema=lambda: None,
            on_fechar=lambda: None,
            paleta=paleta,
        )
        assert dlg_sel.bgcolor == paleta.superficie_card
        assert arq.name in " | ".join(_coletar_textos(dlg_sel))

        confirmou: list[bool] = []
        dlg_conf = criar_dialogo_confirmacao_restauracao(
            dados=dados,
            nome_origem=arq.name,
            on_confirmar=lambda: confirmou.append(True),
            on_cancelar=lambda: None,
            paleta=paleta,
        )
        assert dlg_conf.bgcolor == paleta.superficie_card
        assert "substituídos permanentemente" in " | ".join(
            _coletar_textos(dlg_conf)
        )
        btn_conf = next(
            c
            for c in _coletar_controles(dlg_conf)
            if isinstance(c, ft.FilledButton)
            and c.data == "botao_confirmar_restauracao_json"
        )
        assert btn_conf.on_click is not None
        btn_conf.on_click(_evento_falso(btn_conf))
        assert confirmou == [True]

    def test_fluxo_integrado_exportar_e_restaurar_em_main_sincroniza_views(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Exporta JSON pelo modal em main.py, altera estado e restaura sincronizando tudo."""
        banco = tmp_path / "main_backup_flow.db"
        pasta_exports = tmp_path / "exports"
        monkeypatch.setenv("P4_MARKET_DATA_DIR", str(tmp_path))
        monkeypatch.setattr(app_main, "inicializar_banco", lambda: None)
        monkeypatch.setattr(
            app_main,
            "CompraRepository",
            lambda: CompraRepository(banco),
        )

        # Prepara estado inicial: tema CLARO e 1 item no carrinho ativo
        ConfigRepository(banco).salvar_modo_tema(ModoTema.CLARO)
        repo_prep = CompraRepository(banco)
        s_ativa = repo_prep.obter_ou_criar_sessao_ativa()
        assert s_ativa.id is not None
        repo_prep.adicionar_item(
            s_ativa.id,
            ItemCompra(
                nome="Azeite Virgem",
                preco_unitario_centavos=4200,
                quantidade=1,
            ),
        )
        ListaRepository(banco).adicionar_item("Item Planejado Backup")

        pagina = _PaginaFalsaBackup(brilho_inicial=ft.Brightness.DARK)
        app_main.main(pagina)  # type: ignore[arg-type]

        area_segura = pagina.controles_adicionados[0]
        assert isinstance(area_segura, ft.SafeArea)
        area_conteudo = area_segura.content
        assert isinstance(area_conteudo, ft.Container)
        area_conteudo.content.pular()  # type: ignore[union-attr]

        view_carrinho = area_conteudo.content
        assert isinstance(view_carrinho, CarrinhoView)
        assert pagina.bgcolor == PALETA_CLARA.bg_principal
        assert len(view_carrinho.itens_ativos) == 1

        # Abre modal de configuracoes e exporta backup JSON
        view_carrinho._ao_clicar_configuracoes(None)  # type: ignore[arg-type]
        sheet = pagina.dialogos_abertos[-1]
        assert isinstance(sheet, ft.BottomSheet)

        controles_sheet = _coletar_controles(sheet)
        btn_exportar = next(
            c
            for c in controles_sheet
            if isinstance(c, ft.Container)
            and c.data == "botao_exportar_backup_json"
        )
        assert btn_exportar.on_click is not None
        btn_exportar.on_click(_evento_falso(btn_exportar))

        arquivos_gerados = listar_backups_json_locais(pasta_exports)
        assert len(arquivos_gerados) == 1
        assert "Backup salvo:" in " | ".join(_coletar_textos(sheet))

        # Muda tema para ESCURO e limpa o item do carrinho antes de restaurar
        pill_escuro = next(
            c
            for c in controles_sheet
            if isinstance(c, ft.Container) and c.data == "tema_escuro"
        )
        assert pill_escuro.on_click is not None
        pill_escuro.on_click(_evento_falso(pill_escuro))
        assert pagina.bgcolor == PALETA_ESCURA.bg_principal

        item_id_remover = view_carrinho.itens_ativos[0].id
        assert item_id_remover is not None
        repo_prep.remover_item(
            item_id_remover,
            view_carrinho.sessao_ativa.id or 1,
        )
        view_carrinho.recarregar_estado(atualizar_tela=False)
        assert len(view_carrinho.itens_ativos) == 0

        # Aciona restauracao pelo modal (em modo headless seleciona o backup local e restaura)
        btn_restaurar = next(
            c
            for c in controles_sheet
            if isinstance(c, ft.Container)
            and c.data == "botao_restaurar_backup_json"
        )
        assert btn_restaurar.on_click is not None
        btn_restaurar.on_click(_evento_falso(btn_restaurar))

        # Tema CLARO, carrinho ativo e lista previa foram restaurados e sincronizados!
        assert pagina.bgcolor == PALETA_CLARA.bg_principal
        assert len(view_carrinho.itens_ativos) == 1
        assert view_carrinho.itens_ativos[0].nome == "Azeite Virgem"
        assert len(ListaRepository(banco).listar_itens()) == 1
