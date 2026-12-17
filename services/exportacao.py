"""Servico puro de exportacao de resumo textual e backup CSV seguro do P4 Market."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from pathlib import Path
from typing import Final

from core.config import DB_PATH
from models.item import (
    ErroValidacaoDominio,
    ItemCompra,
    TipoPromocao,
    TipoUnidadeItem,
)
from models.sessao import SessaoCompra
from services.calculadora import formatar_brl, formatar_peso
from services.categorias import obter_rotulo_categoria

_PREFIXOS_FORMULA_CSV: Final[tuple[str, ...]] = ("=", "+", "-", "@", "\t", "\r")
_COLUNAS_CSV_HISTORICO: Final[tuple[str, ...]] = (
    "sessao_id",
    "data_compra",
    "status",
    "estabelecimento",
    "limite_brl",
    "total_gasto_brl",
    "total_economizado_brl",
    "ajuste_caixa_brl",
    "item_nome",
    "categoria",
    "quantidade",
    "unidade",
    "peso_gramas",
    "preco_unitario_brl",
    "tipo_promocao",
    "parametro_promocao",
    "subtotal_brl",
    "economia_item_brl",
)


class ErroExportacao(ErroValidacaoDominio):
    """Excecao lancada quando os dados ou destino de exportacao sao invalidos."""


def _formatar_ajuste_caixa_brl(ajuste_centavos: int) -> str:
    """Formata o ajuste de caixa com sinal (+/-) quando diferente de zero."""
    if ajuste_centavos < 0:
        return f"-{formatar_brl(abs(ajuste_centavos))}"
    if ajuste_centavos > 0:
        return f"+{formatar_brl(ajuste_centavos)}"
    return formatar_brl(0)


def _formatar_data_hora_br(data_iso: str) -> str:
    """Converte timestamp ISO-8601 para o formato brasileiro 'DD/MM/YYYY HH:MM'."""
    instante = datetime.fromisoformat(data_iso)
    return instante.strftime("%d/%m/%Y %H:%M")


def _descrever_promocao_texto(item: ItemCompra) -> str | None:
    """Retorna descricao legivel em PT-BR da promocao aplicada ao item."""
    if item.tipo_promocao == TipoPromocao.NENHUMA:
        return None

    if item.tipo_promocao == TipoPromocao.DESCONTO_PERCENTUAL:
        param = (item.parametro_promocao or "").replace(".", ",")
        return f"{param}% de desconto"

    if item.tipo_promocao == TipoPromocao.PRECO_PROMOCIONAL:
        if item.parametro_promocao and item.parametro_promocao.isdigit():
            sufixo = (
                "/kg" if item.unidade == TipoUnidadeItem.QUILOGRAMA else ""
            )
            return (
                f"Preço promocional "
                f"{formatar_brl(int(item.parametro_promocao))}{sufixo}"
            )
        return "Preço promocional"

    if item.tipo_promocao == TipoPromocao.LEVE_X_PAGUE_Y:
        partes = (item.parametro_promocao or "").split(":")
        if len(partes) == 2:
            return f"Leve {partes[0]} Pague {partes[1]}"
        return "Leve X Pague Y"

    return None


def sanitizar_celula_csv(valor: str) -> str:
    """Protege uma celula textual contra CSV Formula Injection.

    Prefixa com apostrofo simples (') qualquer string que comece com '=', '+',
    '-', '@', '\\t' ou '\\r' (incluindo casos com espacos iniciais antes desses
    caracteres), impedindo execucao de formulas ao abrir em planilhas.

    Args:
        valor: Conteudo textual da celula.

    Returns:
        Texto seguro para gravacao em CSV.
    """
    if not isinstance(valor, str):
        raise ErroExportacao("O valor da celula CSV deve ser uma string.")

    if not valor:
        return valor

    if valor.startswith(_PREFIXOS_FORMULA_CSV) or (
        valor.lstrip().startswith(_PREFIXOS_FORMULA_CSV)
        and not valor.startswith("'")
    ):
        return f"'{valor}"

    return valor


def gerar_resumo_texto_compra(
    sessao: SessaoCompra,
    itens: list[ItemCompra],
) -> str:
    """Gera resumo textual limpo e estruturado pronto para compartilhamento.

    Compativel com formatacao de negrito simples do WhatsApp e notas, sem emojis
    e com valores monetarios formatados exclusivamente via formatar_brl.

    Args:
        sessao: Sessao de compra avaliada.
        itens: Lista de itens pertencentes a sessao.

    Returns:
        String formatada em PT-BR com data, itens, totais e limite.
    """
    if not isinstance(sessao, SessaoCompra):
        raise ErroExportacao("O parametro 'sessao' deve ser uma SessaoCompra.")
    if not isinstance(itens, list):
        raise ErroExportacao("O parametro 'itens' deve ser uma lista de ItemCompra.")

    data_ref = sessao.data_fim or sessao.data_inicio
    data_formatada = _formatar_data_hora_br(data_ref)

    linhas: list[str] = [
        "*P4 Market - Resumo da Compra*",
        f"Data: {data_formatada}",
    ]
    if sessao.estabelecimento:
        linhas.append(f"Estabelecimento: {sessao.estabelecimento}")
    linhas.extend(["", "*Itens:*"])

    if not itens:
        linhas.append("Nenhum item registrado.")
    else:
        for indice, item in enumerate(itens, start=1):
            if not isinstance(item, ItemCompra):
                raise ErroExportacao(
                    "Todos os elementos de 'itens' devem ser ItemCompra."
                )
            if (
                item.unidade == TipoUnidadeItem.QUILOGRAMA
                and item.peso_gramas is not None
            ):
                linha_item = (
                    f"{indice}. {item.nome} - "
                    f"{formatar_peso(item.peso_gramas)} x "
                    f"{formatar_brl(item.preco_unitario_centavos)}/kg = "
                    f"{formatar_brl(item.subtotal_centavos)}"
                )
            else:
                linha_item = (
                    f"{indice}. {item.nome} - "
                    f"{item.quantidade}x {formatar_brl(item.preco_unitario_centavos)} = "
                    f"{formatar_brl(item.subtotal_centavos)}"
                )
            detalhes_promo: list[str] = []
            desc_promo = _descrever_promocao_texto(item)
            if desc_promo is not None:
                detalhes_promo.append(desc_promo)
            if item.economia_centavos > 0:
                detalhes_promo.append(
                    f"economia de {formatar_brl(item.economia_centavos)}"
                )
            if detalhes_promo:
                linha_item = f"{linha_item} ({', '.join(detalhes_promo)})"
            linhas.append(linha_item)

    linhas.append("")
    if sessao.ajuste_caixa_centavos < 0:
        linhas.append(
            f"Desconto no caixa: -{formatar_brl(abs(sessao.ajuste_caixa_centavos))}"
        )
    elif sessao.ajuste_caixa_centavos > 0:
        linhas.append(
            f"Acréscimo no caixa: +{formatar_brl(sessao.ajuste_caixa_centavos)}"
        )
    linhas.extend(
        [
            f"*Total Gasto:* {formatar_brl(sessao.total_gasto_centavos)}",
            f"*Economia em Promoções:* {formatar_brl(sessao.total_economizado_centavos)}",
        ]
    )

    if sessao.limite_centavos is not None:
        linhas.append(
            f"*Limite Definido:* {formatar_brl(sessao.limite_centavos)}"
        )

    return "\n".join(linhas)


def gerar_csv_historico(
    sessoes: list[SessaoCompra],
    itens_por_sessao: dict[int, list[ItemCompra]],
) -> str:
    """Gera o conteudo CSV completo do historico de compras salvas.

    Utiliza delimitador ';' (padrao PT-BR), terminador '\\n' e sanitizacao
    contra CSV Formula Injection em todas as celulas textuais.

    Args:
        sessoes: Lista de sessoes salvas.
        itens_por_sessao: Mapeamento de sessao_id para sua lista de ItemCompra.

    Returns:
        Conteudo textual completo do arquivo CSV.
    """
    if not isinstance(sessoes, list):
        raise ErroExportacao("O parametro 'sessoes' deve ser uma lista.")
    if not isinstance(itens_por_sessao, dict):
        raise ErroExportacao(
            "O parametro 'itens_por_sessao' deve ser um dicionario."
        )

    buffer = io.StringIO()
    escritor = csv.writer(buffer, delimiter=";", lineterminator="\n")
    escritor.writerow(_COLUNAS_CSV_HISTORICO)

    for sessao in sessoes:
        if not isinstance(sessao, SessaoCompra):
            raise ErroExportacao(
                "Todos os elementos de 'sessoes' devem ser SessaoCompra."
            )

        sessao_id_str = str(sessao.id) if sessao.id is not None else ""
        data_ref = sessao.data_fim or sessao.data_inicio
        data_compra = _formatar_data_hora_br(data_ref)
        status_str = sanitizar_celula_csv(sessao.status.value)
        estabelecimento_str = (
            sanitizar_celula_csv(sessao.estabelecimento)
            if sessao.estabelecimento is not None
            else ""
        )
        limite_brl = (
            formatar_brl(sessao.limite_centavos)
            if sessao.limite_centavos is not None
            else ""
        )
        total_gasto_brl = formatar_brl(sessao.total_gasto_centavos)
        total_economizado_brl = formatar_brl(sessao.total_economizado_centavos)
        ajuste_caixa_brl = _formatar_ajuste_caixa_brl(
            sessao.ajuste_caixa_centavos
        )

        itens_sessao = (
            itens_por_sessao.get(sessao.id, []) if sessao.id is not None else []
        )

        if not itens_sessao:
            escritor.writerow(
                [
                    sessao_id_str,
                    data_compra,
                    status_str,
                    estabelecimento_str,
                    limite_brl,
                    total_gasto_brl,
                    total_economizado_brl,
                    ajuste_caixa_brl,
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                ]
            )
            continue

        for item in itens_sessao:
            if not isinstance(item, ItemCompra):
                raise ErroExportacao(
                    "Todos os itens mapeados devem ser instancias de ItemCompra."
                )
            param_promo = (
                sanitizar_celula_csv(item.parametro_promocao)
                if item.parametro_promocao is not None
                else ""
            )
            peso_str = (
                str(item.peso_gramas) if item.peso_gramas is not None else ""
            )
            escritor.writerow(
                [
                    sessao_id_str,
                    data_compra,
                    status_str,
                    estabelecimento_str,
                    limite_brl,
                    total_gasto_brl,
                    total_economizado_brl,
                    ajuste_caixa_brl,
                    sanitizar_celula_csv(item.nome),
                    sanitizar_celula_csv(
                        obter_rotulo_categoria(item.categoria)
                    ),
                    str(item.quantidade),
                    sanitizar_celula_csv(item.unidade.value),
                    peso_str,
                    formatar_brl(item.preco_unitario_centavos),
                    sanitizar_celula_csv(item.tipo_promocao.value),
                    param_promo,
                    formatar_brl(item.subtotal_centavos),
                    formatar_brl(item.economia_centavos),
                ]
            )

    return buffer.getvalue()


def salvar_backup_csv(
    sessoes: list[SessaoCompra],
    itens_por_sessao: dict[int, list[ItemCompra]],
    diretorio_destino: Path | None = None,
    referencia: datetime | None = None,
) -> Path:
    """Grava arquivo CSV de backup em diretorio seguro com encoding utf-8-sig.

    Args:
        sessoes: Lista de sessoes salvas a exportar.
        itens_por_sessao: Itens agrupados por sessao_id.
        diretorio_destino: Diretorio opcional de saida (padrao DB_PATH.parent / 'exports').
        referencia: Data/hora opcional para composicao do nome do arquivo.

    Returns:
        Objeto Path apontando para o arquivo CSV gravado.
    """
    pasta = (
        diretorio_destino
        if diretorio_destino is not None
        else DB_PATH.parent / "exports"
    )
    pasta_resolvida = Path(pasta).expanduser().resolve()
    pasta_resolvida.mkdir(parents=True, exist_ok=True)

    instante = (
        referencia if referencia is not None else datetime.now(timezone.utc)
    )
    nome_arquivo = f"p4_market_backup_{instante.strftime('%Y%m%d_%H%M%S')}.csv"
    caminho_arquivo = pasta_resolvida / nome_arquivo

    conteudo_csv = gerar_csv_historico(sessoes, itens_por_sessao)
    caminho_arquivo.write_text(conteudo_csv, encoding="utf-8-sig")
    return caminho_arquivo


__all__ = [
    "ErroExportacao",
    "gerar_csv_historico",
    "gerar_resumo_texto_compra",
    "salvar_backup_csv",
    "sanitizar_celula_csv",
]
