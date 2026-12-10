"""Testes unitarios para o motor de calculo financeiro e conversoes monetarias."""

from __future__ import annotations

from decimal import Decimal

import pytest

from models.item import ErroValidacaoItem, ItemCompra, ResultadoCalculoItem, TipoPromocao
from services.calculadora import (
    PrecoInvalidoError,
    PromocaoInvalidaError,
    QuantidadeInvalidaError,
    ValorMonetarioInvalidoError,
    calcular_item,
    centavos_para_reais,
    formatar_brl,
    reais_para_centavos,
)


class TestConversoesMonetarias:
    """Testa funcoes puras de conversao e proibicao estrita de float."""

    @pytest.mark.parametrize(
        ("entrada", "centavos_esperados"),
        [
            (Decimal("0"), 0),
            (Decimal("0.01"), 1),
            (Decimal("19.90"), 1990),
            (Decimal("1234.56"), 123456),
            ("25.50", 2550),
            ("25,50", 2550),
            ("R$ 1.234,56", 123456),
            (10, 1000),
            (0, 0),
        ],
    )
    def test_reais_para_centavos_entradas_validas(
        self,
        entrada: Decimal | str | int,
        centavos_esperados: int,
    ) -> None:
        """Converte valores validos em Decimal, str e int para centavos."""
        assert reais_para_centavos(entrada) == centavos_esperados

    @pytest.mark.parametrize(
        ("entrada_dizima", "centavos_esperados"),
        [
            (Decimal("10.995"), 1100),
            (Decimal("10.994"), 1099),
            (Decimal("0.005"), 1),
            (Decimal("0.004"), 0),
            (Decimal("1") / Decimal("3"), 33),
            (Decimal("2") / Decimal("3"), 67),
        ],
    )
    def test_reais_para_centavos_arredondamento_half_up(
        self,
        entrada_dizima: Decimal,
        centavos_esperados: int,
    ) -> None:
        """Aplica ROUND_HALF_UP em dizimas periodicas e meios centavos."""
        assert reais_para_centavos(entrada_dizima) == centavos_esperados

    @pytest.mark.parametrize(
        "entrada_invalida",
        [
            19.90,
            0.0,
            True,
            False,
            Decimal("-0.01"),
            Decimal("NaN"),
            Decimal("Infinity"),
            "-10.00",
            "",
            "   ",
            "R$ ",
            "abc",
            "12,34,56",
            "12.34,56",
        ],
    )
    def test_reais_para_centavos_rejeita_entradas_invalidas_e_float(
        self,
        entrada_invalida: object,
    ) -> None:
        """Rejeita float, bool, negativos, NaN, infinito e strings malformadas."""
        with pytest.raises(ValorMonetarioInvalidoError):
            reais_para_centavos(entrada_invalida)  # type: ignore[arg-type]

    def test_centavos_para_reais_precisao_decimal(self) -> None:
        """Converte centavos inteiros para Decimal com duas casas decimais."""
        resultado = centavos_para_reais(1990)
        assert isinstance(resultado, Decimal)
        assert resultado == Decimal("19.90")
        assert centavos_para_reais(0) == Decimal("0.00")
        assert centavos_para_reais(5) == Decimal("0.05")

    @pytest.mark.parametrize("invalido", [-1, -500, 10.0, True, "100", Decimal("100")])
    def test_centavos_para_reais_rejeita_tipos_invalidos_e_negativos(
        self,
        invalido: object,
    ) -> None:
        """Rejeita centavos negativos, float, bool, str e Decimal."""
        with pytest.raises(ValorMonetarioInvalidoError):
            centavos_para_reais(invalido)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("valor", "texto_esperado"),
        [
            (0, "R$ 0,00"),
            (7, "R$ 0,07"),
            (1990, "R$ 19,90"),
            (100000, "R$ 1.000,00"),
            (123456789, "R$ 1.234.567,89"),
            (Decimal("0"), "R$ 0,00"),
            (Decimal("1234.56"), "R$ 1.234,56"),
            (Decimal("19.995"), "R$ 20,00"),
        ],
    )
    def test_formatar_brl_valores_validos(
        self,
        valor: int | Decimal,
        texto_esperado: str,
    ) -> None:
        """Formata centavos inteiros e Reais em Decimal no padrao BRL."""
        assert formatar_brl(valor) == texto_esperado

    @pytest.mark.parametrize("invalido", [19.90, True, -1, Decimal("-1.00"), "19,90"])
    def test_formatar_brl_rejeita_invalidos(self, invalido: object) -> None:
        """Rejeita float, bool, strings e valores negativos em formatar_brl."""
        with pytest.raises(ValorMonetarioInvalidoError):
            formatar_brl(invalido)  # type: ignore[arg-type]


class TestCalculoItemPromocoes:
    """Testa todas as modalidades de calculo de itens e promocoes."""

    def test_calculo_padrao_sem_promocao(self) -> None:
        """Calcula subtotal = preco * quantidade e economia = 0 em NENHUMA."""
        resultado = calcular_item(
            preco_unitario_centavos=850,
            quantidade=3,
            tipo_promocao=TipoPromocao.NENHUMA,
        )
        assert resultado == ResultadoCalculoItem(
            subtotal_centavos=2550,
            economia_centavos=0,
            total_bruto_centavos=2550,
        )

    def test_calculo_padrao_preco_zero(self) -> None:
        """Permite preco unitario zero (amostra/brinde) com quantidade positiva."""
        resultado = calcular_item(preco_unitario_centavos=0, quantidade=2)
        assert resultado.subtotal_centavos == 0
        assert resultado.economia_centavos == 0
        assert resultado.total_bruto_centavos == 0

    def test_desconto_percentual_exato_e_virgula(self) -> None:
        """Aplica desconto percentual sobre o valor bruto aceitando ponto ou virgula."""
        resultado_ponto = calcular_item(
            preco_unitario_centavos=2000,
            quantidade=2,
            tipo_promocao=TipoPromocao.DESCONTO_PERCENTUAL,
            parametro_promocao="15",
        )
        assert resultado_ponto.total_bruto_centavos == 4000
        assert resultado_ponto.economia_centavos == 600
        assert resultado_ponto.subtotal_centavos == 3400

        resultado_virgula = calcular_item(
            preco_unitario_centavos=1000,
            quantidade=1,
            tipo_promocao=TipoPromocao.DESCONTO_PERCENTUAL,
            parametro_promocao="12,5",
        )
        assert resultado_virgula.economia_centavos == 125
        assert resultado_virgula.subtotal_centavos == 875

    def test_desconto_percentual_total_100_por_cento(self) -> None:
        """Permite desconto de 100% resultando em subtotal zero."""
        resultado = calcular_item(
            preco_unitario_centavos=1590,
            quantidade=2,
            tipo_promocao=TipoPromocao.DESCONTO_PERCENTUAL,
            parametro_promocao="100",
        )
        assert resultado.subtotal_centavos == 0
        assert resultado.economia_centavos == 3180
        assert resultado.total_bruto_centavos == 3180

    @pytest.mark.parametrize(
        ("preco", "qtd", "percentual", "subtotal_esp", "economia_esp"),
        [
            # 1000 * 33.3333% = 333.333 -> economia 333, subtotal 667
            (1000, 1, "33.3333", 667, 333),
            # 1000 * 66.6667% = 666.667 -> economia 667, subtotal 333
            (1000, 1, "66.6667", 333, 667),
            # 333 * 3 = 999; 999 * 33.333333% = 332.999999667 -> economia 333, subtotal 666
            (333, 3, "33.333333", 666, 333),
            # 199 * 15% = 29.85 -> economia 30 (ROUND_HALF_UP), subtotal 169
            (199, 1, "15", 169, 30),
            # Empate .5: 105 * 10% = 10.5 -> economia 11 (ROUND_HALF_UP), subtotal 94
            (105, 1, "10", 94, 11),
        ],
    )
    def test_desconto_percentual_arredondamento_dizimas_e_meio_centavo(
        self,
        preco: int,
        qtd: int,
        percentual: str,
        subtotal_esp: int,
        economia_esp: int,
    ) -> None:
        """Garante ROUND_HALF_UP e invariante subtotal + economia == bruto em dizimas."""
        resultado = calcular_item(
            preco_unitario_centavos=preco,
            quantidade=qtd,
            tipo_promocao=TipoPromocao.DESCONTO_PERCENTUAL,
            parametro_promocao=percentual,
        )
        assert resultado.subtotal_centavos == subtotal_esp
        assert resultado.economia_centavos == economia_esp
        assert (
            resultado.subtotal_centavos + resultado.economia_centavos
            == resultado.total_bruto_centavos
        )

    def test_preco_promocional_valido(self) -> None:
        """Calcula subtotal usando preco promocional unitario e economia pela diferenca."""
        resultado = calcular_item(
            preco_unitario_centavos=1090,
            quantidade=4,
            tipo_promocao=TipoPromocao.PRECO_PROMOCIONAL,
            parametro_promocao="849",
        )
        assert resultado.total_bruto_centavos == 4360
        assert resultado.subtotal_centavos == 3396
        assert resultado.economia_centavos == 964

    def test_leve_x_pague_y_grupo_exato(self) -> None:
        """Aplica desconto integral em grupos exatos no Leve 3 Pague 2."""
        resultado = calcular_item(
            preco_unitario_centavos=500,
            quantidade=3,
            tipo_promocao=TipoPromocao.LEVE_X_PAGUE_Y,
            parametro_promocao="3:2",
        )
        assert resultado.total_bruto_centavos == 1500
        assert resultado.subtotal_centavos == 1000
        assert resultado.economia_centavos == 500

    def test_leve_x_pague_y_com_resto_de_divisao_5_unidades_em_3_por_2(self) -> None:
        """Cobra grupos completos com desconto e unidades excedentes pelo preco cheio.

        Cenario: 5 unidades de R$ 5,00 (500 centavos) em 'Leve 3 Pague 2'.
        1 grupo completo (paga 2) + 2 unidades excedentes (paga 2) = 4 unidades pagas.
        Subtotal esperado: 2000 centavos; Economia esperada: 500 centavos.
        """
        resultado = calcular_item(
            preco_unitario_centavos=500,
            quantidade=5,
            tipo_promocao=TipoPromocao.LEVE_X_PAGUE_Y,
            parametro_promocao="3:2",
        )
        assert resultado.total_bruto_centavos == 2500
        assert resultado.subtotal_centavos == 2000
        assert resultado.economia_centavos == 500

    def test_leve_x_pague_y_multiplos_grupos_e_quantidade_abaixo_de_x(self) -> None:
        """Trata multiplos grupos com excedente e quantidade menor que X sem desconto."""
        multiplos = calcular_item(
            preco_unitario_centavos=650,
            quantidade=10,
            tipo_promocao=TipoPromocao.LEVE_X_PAGUE_Y,
            parametro_promocao="4:3",
        )
        # 10 // 4 = 2 grupos (paga 6) + 2 excedentes = 8 pagas * 650 = 5200
        assert multiplos.total_bruto_centavos == 6500
        assert multiplos.subtotal_centavos == 5200
        assert multiplos.economia_centavos == 1300

        abaixo = calcular_item(
            preco_unitario_centavos=500,
            quantidade=2,
            tipo_promocao=TipoPromocao.LEVE_X_PAGUE_Y,
            parametro_promocao="3:2",
        )
        assert abaixo.subtotal_centavos == 1000
        assert abaixo.economia_centavos == 0


class TestValidacoesEExcecoes:
    """Testa rejeicao rigorosa de entradas invalidas no motor e modelos."""

    @pytest.mark.parametrize("preco_invalido", [-1, -1000, 10.5, True, "500", None])
    def test_rejeita_precos_negativos_ou_nao_inteiros(
        self,
        preco_invalido: object,
    ) -> None:
        """Lanca PrecoInvalidoError para precos negativos, float, bool ou invalidos."""
        with pytest.raises(PrecoInvalidoError):
            calcular_item(
                preco_unitario_centavos=preco_invalido,  # type: ignore[arg-type]
                quantidade=1,
            )

    @pytest.mark.parametrize("qtd_invalida", [0, -1, -5, 1.5, True, False, "2", None])
    def test_rejeita_quantidades_menores_ou_iguais_a_zero(
        self,
        qtd_invalida: object,
    ) -> None:
        """Lanca QuantidadeInvalidaError para quantidade <= 0 ou tipos nao inteiros."""
        with pytest.raises(QuantidadeInvalidaError):
            calcular_item(
                preco_unitario_centavos=500,
                quantidade=qtd_invalida,  # type: ignore[arg-type]
            )

    @pytest.mark.parametrize(
        ("tipo", "parametro"),
        [
            (TipoPromocao.NENHUMA, "10"),
            (TipoPromocao.DESCONTO_PERCENTUAL, None),
            (TipoPromocao.DESCONTO_PERCENTUAL, ""),
            (TipoPromocao.DESCONTO_PERCENTUAL, "0"),
            (TipoPromocao.DESCONTO_PERCENTUAL, "-5"),
            (TipoPromocao.DESCONTO_PERCENTUAL, "100.01"),
            (TipoPromocao.DESCONTO_PERCENTUAL, "150"),
            (TipoPromocao.DESCONTO_PERCENTUAL, "abc"),
            (TipoPromocao.PRECO_PROMOCIONAL, None),
            (TipoPromocao.PRECO_PROMOCIONAL, ""),
            (TipoPromocao.PRECO_PROMOCIONAL, "0"),
            (TipoPromocao.PRECO_PROMOCIONAL, "-100"),
            (TipoPromocao.PRECO_PROMOCIONAL, "1000"),
            (TipoPromocao.PRECO_PROMOCIONAL, "1200"),
            (TipoPromocao.PRECO_PROMOCIONAL, "7.99"),
            (TipoPromocao.LEVE_X_PAGUE_Y, None),
            (TipoPromocao.LEVE_X_PAGUE_Y, ""),
            (TipoPromocao.LEVE_X_PAGUE_Y, "3:3"),
            (TipoPromocao.LEVE_X_PAGUE_Y, "2:3"),
            (TipoPromocao.LEVE_X_PAGUE_Y, "0:0"),
            (TipoPromocao.LEVE_X_PAGUE_Y, "3:0"),
            (TipoPromocao.LEVE_X_PAGUE_Y, "0:2"),
            (TipoPromocao.LEVE_X_PAGUE_Y, "-3:2"),
            (TipoPromocao.LEVE_X_PAGUE_Y, "3:-2"),
            (TipoPromocao.LEVE_X_PAGUE_Y, "3-2"),
            (TipoPromocao.LEVE_X_PAGUE_Y, "3:2:1"),
            (TipoPromocao.LEVE_X_PAGUE_Y, "x:y"),
            ("PROMO_INEXISTENTE", "10"),
        ],
    )
    def test_rejeita_parametros_de_promocao_invalidos(
        self,
        tipo: object,
        parametro: str | None,
    ) -> None:
        """Lanca PromocaoInvalidaError para configuracoes promocionais ilegais."""
        with pytest.raises(PromocaoInvalidaError):
            calcular_item(
                preco_unitario_centavos=1000,
                quantidade=3,
                tipo_promocao=tipo,  # type: ignore[arg-type]
                parametro_promocao=parametro,
            )

    @pytest.mark.parametrize("nome_invalido", ["", "   ", "\n\t"])
    def test_item_compra_rejeita_nomes_vazios(self, nome_invalido: str) -> None:
        """Garante que ItemCompra rejeite nomes vazios ou apenas espacos."""
        with pytest.raises(ErroValidacaoItem):
            ItemCompra(
                nome=nome_invalido,
                preco_unitario_centavos=500,
                quantidade=1,
            )
