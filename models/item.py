"""Modelos de dominio e validacoes para itens de compra e promocoes."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from enum import StrEnum

_PADRAO_INTEIRO: re.Pattern[str] = re.compile(r"^[+-]?\d+$")


class ErroValidacaoDominio(ValueError):
    """Excecao base para violacoes de regras de validacao nos modelos de dominio."""


class ErroValidacaoItem(ErroValidacaoDominio):
    """Excecao lancada quando os atributos de um item ou calculo sao invalidos."""


class ErroParametroPromocao(ErroValidacaoItem):
    """Excecao lancada quando o tipo ou parametro de promocao e invalido."""


class TipoPromocao(StrEnum):
    """Modalidades de promocao suportadas para itens de supermercado."""

    NENHUMA = "NENHUMA"
    DESCONTO_PERCENTUAL = "DESCONTO_PERCENTUAL"
    PRECO_PROMOCIONAL = "PRECO_PROMOCIONAL"
    LEVE_X_PAGUE_Y = "LEVE_X_PAGUE_Y"


class TipoUnidadeItem(StrEnum):
    """Unidade de comercializacao do item no carrinho (contagem ou peso)."""

    UNIDADE = "UN"
    QUILOGRAMA = "KG"


class CategoriaItem(StrEnum):
    """Categorias de classificacao de produtos de supermercado."""

    MERCEARIA = "mercearia"
    ACOUGUE = "acougue"
    HORTIFRUTI = "hortifruti"
    LATICINIOS = "laticinios"
    PADARIA = "padaria"
    BEBIDAS = "bebidas"
    LIMPEZA = "limpeza"
    HIGIENE = "higiene"
    OUTROS = "outros"


def converter_categoria_item(valor: object) -> CategoriaItem:
    """Converte e valida um valor para o enum CategoriaItem."""
    if isinstance(valor, CategoriaItem):
        return valor
    if isinstance(valor, str):
        try:
            return CategoriaItem(valor.strip().lower())
        except ValueError as erro:
            raise ErroValidacaoItem(
                f"Categoria de item desconhecida: '{valor}'."
            ) from erro
    raise ErroValidacaoItem(
        "A categoria do item deve ser uma instancia de CategoriaItem."
    )


def converter_tipo_unidade(valor: object) -> TipoUnidadeItem:
    """Converte e valida um valor para o enum TipoUnidadeItem."""
    if isinstance(valor, TipoUnidadeItem):
        return valor
    if isinstance(valor, str):
        try:
            return TipoUnidadeItem(valor.strip().upper())
        except ValueError as erro:
            raise ErroValidacaoItem(
                f"Tipo de unidade desconhecido: '{valor}'."
            ) from erro
    raise ErroValidacaoItem(
        "A unidade do item deve ser uma instancia de TipoUnidadeItem."
    )


def validar_inteiro_estrito(valor: object, nome_campo: str) -> int:
    """Garante que o valor seja um int puro, rejeitando bool, float e outros tipos."""
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise ErroValidacaoItem(
            f"O campo '{nome_campo}' deve ser um numero inteiro valido."
        )
    return valor


def converter_tipo_promocao(valor: object) -> TipoPromocao:
    """Converte e valida um valor para o enum TipoPromocao."""
    if isinstance(valor, TipoPromocao):
        return valor
    if isinstance(valor, str):
        try:
            return TipoPromocao(valor.strip())
        except ValueError as erro:
            raise ErroParametroPromocao(
                f"Tipo de promocao desconhecido: '{valor}'."
            ) from erro
    raise ErroParametroPromocao(
        "O tipo de promocao deve ser uma instancia de TipoPromocao."
    )


def extrair_percentual_promocao(parametro_promocao: str | None) -> Decimal:
    """Extrai e valida o percentual de desconto no intervalo (0, 100]."""
    if not isinstance(parametro_promocao, str) or not parametro_promocao.strip():
        raise ErroParametroPromocao(
            "O parametro de desconto percentual deve ser informado."
        )

    texto = parametro_promocao.strip()
    if "," in texto and "." in texto:
        raise ErroParametroPromocao(
            f"Formato invalido para percentual de desconto: '{parametro_promocao}'."
        )

    texto_normalizado = texto.replace(",", ".")
    try:
        percentual = Decimal(texto_normalizado)
    except InvalidOperation as erro:
        raise ErroParametroPromocao(
            f"Valor numerico invalido para desconto percentual: '{parametro_promocao}'."
        ) from erro

    if not percentual.is_finite():
        raise ErroParametroPromocao(
            "O percentual de desconto deve ser um numero finito."
        )

    if percentual <= Decimal("0") or percentual > Decimal("100"):
        raise ErroParametroPromocao(
            "O percentual de desconto deve ser maior que 0 e menor ou igual a 100."
        )

    return percentual


def extrair_preco_promocional_centavos(
    parametro_promocao: str | None,
    preco_unitario_centavos: int,
) -> int:
    """Extrai e valida o preco promocional unitario em centavos."""
    if not isinstance(parametro_promocao, str) or not parametro_promocao.strip():
        raise ErroParametroPromocao(
            "O preco promocional unitario em centavos deve ser informado."
        )

    texto = parametro_promocao.strip()
    if not _PADRAO_INTEIRO.match(texto):
        raise ErroParametroPromocao(
            "Para PRECO_PROMOCIONAL, o parametro deve ser um inteiro em centavos "
            f"(ex.: '799'), recebido: '{parametro_promocao}'."
        )

    preco_promocional = int(texto)
    if preco_promocional <= 0:
        raise ErroParametroPromocao(
            "O preco promocional unitario deve ser maior que zero centavos."
        )

    if preco_promocional >= preco_unitario_centavos:
        raise ErroParametroPromocao(
            "O preco promocional unitario deve ser menor que o preco original."
        )

    return preco_promocional


def extrair_leve_x_pague_y(parametro_promocao: str | None) -> tuple[int, int]:
    """Extrai e valida os parametros X e Y no formato estruturado 'X:Y'."""
    if not isinstance(parametro_promocao, str) or not parametro_promocao.strip():
        raise ErroParametroPromocao(
            "O parametro da promocao Leve X Pague Y deve ser informado no formato 'X:Y'."
        )

    partes = parametro_promocao.strip().split(":")
    if len(partes) != 2:
        raise ErroParametroPromocao(
            f"Formato invalido para Leve X Pague Y: '{parametro_promocao}'. "
            "Use o padrao 'X:Y' (ex.: '3:2')."
        )

    parte_x, parte_y = partes[0].strip(), partes[1].strip()
    if not _PADRAO_INTEIRO.match(parte_x) or not _PADRAO_INTEIRO.match(parte_y):
        raise ErroParametroPromocao(
            "Os parametros X e Y da promocao Leve X Pague Y devem ser inteiros."
        )

    leve_x = int(parte_x)
    pague_y = int(parte_y)

    if leve_x <= 0 or pague_y <= 0:
        raise ErroParametroPromocao(
            "Os valores X e Y da promocao Leve X Pague Y devem ser maiores que zero."
        )

    if pague_y >= leve_x:
        raise ErroParametroPromocao(
            "Na promocao Leve X Pague Y, a quantidade paga (Y) deve ser menor que "
            "a quantidade levada (X)."
        )

    return leve_x, pague_y


def normalizar_parametro_promocao(
    tipo_promocao: TipoPromocao,
    parametro_promocao: str | None,
    preco_unitario_centavos: int,
) -> str | None:
    """Valida e normaliza o parametro textual conforme a modalidade de promocao."""
    if parametro_promocao is not None and not isinstance(parametro_promocao, str):
        raise ErroParametroPromocao(
            "O parametro de promocao deve ser texto ou None."
        )

    if tipo_promocao == TipoPromocao.NENHUMA:
        if parametro_promocao is not None and parametro_promocao.strip() != "":
            raise ErroParametroPromocao(
                "Itens sem promocao (NENHUMA) nao devem possuir parametro de promocao."
            )
        return None

    if tipo_promocao == TipoPromocao.DESCONTO_PERCENTUAL:
        extrair_percentual_promocao(parametro_promocao)
        if parametro_promocao is None:
            raise ErroParametroPromocao(
                "O parametro de desconto percentual deve ser informado."
            )
        return parametro_promocao.strip().replace(",", ".")

    if tipo_promocao == TipoPromocao.PRECO_PROMOCIONAL:
        preco_promo = extrair_preco_promocional_centavos(
            parametro_promocao, preco_unitario_centavos
        )
        return str(preco_promo)

    if tipo_promocao == TipoPromocao.LEVE_X_PAGUE_Y:
        leve_x, pague_y = extrair_leve_x_pague_y(parametro_promocao)
        return f"{leve_x}:{pague_y}"

    raise ErroParametroPromocao(f"Tipo de promocao nao suportado: {tipo_promocao}")


@dataclass(frozen=True, slots=True)
class ResultadoCalculoItem:
    """Resultado imutavel do calculo financeiro de um item de compra."""

    subtotal_centavos: int
    economia_centavos: int
    total_bruto_centavos: int = -1

    def __post_init__(self) -> None:
        """Valida consistencia monetaria e calcula o total bruto se omitido."""
        subtotal = validar_inteiro_estrito(
            self.subtotal_centavos, "subtotal_centavos"
        )
        economia = validar_inteiro_estrito(
            self.economia_centavos, "economia_centavos"
        )

        if subtotal < 0:
            raise ErroValidacaoItem(
                "O subtotal em centavos nao pode ser negativo."
            )
        if economia < 0:
            raise ErroValidacaoItem(
                "A economia em centavos nao pode ser negativa."
            )

        bruto_esperado = subtotal + economia
        if self.total_bruto_centavos == -1:
            object.__setattr__(self, "total_bruto_centavos", bruto_esperado)
        else:
            bruto = validar_inteiro_estrito(
                self.total_bruto_centavos, "total_bruto_centavos"
            )
            if bruto != bruto_esperado:
                raise ErroValidacaoItem(
                    "Inconsistencia contábil: total_bruto_centavos deve ser igual a "
                    "subtotal_centavos + economia_centavos."
                )


@dataclass(frozen=True, slots=True)
class ItemCompra:
    """Representacao imutavel e validada de um item registrado em uma sessao."""

    nome: str
    preco_unitario_centavos: int
    quantidade: int
    tipo_promocao: TipoPromocao = TipoPromocao.NENHUMA
    parametro_promocao: str | None = None
    subtotal_centavos: int = 0
    economia_centavos: int = 0
    id: int | None = None
    sessao_id: int | None = None
    unidade: TipoUnidadeItem = TipoUnidadeItem.UNIDADE
    peso_gramas: int | None = None
    categoria: CategoriaItem = CategoriaItem.OUTROS

    def __post_init__(self) -> None:
        """Executa validacao rigorosa de todos os campos do item."""
        if not isinstance(self.nome, str) or not self.nome.strip():
            raise ErroValidacaoItem("O nome do item nao pode ser vazio.")
        object.__setattr__(self, "nome", self.nome.strip())

        preco = validar_inteiro_estrito(
            self.preco_unitario_centavos, "preco_unitario_centavos"
        )
        if preco < 0:
            raise ErroValidacaoItem(
                "O preco unitario em centavos nao pode ser negativo."
            )

        qtd = validar_inteiro_estrito(self.quantidade, "quantidade")
        if qtd <= 0:
            raise ErroValidacaoItem(
                "A quantidade do item deve ser maior que zero."
            )

        unidade_normalizada = converter_tipo_unidade(self.unidade)
        object.__setattr__(self, "unidade", unidade_normalizada)

        tipo_normalizado = converter_tipo_promocao(self.tipo_promocao)
        object.__setattr__(self, "tipo_promocao", tipo_normalizado)

        if unidade_normalizada == TipoUnidadeItem.UNIDADE:
            if self.peso_gramas is not None:
                raise ErroValidacaoItem(
                    "Itens por unidade (UN) nao devem possuir peso_gramas."
                )
        else:
            if qtd != 1:
                raise ErroValidacaoItem(
                    "Itens vendidos por peso (KG) devem ter quantidade igual a 1."
                )
            peso_validado = validar_inteiro_estrito(
                self.peso_gramas, "peso_gramas"
            )
            if peso_validado <= 0:
                raise ErroValidacaoItem(
                    "O peso_gramas do item por peso (KG) deve ser maior que zero."
                )
            if tipo_normalizado == TipoPromocao.LEVE_X_PAGUE_Y:
                raise ErroParametroPromocao(
                    "A promocao Leve X Pague Y nao se aplica a itens vendidos por peso."
                )

        parametro_normalizado = normalizar_parametro_promocao(
            tipo_promocao=tipo_normalizado,
            parametro_promocao=self.parametro_promocao,
            preco_unitario_centavos=preco,
        )
        object.__setattr__(self, "parametro_promocao", parametro_normalizado)

        subtotal = validar_inteiro_estrito(
            self.subtotal_centavos, "subtotal_centavos"
        )
        economia = validar_inteiro_estrito(
            self.economia_centavos, "economia_centavos"
        )
        if subtotal < 0:
            raise ErroValidacaoItem(
                "O subtotal em centavos nao pode ser negativo."
            )
        if economia < 0:
            raise ErroValidacaoItem(
                "A economia em centavos nao pode ser negativa."
            )

        if (
            subtotal == 0
            and economia == 0
            and tipo_normalizado == TipoPromocao.NENHUMA
            and preco > 0
        ):
            if unidade_normalizada == TipoUnidadeItem.QUILOGRAMA and (
                self.peso_gramas is not None
            ):
                subtotal_auto = int(
                    (
                        (Decimal(preco) * Decimal(self.peso_gramas))
                        / Decimal("1000")
                    ).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
                )
                object.__setattr__(self, "subtotal_centavos", subtotal_auto)
            else:
                object.__setattr__(self, "subtotal_centavos", preco * qtd)

        if self.id is not None:
            id_validado = validar_inteiro_estrito(self.id, "id")
            if id_validado <= 0:
                raise ErroValidacaoItem("O id do item deve ser maior que zero.")

        if self.sessao_id is not None:
            sessao_validada = validar_inteiro_estrito(
                self.sessao_id, "sessao_id"
            )
            if sessao_validada <= 0:
                raise ErroValidacaoItem(
                    "O sessao_id do item deve ser maior que zero."
                )

        categoria_normalizada = converter_categoria_item(self.categoria)
        object.__setattr__(self, "categoria", categoria_normalizada)


@dataclass(frozen=True, slots=True)
class SugestaoProduto:
    """Resumo historico de um produto comprado para autocomplete e comparacao."""

    nome: str
    ultimo_preco_centavos: int
    menor_preco_centavos: int
    ultima_data_iso: str
    vezes_comprado: int
    categoria: CategoriaItem = CategoriaItem.OUTROS

    def __post_init__(self) -> None:
        """Valida integridade dos dados historicos da sugestao."""
        if not isinstance(self.nome, str) or not self.nome.strip():
            raise ErroValidacaoItem("O nome da sugestao nao pode ser vazio.")
        object.__setattr__(self, "nome", self.nome.strip())

        ultimo = validar_inteiro_estrito(
            self.ultimo_preco_centavos, "ultimo_preco_centavos"
        )
        menor = validar_inteiro_estrito(
            self.menor_preco_centavos, "menor_preco_centavos"
        )
        if ultimo < 0 or menor < 0:
            raise ErroValidacaoItem(
                "Os precos da sugestao nao podem ser negativos."
            )

        if not isinstance(self.ultima_data_iso, str) or not self.ultima_data_iso.strip():
            raise ErroValidacaoItem(
                "ultima_data_iso deve ser uma string ISO-8601 valida."
            )
        try:
            datetime.fromisoformat(self.ultima_data_iso.strip())
        except ValueError as erro:
            raise ErroValidacaoItem(
                f"Data ISO-8601 invalida na sugestao: '{self.ultima_data_iso}'."
            ) from erro
        object.__setattr__(self, "ultima_data_iso", self.ultima_data_iso.strip())

        vezes = validar_inteiro_estrito(self.vezes_comprado, "vezes_comprado")
        if vezes <= 0:
            raise ErroValidacaoItem(
                "vezes_comprado deve ser maior que zero."
            )

        categoria_normalizada = converter_categoria_item(self.categoria)
        object.__setattr__(self, "categoria", categoria_normalizada)


@dataclass(frozen=True, slots=True)
class RegistroPrecoProduto:
    """Registro cronologico individual de preco pago por um produto em compra salva."""

    nome: str
    preco_unitario_centavos: int
    unidade: TipoUnidadeItem
    data_iso: str
    estabelecimento: str | None = None
    sessao_id: int | None = None

    def __post_init__(self) -> None:
        """Valida integridade dos campos do registro historico de preco."""
        if not isinstance(self.nome, str) or not self.nome.strip():
            raise ErroValidacaoItem(
                "O nome do produto no registro de preco nao pode ser vazio."
            )
        object.__setattr__(self, "nome", self.nome.strip())

        preco = validar_inteiro_estrito(
            self.preco_unitario_centavos, "preco_unitario_centavos"
        )
        if preco <= 0:
            raise ErroValidacaoItem(
                "O preco_unitario_centavos do registro deve ser maior que zero."
            )

        unidade_normalizada = converter_tipo_unidade(self.unidade)
        object.__setattr__(self, "unidade", unidade_normalizada)

        if not isinstance(self.data_iso, str) or not self.data_iso.strip():
            raise ErroValidacaoItem(
                "data_iso deve ser uma string ISO-8601 valida."
            )
        try:
            datetime.fromisoformat(self.data_iso.strip())
        except ValueError as erro:
            raise ErroValidacaoItem(
                f"Data ISO-8601 invalida no registro de preco: '{self.data_iso}'."
            ) from erro
        object.__setattr__(self, "data_iso", self.data_iso.strip())

        if self.estabelecimento is not None:
            if not isinstance(self.estabelecimento, str):
                raise ErroValidacaoItem(
                    "O estabelecimento do registro deve ser texto ou None."
                )
            estab_limpo = self.estabelecimento.strip()
            object.__setattr__(
                self,
                "estabelecimento",
                estab_limpo if estab_limpo else None,
            )

        if self.sessao_id is not None:
            sessao_validada = validar_inteiro_estrito(
                self.sessao_id, "sessao_id"
            )
            if sessao_validada <= 0:
                raise ErroValidacaoItem(
                    "O sessao_id do registro deve ser maior que zero."
                )


__all__ = [
    "CategoriaItem",
    "ErroParametroPromocao",
    "ErroValidacaoDominio",
    "ErroValidacaoItem",
    "ItemCompra",
    "RegistroPrecoProduto",
    "ResultadoCalculoItem",
    "SugestaoProduto",
    "TipoPromocao",
    "TipoUnidadeItem",
    "converter_categoria_item",
    "converter_tipo_promocao",
    "converter_tipo_unidade",
    "extrair_leve_x_pague_y",
    "extrair_percentual_promocao",
    "extrair_preco_promocional_centavos",
    "normalizar_parametro_promocao",
    "validar_inteiro_estrito",
]
