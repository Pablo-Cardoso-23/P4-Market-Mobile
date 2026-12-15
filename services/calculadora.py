"""Motor de calculo financeiro e conversoes monetarias livres de ponto flutuante."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from enum import StrEnum
from typing import Final

from models.item import (
    ErroParametroPromocao,
    ErroValidacaoDominio,
    ErroValidacaoItem,
    ResultadoCalculoItem,
    TipoPromocao,
    TipoUnidadeItem,
    converter_tipo_promocao,
    converter_tipo_unidade,
    extrair_leve_x_pague_y,
    extrair_percentual_promocao,
    extrair_preco_promocional_centavos,
)

_MIL: Final[Decimal] = Decimal("1000")
_CEM: Final[Decimal] = Decimal("100")
_ZERO: Final[Decimal] = Decimal("0")
_UNIDADE_INTEIRA: Final[Decimal] = Decimal("1")
_DUAS_CASAS: Final[Decimal] = Decimal("0.01")
_PADRAO_MILHAR_BR: Final[re.Pattern[str]] = re.compile(
    r"^[+-]?\d{1,3}(?:\.\d{3})+,\d+$"
)


class ErroCalculoFinanceiro(ErroValidacaoDominio):
    """Excecao base para erros de conversao ou calculo financeiro."""


class ValorMonetarioInvalidoError(ErroCalculoFinanceiro):
    """Excecao lancada para entradas monetarias invalidas, negativas ou em float."""


class PrecoInvalidoError(ErroCalculoFinanceiro):
    """Excecao lancada quando o preco unitario em centavos e invalido ou negativo."""


class QuantidadeInvalidaError(ErroCalculoFinanceiro):
    """Excecao lancada quando a quantidade do item e menor ou igual a zero ou invalida."""


class PesoInvalidoError(ErroCalculoFinanceiro):
    """Excecao lancada quando o peso em gramas ou unidade do item e invalido."""


class AjusteFechamentoInvalidoError(ErroCalculoFinanceiro):
    """Excecao lancada quando os parametros de ajuste de fechamento sao invalidos."""


class TipoAjusteFechamento(StrEnum):
    """Modalidades de conciliacao de caixa ao finalizar uma compra."""

    NENHUM = "nenhum"
    CONFERIR_CAIXA = "conferir_caixa"
    DESCONTO_VALOR = "desconto_valor"
    DESCONTO_PERCENTUAL = "desconto_percentual"
    ACRESCIMO_VALOR = "acrescimo_valor"


@dataclass(frozen=True, slots=True)
class ResultadoAjusteFechamento:
    """Resultado imutavel do calculo de ajuste de fechamento em centavos."""

    subtotal_itens_centavos: int
    economia_itens_centavos: int
    ajuste_caixa_centavos: int
    total_final_centavos: int
    economia_total_centavos: int
    descricao_diferenca: str


class PromocaoInvalidaError(ErroCalculoFinanceiro, ErroParametroPromocao):
    """Excecao lancada quando a modalidade ou parametro de promocao e invalido."""


def _normalizar_texto_monetario(texto_bruto: str) -> str:
    """Normaliza representacoes textuais em BRL ou padrao decimal para Decimal."""
    texto = texto_bruto.strip()
    if texto.startswith("R$"):
        texto = texto[2:].strip()

    if not texto:
        raise ValorMonetarioInvalidoError(
            "A string de valor monetario nao pode ser vazia."
        )

    if "," in texto and "." in texto:
        if not _PADRAO_MILHAR_BR.match(texto):
            raise ValorMonetarioInvalidoError(
                f"Formato monetario invalido: '{texto_bruto}'."
            )
        return texto.replace(".", "").replace(",", ".")

    if "," in texto:
        if texto.count(",") > 1:
            raise ValorMonetarioInvalidoError(
                f"Formato monetario invalido: '{texto_bruto}'."
            )
        return texto.replace(",", ".")

    return texto


def reais_para_centavos(valor: Decimal | str | int) -> int:
    """Converte um valor em Reais (Decimal, str ou int) para centavos inteiros.

    Rejeita explicitamente valores do tipo float, bool e valores negativos.
    Aplica arredondamento financeiro ROUND_HALF_UP.

    Args:
        valor: Valor monetario em Reais representado como Decimal, str ou int.

    Returns:
        Valor inteiro correspondente em centavos.
    """
    if isinstance(valor, (float, bool)):
        raise ValorMonetarioInvalidoError(
            "Uso de float ou bool e proibido para valores monetarios. Use Decimal, str ou int."
        )

    if isinstance(valor, Decimal):
        valor_decimal = valor
    elif isinstance(valor, int):
        valor_decimal = Decimal(valor)
    elif isinstance(valor, str):
        texto_normalizado = _normalizar_texto_monetario(valor)
        try:
            valor_decimal = Decimal(texto_normalizado)
        except InvalidOperation as erro:
            raise ValorMonetarioInvalidoError(
                f"Nao foi possivel converter '{valor}' para Decimal."
            ) from erro
    else:
        raise ValorMonetarioInvalidoError(
            f"Tipo nao suportado para conversao monetaria: {type(valor).__name__}."
        )

    if not valor_decimal.is_finite():
        raise ValorMonetarioInvalidoError(
            "O valor monetario deve ser um numero finito."
        )

    if valor_decimal < _ZERO:
        raise ValorMonetarioInvalidoError(
            "Valores monetarios negativos nao sao permitidos."
        )

    centavos = (valor_decimal * _CEM).quantize(
        _UNIDADE_INTEIRA, rounding=ROUND_HALF_UP
    )
    return int(centavos)


def centavos_para_reais(centavos: int) -> Decimal:
    """Converte um valor inteiro em centavos para Reais com duas casas decimais.

    Args:
        centavos: Valor inteiro nao negativo em centavos.

    Returns:
        Instancia de Decimal quantizada em duas casas decimais.
    """
    if isinstance(centavos, bool) or not isinstance(centavos, int):
        raise ValorMonetarioInvalidoError(
            "O valor em centavos deve ser um numero inteiro (int)."
        )

    if centavos < 0:
        raise ValorMonetarioInvalidoError(
            "O valor em centavos nao pode ser negativo."
        )

    return (Decimal(centavos) / _CEM).quantize(
        _DUAS_CASAS, rounding=ROUND_HALF_UP
    )


def formatar_brl(valor: int | Decimal) -> str:
    """Formata um valor monetario no padrao brasileiro 'R$ X.XXX,XX'.

    Aceita um inteiro representando centavos ou um Decimal representando Reais,
    sem depender de configuracoes de locale do sistema operacional.

    Args:
        valor: Inteiro nao negativo em centavos ou Decimal nao negativo em Reais.

    Returns:
        String formatada em moeda brasileira (BRL).
    """
    if isinstance(valor, (float, bool)):
        raise ValorMonetarioInvalidoError(
            "Uso de float ou bool e proibido em formatar_brl."
        )

    if isinstance(valor, int):
        centavos_totais = valor
        if centavos_totais < 0:
            raise ValorMonetarioInvalidoError(
                "O valor para formatacao BRL nao pode ser negativo."
            )
    elif isinstance(valor, Decimal):
        if not valor.is_finite() or valor < _ZERO:
            raise ValorMonetarioInvalidoError(
                "O Decimal para formatacao BRL deve ser finito e nao negativo."
            )
        centavos_totais = int(
            (valor * _CEM).quantize(_UNIDADE_INTEIRA, rounding=ROUND_HALF_UP)
        )
    else:
        raise ValorMonetarioInvalidoError(
            f"Tipo invalido para formatar_brl: {type(valor).__name__}."
        )

    reais_inteiros, centavos_restantes = divmod(centavos_totais, 100)
    reais_com_milhar = f"{reais_inteiros:,}".replace(",", ".")
    return f"R$ {reais_com_milhar},{centavos_restantes:02d}"


def formatar_peso(peso_gramas: int) -> str:
    """Formata um peso inteiro em gramas para exibicao legivel em PT-BR.

    Valores abaixo de 1000 g sao exibidos em gramas (ex.: '650 g'); a partir de
    1000 g sao exibidos em quilogramas (ex.: '1 kg' ou '1,250 kg').

    Args:
        peso_gramas: Peso positivo em gramas inteiras.

    Returns:
        String formatada em 'g' ou 'kg'.
    """
    if isinstance(peso_gramas, bool) or not isinstance(peso_gramas, int):
        raise PesoInvalidoError("O peso em gramas deve ser um numero inteiro.")
    if peso_gramas <= 0:
        raise PesoInvalidoError(
            "O peso em gramas deve ser estritamente maior que zero."
        )

    if peso_gramas < 1000:
        return f"{peso_gramas} g"

    quilos, resto_gramas = divmod(peso_gramas, 1000)
    quilos_fmt = f"{quilos:,}".replace(",", ".")
    if resto_gramas == 0:
        return f"{quilos_fmt} kg"
    return f"{quilos_fmt},{resto_gramas:03d} kg"


def converter_entrada_peso_para_gramas(
    texto: str,
    em_quilogramas: bool,
) -> int:
    """Converte entrada textual de peso (kg ou g) para gramas inteiras com Decimal.

    Args:
        texto: Texto digitado pelo usuario (ex.: '0,650' ou '650').
        em_quilogramas: True quando a entrada estiver em kg, False quando em g.

    Returns:
        Peso inteiro positivo em gramas arredondado via ROUND_HALF_UP.
    """
    if not isinstance(texto, str) or not isinstance(em_quilogramas, bool):
        raise PesoInvalidoError("Entrada de peso ou sinalizador de unidade invalido.")

    limpo = texto.strip()
    if not limpo:
        raise PesoInvalidoError("Informe o peso do item.")

    if "," in limpo and "." in limpo:
        raise PesoInvalidoError(f"Formato de peso invalido: '{texto}'.")

    normalizado = limpo.replace(",", ".")
    try:
        valor_dec = Decimal(normalizado)
    except InvalidOperation as erro:
        raise PesoInvalidoError(
            f"Nao foi possivel converter o peso '{texto}'."
        ) from erro

    if not valor_dec.is_finite() or valor_dec <= _ZERO:
        raise PesoInvalidoError("O peso informado deve ser maior que zero.")

    fator = _MIL if em_quilogramas else _UNIDADE_INTEIRA
    gramas_dec = (valor_dec * fator).quantize(
        _UNIDADE_INTEIRA, rounding=ROUND_HALF_UP
    )
    gramas = int(gramas_dec)
    if gramas <= 0:
        raise PesoInvalidoError("O peso convertido deve ser maior que zero gramas.")

    return gramas


def calcular_item(
    preco_unitario_centavos: int,
    quantidade: int = 1,
    tipo_promocao: TipoPromocao = TipoPromocao.NENHUMA,
    parametro_promocao: str | None = None,
    unidade: TipoUnidadeItem = TipoUnidadeItem.UNIDADE,
    peso_gramas: int | None = None,
) -> ResultadoCalculoItem:
    """Calcula subtotal e economia de um item por unidade (UN) ou por peso (KG).

    Suporta as modalidades:
    - NENHUMA: subtotal = bruto; economia = 0.
    - DESCONTO_PERCENTUAL: aplica desconto percentual (0 < p <= 100) sobre o bruto.
    - PRECO_PROMOCIONAL: aplica preco unitario/por-kg promocional (< original).
    - LEVE_X_PAGUE_Y: exclusivo para UN, aplicando desconto em grupos completos.

    Args:
        preco_unitario_centavos: Preco por unidade (UN) ou por 1 kg (KG) em centavos.
        quantidade: Quantidade inteira (> 0 para UN; obrigatoriamente 1 para KG).
        tipo_promocao: Modalidade de promocao aplicada ao item.
        parametro_promocao: Parametro textual estruturado conforme a promocao.
        unidade: TipoUnidadeItem.UNIDADE ('UN') ou TipoUnidadeItem.QUILOGRAMA ('KG').
        peso_gramas: Peso positivo em gramas para KG, ou None para UN.

    Returns:
        ResultadoCalculoItem contendo subtotal_centavos, economia_centavos e
        total_bruto_centavos.
    """
    if isinstance(preco_unitario_centavos, bool) or not isinstance(
        preco_unitario_centavos, int
    ):
        raise PrecoInvalidoError(
            "O preco unitario deve ser um numero inteiro em centavos."
        )
    if preco_unitario_centavos < 0:
        raise PrecoInvalidoError(
            "O preco unitario em centavos nao pode ser negativo."
        )

    if isinstance(quantidade, bool) or not isinstance(quantidade, int):
        raise QuantidadeInvalidaError(
            "A quantidade deve ser um numero inteiro."
        )
    if quantidade <= 0:
        raise QuantidadeInvalidaError(
            "A quantidade deve ser estritamente maior que zero."
        )

    try:
        unidade_norm = converter_tipo_unidade(unidade)
    except ErroValidacaoItem as erro:
        raise PesoInvalidoError(str(erro)) from erro

    if parametro_promocao is not None and not isinstance(parametro_promocao, str):
        raise PromocaoInvalidaError(
            "O parametro de promocao deve ser uma string ou None."
        )

    try:
        modalidade = converter_tipo_promocao(tipo_promocao)
    except ErroParametroPromocao as erro:
        raise PromocaoInvalidaError(str(erro)) from erro

    if unidade_norm == TipoUnidadeItem.UNIDADE:
        if peso_gramas is not None:
            raise PesoInvalidoError(
                "Itens por unidade (UN) nao devem receber peso_gramas."
            )
        fator_quantidade = Decimal(quantidade)
    else:
        if quantidade != 1:
            raise QuantidadeInvalidaError(
                "Para itens vendidos por peso (KG), a quantidade deve ser igual a 1."
            )
        if isinstance(peso_gramas, bool) or not isinstance(peso_gramas, int):
            raise PesoInvalidoError(
                "Para itens vendidos por peso (KG), peso_gramas deve ser um inteiro."
            )
        if peso_gramas <= 0:
            raise PesoInvalidoError(
                "O peso em gramas deve ser estritamente maior que zero."
            )
        if modalidade == TipoPromocao.LEVE_X_PAGUE_Y:
            raise PromocaoInvalidaError(
                "A promocao Leve X Pague Y nao se aplica a itens vendidos por peso (KG)."
            )
        fator_quantidade = Decimal(peso_gramas) / _MIL

    preco_dec = Decimal(preco_unitario_centavos)
    bruto_dec = (preco_dec * fator_quantidade).quantize(
        _UNIDADE_INTEIRA, rounding=ROUND_HALF_UP
    )
    total_bruto_centavos = int(bruto_dec)

    if modalidade == TipoPromocao.NENHUMA:
        if parametro_promocao is not None and parametro_promocao.strip() != "":
            raise PromocaoInvalidaError(
                "Promocao NENHUMA nao aceita parametro_promocao preenchido."
            )
        return ResultadoCalculoItem(
            subtotal_centavos=total_bruto_centavos,
            economia_centavos=0,
            total_bruto_centavos=total_bruto_centavos,
        )

    if modalidade == TipoPromocao.DESCONTO_PERCENTUAL:
        try:
            percentual = extrair_percentual_promocao(parametro_promocao)
        except ErroParametroPromocao as erro:
            raise PromocaoInvalidaError(str(erro)) from erro

        economia_dec = ((bruto_dec * percentual) / _CEM).quantize(
            _UNIDADE_INTEIRA, rounding=ROUND_HALF_UP
        )
        economia_centavos = int(economia_dec)
        subtotal_centavos = total_bruto_centavos - economia_centavos
        return ResultadoCalculoItem(
            subtotal_centavos=subtotal_centavos,
            economia_centavos=economia_centavos,
            total_bruto_centavos=total_bruto_centavos,
        )

    if modalidade == TipoPromocao.PRECO_PROMOCIONAL:
        try:
            preco_promo_centavos = extrair_preco_promocional_centavos(
                parametro_promocao, preco_unitario_centavos
            )
        except ErroParametroPromocao as erro:
            raise PromocaoInvalidaError(str(erro)) from erro

        subtotal_dec = (Decimal(preco_promo_centavos) * fator_quantidade).quantize(
            _UNIDADE_INTEIRA, rounding=ROUND_HALF_UP
        )
        subtotal_centavos = int(subtotal_dec)
        economia_centavos = total_bruto_centavos - subtotal_centavos
        return ResultadoCalculoItem(
            subtotal_centavos=subtotal_centavos,
            economia_centavos=economia_centavos,
            total_bruto_centavos=total_bruto_centavos,
        )

    if modalidade == TipoPromocao.LEVE_X_PAGUE_Y:
        try:
            leve_x, pague_y = extrair_leve_x_pague_y(parametro_promocao)
        except ErroParametroPromocao as erro:
            raise PromocaoInvalidaError(str(erro)) from erro

        grupos_completos, unidades_excedentes = divmod(quantidade, leve_x)
        unidades_pagas = (grupos_completos * pague_y) + unidades_excedentes
        subtotal_dec = (Decimal(unidades_pagas) * preco_dec).quantize(
            _UNIDADE_INTEIRA, rounding=ROUND_HALF_UP
        )
        subtotal_centavos = int(subtotal_dec)
        economia_centavos = total_bruto_centavos - subtotal_centavos
        return ResultadoCalculoItem(
            subtotal_centavos=subtotal_centavos,
            economia_centavos=economia_centavos,
            total_bruto_centavos=total_bruto_centavos,
        )

    raise PromocaoInvalidaError(
        f"Modalidade de promocao nao tratada: {modalidade}"
    )


def _validar_centavos_ajuste(valor: object, nome_campo: str) -> int:
    """Garante inteiro nao negativo (rejeitando bool e float) para ajuste."""
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise AjusteFechamentoInvalidoError(
            f"O campo '{nome_campo}' deve ser um numero inteiro em centavos."
        )
    if valor < 0:
        raise AjusteFechamentoInvalidoError(
            f"O campo '{nome_campo}' nao pode ser negativo."
        )
    return valor


def calcular_ajuste_fechamento(
    subtotal_itens_centavos: int,
    economia_itens_centavos: int,
    tipo_ajuste: TipoAjusteFechamento,
    valor_centavos: int | None = None,
    percentual: Decimal | None = None,
) -> ResultadoAjusteFechamento:
    """Calcula a conciliacao de fechamento entre o total do app e o valor no caixa.

    Args:
        subtotal_itens_centavos: Soma dos subtotais dos itens do carrinho em centavos.
        economia_itens_centavos: Soma das economias promocionais dos itens em centavos.
        tipo_ajuste: Modalidade de ajuste escolhida no fechamento.
        valor_centavos: Valor em centavos (total no caixa, desconto ou acrescimo).
        percentual: Percentual Decimal (0 a 100) para DESCONTO_PERCENTUAL.

    Returns:
        Instancia imutavel de ResultadoAjusteFechamento.
    """
    subtotal = _validar_centavos_ajuste(
        subtotal_itens_centavos, "subtotal_itens_centavos"
    )
    economia_itens = _validar_centavos_ajuste(
        economia_itens_centavos, "economia_itens_centavos"
    )

    if isinstance(tipo_ajuste, TipoAjusteFechamento):
        modalidade = tipo_ajuste
    elif isinstance(tipo_ajuste, str):
        try:
            modalidade = TipoAjusteFechamento(tipo_ajuste.strip().lower())
        except ValueError as erro:
            raise AjusteFechamentoInvalidoError(
                f"Tipo de ajuste de fechamento invalido: '{tipo_ajuste}'."
            ) from erro
    else:
        raise AjusteFechamentoInvalidoError(
            "O tipo de ajuste deve ser uma instancia de TipoAjusteFechamento."
        )

    ajuste = 0
    descricao = "Sem ajuste"

    if modalidade == TipoAjusteFechamento.NENHUM:
        ajuste = 0
        descricao = "Sem ajuste"
    elif modalidade == TipoAjusteFechamento.CONFERIR_CAIXA:
        if valor_centavos is None:
            raise AjusteFechamentoInvalidoError(
                "Informe o valor cobrado no caixa para conferir a diferenca."
            )
        valor_caixa = _validar_centavos_ajuste(valor_centavos, "valor_centavos")
        ajuste = valor_caixa - subtotal
        if ajuste < 0:
            descricao = f"Desconto no caixa de {formatar_brl(abs(ajuste))}"
        elif ajuste > 0:
            descricao = f"Acréscimo no caixa de {formatar_brl(ajuste)}"
        else:
            descricao = "Valor exato sem diferença"
    elif modalidade == TipoAjusteFechamento.DESCONTO_VALOR:
        if valor_centavos is None:
            raise AjusteFechamentoInvalidoError(
                "Informe o valor do desconto em reais."
            )
        desconto = _validar_centavos_ajuste(valor_centavos, "valor_centavos")
        if desconto > subtotal:
            raise AjusteFechamentoInvalidoError(
                "O desconto nao pode ser maior que o subtotal da compra."
            )
        ajuste = -desconto
        descricao = (
            f"Desconto no caixa de {formatar_brl(desconto)}"
            if desconto > 0
            else "Sem ajuste"
        )
    elif modalidade == TipoAjusteFechamento.DESCONTO_PERCENTUAL:
        if percentual is None:
            raise AjusteFechamentoInvalidoError(
                "Informe o percentual de desconto."
            )
        if isinstance(percentual, bool) or not isinstance(percentual, Decimal):
            raise AjusteFechamentoInvalidoError(
                "O percentual de desconto deve ser informado como Decimal."
            )
        if not percentual.is_finite() or percentual < _ZERO or percentual > _CEM:
            raise AjusteFechamentoInvalidoError(
                "O percentual de desconto deve estar entre 0% e 100%."
            )
        desconto_dec = (Decimal(subtotal) * percentual / _CEM).quantize(
            _UNIDADE_INTEIRA, rounding=ROUND_HALF_UP
        )
        desconto = int(desconto_dec)
        ajuste = -desconto
        descricao = (
            f"Desconto no caixa de {formatar_brl(desconto)}"
            if desconto > 0
            else "Sem ajuste"
        )
    elif modalidade == TipoAjusteFechamento.ACRESCIMO_VALOR:
        if valor_centavos is None:
            raise AjusteFechamentoInvalidoError(
                "Informe o valor do acrescimo em reais."
            )
        acrescimo = _validar_centavos_ajuste(valor_centavos, "valor_centavos")
        ajuste = acrescimo
        descricao = (
            f"Acréscimo no caixa de {formatar_brl(acrescimo)}"
            if acrescimo > 0
            else "Sem ajuste"
        )

    total_final = subtotal + ajuste
    if total_final < 0:
        raise AjusteFechamentoInvalidoError(
            "O total final apos ajuste nao pode ser negativo."
        )

    economia_total = economia_itens + (abs(ajuste) if ajuste < 0 else 0)
    return ResultadoAjusteFechamento(
        subtotal_itens_centavos=subtotal,
        economia_itens_centavos=economia_itens,
        ajuste_caixa_centavos=ajuste,
        total_final_centavos=total_final,
        economia_total_centavos=economia_total,
        descricao_diferenca=descricao,
    )


__all__ = [
    "AjusteFechamentoInvalidoError",
    "ErroCalculoFinanceiro",
    "PesoInvalidoError",
    "PrecoInvalidoError",
    "PromocaoInvalidaError",
    "QuantidadeInvalidaError",
    "ResultadoAjusteFechamento",
    "TipoAjusteFechamento",
    "ValorMonetarioInvalidoError",
    "calcular_ajuste_fechamento",
    "calcular_item",
    "centavos_para_reais",
    "converter_entrada_peso_para_gramas",
    "formatar_brl",
    "formatar_peso",
    "reais_para_centavos",
]
