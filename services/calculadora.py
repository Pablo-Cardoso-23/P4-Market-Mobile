"""Motor de calculo financeiro e conversoes monetarias livres de ponto flutuante."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Final

from models.item import (
    ErroParametroPromocao,
    ErroValidacaoDominio,
    ResultadoCalculoItem,
    TipoPromocao,
    converter_tipo_promocao,
    extrair_leve_x_pague_y,
    extrair_percentual_promocao,
    extrair_preco_promocional_centavos,
)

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


def calcular_item(
    preco_unitario_centavos: int,
    quantidade: int,
    tipo_promocao: TipoPromocao = TipoPromocao.NENHUMA,
    parametro_promocao: str | None = None,
) -> ResultadoCalculoItem:
    """Calcula subtotal e economia de um item aplicando regras promocionais.

    Suporta as modalidades:
    - NENHUMA: subtotal = preco * quantidade; economia = 0.
    - DESCONTO_PERCENTUAL: aplica desconto percentual (0 < p <= 100) sobre o bruto.
    - PRECO_PROMOCIONAL: aplica preco unitario promocional em centavos (< original).
    - LEVE_X_PAGUE_Y: formato 'X:Y' (0 < Y < X), aplicando desconto em grupos
      completos e cobrando unidades excedentes pelo preco cheio.

    Args:
        preco_unitario_centavos: Preco unitario original em centavos (>= 0).
        quantidade: Quantidade de unidades compradas (> 0).
        tipo_promocao: Modalidade de promocao aplicada ao item.
        parametro_promocao: Parametro textual estruturado conforme a promocao.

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

    if parametro_promocao is not None and not isinstance(parametro_promocao, str):
        raise PromocaoInvalidaError(
            "O parametro de promocao deve ser uma string ou None."
        )

    try:
        modalidade = converter_tipo_promocao(tipo_promocao)
    except ErroParametroPromocao as erro:
        raise PromocaoInvalidaError(str(erro)) from erro

    preco_dec = Decimal(preco_unitario_centavos)
    qtd_dec = Decimal(quantidade)
    bruto_dec = (preco_dec * qtd_dec).quantize(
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

        subtotal_dec = (Decimal(preco_promo_centavos) * qtd_dec).quantize(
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


__all__ = [
    "ErroCalculoFinanceiro",
    "PrecoInvalidoError",
    "PromocaoInvalidaError",
    "QuantidadeInvalidaError",
    "ValorMonetarioInvalidoError",
    "calcular_item",
    "centavos_para_reais",
    "formatar_brl",
    "reais_para_centavos",
]
