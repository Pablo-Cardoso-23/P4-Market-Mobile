"""Servico puro de exportacao, leitura e validacao estrita de backups em JSON."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
from typing import Any, Final

from core.config import NOME_APLICACAO, obter_diretorio_exports
from models.configuracao import (
    ModoTema,
    PreferenciasApp,
    validar_limiar_alerta,
)
from models.item import (
    CategoriaItem,
    ErroValidacaoDominio,
    ItemCompra,
    TipoPromocao,
    TipoUnidadeItem,
)
from models.lista import ItemListaCompras
from models.sessao import SessaoCompra, StatusSessao
from services.calculadora import ErroCalculoFinanceiro, calcular_item

VERSAO_SCHEMA_BACKUP: Final[int] = 1
TAMANHO_MAXIMO_BACKUP_BYTES: Final[int] = 10 * 1024 * 1024


class ErroBackupInvalido(ValueError):
    """Excecao lancada quando um payload ou arquivo de backup JSON e invalido."""


@dataclass(frozen=True, slots=True)
class SessaoBackup:
    """Agrupa uma SessaoCompra validada e seus respectivos itens de compra."""

    sessao: SessaoCompra
    itens: tuple[ItemCompra, ...]


@dataclass(frozen=True, slots=True)
class DadosBackupValidado:
    """Representacao imutavel e 100% validada de um backup pronto para restauracao."""

    versao_schema: int
    gerado_em: str
    preferencias: PreferenciasApp
    sessoes: tuple[SessaoBackup, ...]
    itens_lista: tuple[ItemListaCompras, ...]


def _rejeitar_float_json(valor_textual: str) -> object:
    """Impede qualquer numero em ponto flutuante (float) no parsing do JSON."""
    raise ErroBackupInvalido(
        f"Valores float nao sao permitidos no backup JSON: '{valor_textual}'."
    )


def _rejeitar_constante_json(constante: str) -> object:
    """Impede constantes nao padrao (NaN, Infinity, -Infinity) no backup JSON."""
    raise ErroBackupInvalido(
        f"Constante numerica invalida no backup JSON: '{constante}'."
    )


def _exigir_dict(valor: object, contexto: str) -> dict[str, Any]:
    """Garante que o objeto desserializado seja um dicionario JSON."""
    if not isinstance(valor, dict):
        raise ErroBackupInvalido(
            f"Estrutura invalida em '{contexto}': esperado objeto JSON."
        )
    return valor


def _exigir_lista(valor: object, contexto: str) -> list[Any]:
    """Garante que o objeto desserializado seja uma lista JSON."""
    if not isinstance(valor, list):
        raise ErroBackupInvalido(
            f"Estrutura invalida em '{contexto}': esperado lista JSON."
        )
    return valor


def _exigir_int_estrito(valor: object, nome_campo: str) -> int:
    """Valida que o valor seja int puro, rejeitando bool, float, str e None."""
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise ErroBackupInvalido(
            f"O campo '{nome_campo}' deve ser um numero inteiro estrito."
        )
    return valor


def _exigir_int_opcional(valor: object, nome_campo: str) -> int | None:
    """Valida que o valor seja int puro ou None, rejeitando bool e float."""
    if valor is None:
        return None
    return _exigir_int_estrito(valor, nome_campo)


def _exigir_str(valor: object, nome_campo: str) -> str:
    """Valida que o valor seja uma string."""
    if not isinstance(valor, str):
        raise ErroBackupInvalido(
            f"O campo '{nome_campo}' deve ser uma string."
        )
    return valor


def _exigir_str_opcional(valor: object, nome_campo: str) -> str | None:
    """Valida que o valor seja uma string ou None."""
    if valor is None:
        return None
    return _exigir_str(valor, nome_campo)


def _exigir_iso8601(valor: object, nome_campo: str) -> str:
    """Valida string de data/hora ISO-8601 nao vazia."""
    texto = _exigir_str(valor, nome_campo).strip()
    if not texto:
        raise ErroBackupInvalido(
            f"O campo '{nome_campo}' nao pode ser vazio."
        )
    try:
        datetime.fromisoformat(texto)
    except ValueError as erro:
        raise ErroBackupInvalido(
            f"Data ISO-8601 invalida em '{nome_campo}': '{valor}'."
        ) from erro
    return texto


def gerar_payload_backup(
    sessoes: list[SessaoCompra],
    itens_por_sessao: dict[int, list[ItemCompra]],
    itens_lista: list[ItemListaCompras],
    preferencias: PreferenciasApp,
    referencia: datetime | None = None,
) -> dict[str, object]:
    """Constroi o dicionario estruturado do backup completo do banco local.

    Args:
        sessoes: Lista de SessaoCompra a exportar.
        itens_por_sessao: Mapa de sessao_id -> lista de ItemCompra.
        itens_lista: Lista de ItemListaCompras da lista previa.
        preferencias: Preferencias atuais (tema e limiar de alerta).
        referencia: Instante opcional para o carimbo 'gerado_em'.

    Returns:
        Dicionario serializavel em JSON contendo todo o estado do aplicativo.
    """
    if not isinstance(sessoes, list):
        raise ErroBackupInvalido("O parametro 'sessoes' deve ser uma lista.")
    if not isinstance(itens_por_sessao, dict):
        raise ErroBackupInvalido(
            "O parametro 'itens_por_sessao' deve ser um dicionario."
        )
    if not isinstance(itens_lista, list):
        raise ErroBackupInvalido(
            "O parametro 'itens_lista' deve ser uma lista."
        )
    if not isinstance(preferencias, PreferenciasApp):
        raise ErroBackupInvalido(
            "O parametro 'preferencias' deve ser uma instancia de PreferenciasApp."
        )

    instante = (
        referencia
        if referencia is not None
        else datetime.now(timezone.utc)
    )

    sessoes_serializadas: list[dict[str, object]] = []
    for sessao in sessoes:
        if not isinstance(sessao, SessaoCompra):
            raise ErroBackupInvalido(
                "Todos os elementos de 'sessoes' devem ser SessaoCompra."
            )
        itens_da_sessao = (
            itens_por_sessao.get(sessao.id, [])
            if sessao.id is not None
            else []
        )
        itens_serializados: list[dict[str, object]] = []
        for item in itens_da_sessao:
            if not isinstance(item, ItemCompra):
                raise ErroBackupInvalido(
                    "Todos os itens associados a uma sessao devem ser ItemCompra."
                )
            itens_serializados.append(
                {
                    "id": item.id,
                    "nome": item.nome,
                    "preco_unitario_centavos": item.preco_unitario_centavos,
                    "quantidade": item.quantidade,
                    "tipo_promocao": item.tipo_promocao.value,
                    "parametro_promocao": item.parametro_promocao,
                    "subtotal_centavos": item.subtotal_centavos,
                    "economia_centavos": item.economia_centavos,
                    "unidade": item.unidade.value,
                    "peso_gramas": item.peso_gramas,
                    "categoria": item.categoria.value,
                }
            )

        sessoes_serializadas.append(
            {
                "id": sessao.id,
                "data_inicio": sessao.data_inicio,
                "data_fim": sessao.data_fim,
                "status": sessao.status.value,
                "limite_centavos": sessao.limite_centavos,
                "total_gasto_centavos": sessao.total_gasto_centavos,
                "total_economizado_centavos": sessao.total_economizado_centavos,
                "estabelecimento": sessao.estabelecimento,
                "ajuste_caixa_centavos": sessao.ajuste_caixa_centavos,
                "itens": itens_serializados,
            }
        )

    lista_serializada: list[dict[str, object]] = []
    for item_lista in itens_lista:
        if not isinstance(item_lista, ItemListaCompras):
            raise ErroBackupInvalido(
                "Todos os elementos de 'itens_lista' devem ser ItemListaCompras."
            )
        criado_em = (
            item_lista.criado_em
            if item_lista.criado_em
            else instante.isoformat()
        )
        lista_serializada.append(
            {
                "id": item_lista.id,
                "nome": item_lista.nome,
                "observacao": item_lista.observacao,
                "comprado": item_lista.comprado,
                "criado_em": criado_em,
            }
        )

    return {
        "aplicacao": NOME_APLICACAO,
        "versao_schema": VERSAO_SCHEMA_BACKUP,
        "gerado_em": instante.isoformat(),
        "preferencias": {
            "modo_tema": preferencias.modo_tema.value,
            "limiar_alerta_orcamento": str(
                preferencias.limiar_alerta_orcamento
            ),
        },
        "sessoes": sessoes_serializadas,
        "itens_lista": lista_serializada,
    }


def serializar_backup_json(
    sessoes: list[SessaoCompra],
    itens_por_sessao: dict[int, list[ItemCompra]],
    itens_lista: list[ItemListaCompras],
    preferencias: PreferenciasApp,
    referencia: datetime | None = None,
) -> str:
    """Serializa todo o estado do banco para uma string JSON UTF-8 indentada."""
    payload = gerar_payload_backup(
        sessoes=sessoes,
        itens_por_sessao=itens_por_sessao,
        itens_lista=itens_lista,
        preferencias=preferencias,
        referencia=referencia,
    )
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def salvar_backup_json(
    sessoes: list[SessaoCompra],
    itens_por_sessao: dict[int, list[ItemCompra]],
    itens_lista: list[ItemListaCompras],
    preferencias: PreferenciasApp,
    diretorio_destino: Path | None = None,
    referencia: datetime | None = None,
) -> Path:
    """Grava arquivo padronizado p4_market_backup_YYYYMMDD_HHMMSS.json em disco.

    Args:
        sessoes: Sessoes de compra para backup.
        itens_por_sessao: Mapa sessao_id -> itens da sessao.
        itens_lista: Itens da lista previa de compras.
        preferencias: Preferencias atuais do usuario.
        diretorio_destino: Pasta opcional (padrao obter_diretorio_exports()).
        referencia: Data/hora opcional para o nome do arquivo e metadado.

    Returns:
        Caminho completo (Path) do arquivo JSON gerado.
    """
    instante_arquivo = referencia if referencia is not None else datetime.now()
    instante_meta = (
        referencia
        if referencia is not None
        else datetime.now(timezone.utc)
    )
    conteudo = serializar_backup_json(
        sessoes=sessoes,
        itens_por_sessao=itens_por_sessao,
        itens_lista=itens_lista,
        preferencias=preferencias,
        referencia=instante_meta,
    )

    pasta = (
        Path(diretorio_destino)
        if diretorio_destino is not None
        else obter_diretorio_exports()
    )
    try:
        pasta.mkdir(parents=True, exist_ok=True)
        nome_arquivo = (
            f"p4_market_backup_{instante_arquivo.strftime('%Y%m%d_%H%M%S')}.json"
        )
        caminho_final = pasta / nome_arquivo
        caminho_final.write_text(conteudo, encoding="utf-8")
    except OSError as erro:
        raise ErroBackupInvalido(
            f"Nao foi possivel gravar o arquivo de backup JSON: {erro}"
        ) from erro

    return caminho_final


def _validar_preferencias_backup(bruto: object) -> PreferenciasApp:
    """Valida o bloco 'preferencias' do JSON sem aceitar floats ou temas invalidos."""
    bloco = _exigir_dict(bruto, "preferencias")
    modo_str = _exigir_str(bloco.get("modo_tema"), "preferencias.modo_tema")
    try:
        modo = ModoTema(modo_str)
    except ValueError as erro:
        raise ErroBackupInvalido(
            f"Modo de tema invalido no backup: '{modo_str}'."
        ) from erro

    limiar_str = _exigir_str(
        bloco.get("limiar_alerta_orcamento"),
        "preferencias.limiar_alerta_orcamento",
    ).strip()
    if not limiar_str:
        raise ErroBackupInvalido(
            "O campo 'preferencias.limiar_alerta_orcamento' nao pode ser vazio."
        )
    try:
        limiar_dec = Decimal(limiar_str)
        limiar_validado = validar_limiar_alerta(limiar_dec)
        return PreferenciasApp(
            modo_tema=modo,
            limiar_alerta_orcamento=limiar_validado,
        )
    except (InvalidOperation, ErroValidacaoDominio) as erro:
        raise ErroBackupInvalido(
            f"Limiar de alerta invalido no backup: {erro}"
        ) from erro


def _validar_item_compra_backup(
    bruto: object,
    indice_sessao: int,
    indice_item: int,
) -> ItemCompra:
    """Valida estritamente um item de compra do JSON e suas invariantes financeiras."""
    ctx = f"sessoes[{indice_sessao}].itens[{indice_item}]"
    bloco = _exigir_dict(bruto, ctx)

    item_id = _exigir_int_opcional(bloco.get("id"), f"{ctx}.id")
    nome = _exigir_str(bloco.get("nome"), f"{ctx}.nome")
    preco_centavos = _exigir_int_estrito(
        bloco.get("preco_unitario_centavos"),
        f"{ctx}.preco_unitario_centavos",
    )
    quantidade = _exigir_int_estrito(
        bloco.get("quantidade"),
        f"{ctx}.quantidade",
    )
    subtotal_centavos = _exigir_int_estrito(
        bloco.get("subtotal_centavos"),
        f"{ctx}.subtotal_centavos",
    )
    economia_centavos = _exigir_int_estrito(
        bloco.get("economia_centavos"),
        f"{ctx}.economia_centavos",
    )
    parametro_promo = _exigir_str_opcional(
        bloco.get("parametro_promocao"),
        f"{ctx}.parametro_promocao",
    )
    peso_gramas = _exigir_int_opcional(
        bloco.get("peso_gramas"),
        f"{ctx}.peso_gramas",
    )

    tipo_promo_str = _exigir_str(
        bloco.get("tipo_promocao"),
        f"{ctx}.tipo_promocao",
    )
    try:
        tipo_promocao = TipoPromocao(tipo_promo_str)
    except ValueError as erro:
        raise ErroBackupInvalido(
            f"Tipo de promocao invalido em '{ctx}': '{tipo_promo_str}'."
        ) from erro

    unidade_str = _exigir_str(bloco.get("unidade"), f"{ctx}.unidade")
    try:
        unidade = TipoUnidadeItem(unidade_str)
    except ValueError as erro:
        raise ErroBackupInvalido(
            f"Unidade de item invalida em '{ctx}': '{unidade_str}'."
        ) from erro

    categoria_str = _exigir_str(bloco.get("categoria"), f"{ctx}.categoria")
    try:
        categoria = CategoriaItem(categoria_str)
    except ValueError as erro:
        raise ErroBackupInvalido(
            f"Categoria de item invalida em '{ctx}': '{categoria_str}'."
        ) from erro

    try:
        calculo = calcular_item(
            preco_unitario_centavos=preco_centavos,
            quantidade=quantidade,
            tipo_promocao=tipo_promocao,
            parametro_promocao=parametro_promo,
            unidade=unidade,
            peso_gramas=peso_gramas,
        )
        if subtotal_centavos < 0 or economia_centavos < 0:
            raise ErroBackupInvalido(
                f"Valores negativos de subtotal ou economia em '{ctx}'."
            )
        item = ItemCompra(
            id=item_id,
            nome=nome,
            preco_unitario_centavos=preco_centavos,
            quantidade=quantidade,
            tipo_promocao=tipo_promocao,
            parametro_promocao=parametro_promo,
            subtotal_centavos=calculo.subtotal_centavos,
            economia_centavos=calculo.economia_centavos,
            unidade=unidade,
            peso_gramas=peso_gramas,
            categoria=categoria,
        )
    except (ErroValidacaoDominio, ErroCalculoFinanceiro) as erro:
        raise ErroBackupInvalido(
            f"Item invalido em '{ctx}': {erro}"
        ) from erro

    return item


def _validar_sessao_backup(bruto: object, indice: int) -> SessaoBackup:
    """Valida uma sessao de compra e todos os seus itens aninhados."""
    ctx = f"sessoes[{indice}]"
    bloco = _exigir_dict(bruto, ctx)

    sessao_id = _exigir_int_opcional(bloco.get("id"), f"{ctx}.id")
    data_inicio = _exigir_iso8601(bloco.get("data_inicio"), f"{ctx}.data_inicio")
    data_fim_raw = bloco.get("data_fim")
    data_fim = (
        _exigir_iso8601(data_fim_raw, f"{ctx}.data_fim")
        if data_fim_raw is not None
        else None
    )

    status_str = _exigir_str(bloco.get("status"), f"{ctx}.status")
    try:
        status = StatusSessao(status_str)
    except ValueError as erro:
        raise ErroBackupInvalido(
            f"Status de sessao invalido em '{ctx}': '{status_str}'."
        ) from erro

    limite_centavos = _exigir_int_opcional(
        bloco.get("limite_centavos"),
        f"{ctx}.limite_centavos",
    )
    total_gasto = _exigir_int_estrito(
        bloco.get("total_gasto_centavos"),
        f"{ctx}.total_gasto_centavos",
    )
    total_economizado = _exigir_int_estrito(
        bloco.get("total_economizado_centavos"),
        f"{ctx}.total_economizado_centavos",
    )
    estabelecimento = _exigir_str_opcional(
        bloco.get("estabelecimento"),
        f"{ctx}.estabelecimento",
    )
    ajuste_raw = bloco.get("ajuste_caixa_centavos", 0)
    ajuste_caixa = _exigir_int_estrito(
        ajuste_raw,
        f"{ctx}.ajuste_caixa_centavos",
    )

    itens_raw = _exigir_lista(bloco.get("itens"), f"{ctx}.itens")
    itens_validados = tuple(
        _validar_item_compra_backup(item_raw, indice, idx_item)
        for idx_item, item_raw in enumerate(itens_raw)
    )

    soma_subtotais = sum(i.subtotal_centavos for i in itens_validados)
    if soma_subtotais + ajuste_caixa < 0:
        raise ErroBackupInvalido(
            f"Inconsistencia financeira em '{ctx}': ajuste de caixa resulta em total negativo."
        )

    try:
        sessao = SessaoCompra(
            id=sessao_id,
            data_inicio=data_inicio,
            data_fim=data_fim,
            status=status,
            limite_centavos=limite_centavos,
            total_gasto_centavos=total_gasto,
            total_economizado_centavos=total_economizado,
            estabelecimento=estabelecimento,
            ajuste_caixa_centavos=ajuste_caixa,
        )
    except ErroValidacaoDominio as erro:
        raise ErroBackupInvalido(
            f"Sessao invalida em '{ctx}': {erro}"
        ) from erro

    return SessaoBackup(sessao=sessao, itens=itens_validados)


def _validar_item_lista_backup(
    bruto: object,
    indice: int,
) -> ItemListaCompras:
    """Valida um item da Lista de Compras Previa presente no backup JSON."""
    ctx = f"itens_lista[{indice}]"
    bloco = _exigir_dict(bruto, ctx)

    item_id = _exigir_int_opcional(bloco.get("id"), f"{ctx}.id")
    nome = _exigir_str(bloco.get("nome"), f"{ctx}.nome")
    observacao = _exigir_str_opcional(
        bloco.get("observacao"),
        f"{ctx}.observacao",
    )
    comprado = bloco.get("comprado")
    if not isinstance(comprado, bool):
        raise ErroBackupInvalido(
            f"O campo '{ctx}.comprado' deve ser booleano (true/false)."
        )
    criado_em = _exigir_iso8601(bloco.get("criado_em"), f"{ctx}.criado_em")

    try:
        return ItemListaCompras(
            id=item_id,
            nome=nome,
            observacao=observacao,
            comprado=comprado,
            criado_em=criado_em,
        )
    except ErroValidacaoDominio as erro:
        raise ErroBackupInvalido(
            f"Item da lista invalido em '{ctx}': {erro}"
        ) from erro


def validar_e_carregar_backup_json(conteudo_json: str) -> DadosBackupValidado:
    """Valida schema, tipos, enums e invariantes de um texto JSON de backup.

    Args:
        conteudo_json: Conteudo textual UTF-8 do arquivo de backup.

    Returns:
        Instancia imutavel de DadosBackupValidado pronta para restauracao atomica.
    """
    if not isinstance(conteudo_json, str) or not conteudo_json.strip():
        raise ErroBackupInvalido("O conteudo do backup JSON esta vazio.")

    tamanho_bytes = len(conteudo_json.encode("utf-8"))
    if tamanho_bytes > TAMANHO_MAXIMO_BACKUP_BYTES:
        raise ErroBackupInvalido(
            "O backup JSON excede o tamanho maximo permitido de 10 MB."
        )

    try:
        raiz_bruta = json.loads(
            conteudo_json,
            parse_float=_rejeitar_float_json,
            parse_constant=_rejeitar_constante_json,
        )
    except json.JSONDecodeError as erro:
        raise ErroBackupInvalido(
            f"Arquivo JSON malformado: {erro.msg} (linha {erro.lineno})."
        ) from erro

    raiz = _exigir_dict(raiz_bruta, "raiz")

    versao = _exigir_int_estrito(raiz.get("versao_schema"), "versao_schema")
    if versao != VERSAO_SCHEMA_BACKUP:
        raise ErroBackupInvalido(
            f"Versao de schema incompativel: {versao} (esperado {VERSAO_SCHEMA_BACKUP})."
        )

    gerado_em = _exigir_iso8601(raiz.get("gerado_em"), "gerado_em")
    preferencias = _validar_preferencias_backup(raiz.get("preferencias"))

    sessoes_raw = _exigir_lista(raiz.get("sessoes"), "sessoes")
    sessoes_validadas = tuple(
        _validar_sessao_backup(sessao_raw, idx)
        for idx, sessao_raw in enumerate(sessoes_raw)
    )

    qtd_ativas = sum(
        1
        for sb in sessoes_validadas
        if sb.sessao.status == StatusSessao.EM_ANDAMENTO
    )
    if qtd_ativas > 1:
        raise ErroBackupInvalido(
            "O backup contem mais de uma sessao com status EM_ANDAMENTO."
        )

    lista_raw = _exigir_lista(raiz.get("itens_lista"), "itens_lista")
    itens_lista_validados = tuple(
        _validar_item_lista_backup(item_raw, idx)
        for idx, item_raw in enumerate(lista_raw)
    )

    return DadosBackupValidado(
        versao_schema=versao,
        gerado_em=gerado_em,
        preferencias=preferencias,
        sessoes=sessoes_validadas,
        itens_lista=itens_lista_validados,
    )


def ler_arquivo_backup_json(caminho: Path) -> DadosBackupValidado:
    """Valida existencia, limite de 10 MB e encoding UTF-8 antes de carregar o JSON.

    Args:
        caminho: Caminho para o arquivo .json de backup.

    Returns:
        DadosBackupValidado reconstruido e validado.
    """
    if not isinstance(caminho, (Path, str)):
        raise ErroBackupInvalido("O caminho do backup deve ser um objeto Path.")

    alvo = Path(caminho)
    if not alvo.exists() or not alvo.is_file():
        raise ErroBackupInvalido(
            f"Arquivo de backup nao encontrado: '{alvo}'."
        )

    try:
        tamanho = alvo.stat().st_size
    except OSError as erro:
        raise ErroBackupInvalido(
            f"Nao foi possivel inspecionar o arquivo de backup: {erro}"
        ) from erro

    if tamanho <= 0:
        raise ErroBackupInvalido("O arquivo de backup esta vazio.")
    if tamanho > TAMANHO_MAXIMO_BACKUP_BYTES:
        raise ErroBackupInvalido(
            "O arquivo de backup excede o limite de seguranca de 10 MB."
        )

    try:
        conteudo_bytes = alvo.read_bytes()
        conteudo_texto = conteudo_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as erro:
        raise ErroBackupInvalido(
            "O arquivo de backup nao possui codificacao UTF-8 valida."
        ) from erro
    except OSError as erro:
        raise ErroBackupInvalido(
            f"Erro de leitura no arquivo de backup: {erro}"
        ) from erro

    return validar_e_carregar_backup_json(conteudo_texto)


def listar_backups_json_locais(diretorio: Path | None = None) -> list[Path]:
    """Lista arquivos .json do diretorio de exports do mais recente ao mais antigo."""
    pasta = (
        Path(diretorio)
        if diretorio is not None
        else obter_diretorio_exports()
    )
    if not pasta.exists() or not pasta.is_dir():
        return []

    arquivos = [p for p in pasta.glob("*.json") if p.is_file()]
    arquivos.sort(
        key=lambda p: (p.stat().st_mtime_ns, p.name),
        reverse=True,
    )
    return arquivos


__all__ = [
    "DadosBackupValidado",
    "ErroBackupInvalido",
    "SessaoBackup",
    "TAMANHO_MAXIMO_BACKUP_BYTES",
    "VERSAO_SCHEMA_BACKUP",
    "gerar_payload_backup",
    "ler_arquivo_backup_json",
    "listar_backups_json_locais",
    "salvar_backup_json",
    "serializar_backup_json",
    "validar_e_carregar_backup_json",
]
