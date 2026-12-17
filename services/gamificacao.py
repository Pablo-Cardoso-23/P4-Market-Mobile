"""Motor de gamificacao, avaliacao de orcamento e metricas analiticas do P4 Market."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from enum import StrEnum
from typing import Final

from core.config import (
    LIMIAR_ALERTA_ORCAMENTO,
    LIMIAR_LIMITE_ORCAMENTO,
    ROXO_NEON,
    STATUS_ALERTA,
    STATUS_ECONOMIA,
    STATUS_LIMITE,
)
from models.item import ErroValidacaoDominio
from models.sessao import SessaoCompra
from services.calculadora import formatar_brl

_ZERO: Final[Decimal] = Decimal("0")
_UM: Final[Decimal] = Decimal("1")
_CEM: Final[Decimal] = Decimal("100")
_LIMIAR_ECONOMIA_DESTAQUE: Final[Decimal] = Decimal("0.85")
_DUAS_CASAS: Final[Decimal] = Decimal("0.01")
_QUATRO_CASAS: Final[Decimal] = Decimal("0.0001")
_UNIDADE_INTEIRA: Final[Decimal] = Decimal("1")


class ErroGamificacao(ErroValidacaoDominio):
    """Excecao lancada quando entradas invalidas sao fornecidas ao motor de gamificacao."""


class NivelAlertaOrcamento(StrEnum):
    """Niveis de consumo do orcamento durante uma compra em andamento."""

    SEM_LIMITE = "SEM_LIMITE"
    SEGURO = "SEGURO"
    ATENCAO = "ATENCAO"
    ATINGIDO = "ATINGIDO"
    EXCEDIDO = "EXCEDIDO"


class CategoriaFeedback(StrEnum):
    """Categorias de feedback motivacional apos a finalizacao de uma compra."""

    ECONOMIA_DESTAQUE = "ECONOMIA_DESTAQUE"
    DENTRO_DA_META = "DENTRO_DA_META"
    ACIMA_DO_LIMITE = "ACIMA_DO_LIMITE"
    SEM_LIMITE_DEFINIDO = "SEM_LIMITE_DEFINIDO"


@dataclass(frozen=True, slots=True)
class StatusOrcamento:
    """Estado atual do orcamento da sessao ativa para exibicao na interface."""

    nivel: NivelAlertaOrcamento
    percentual_consumido: Decimal | None
    progresso_barra: Decimal
    valor_restante_centavos: int | None
    valor_excedente_centavos: int
    mensagem_curta: str
    cor_hex: str


@dataclass(frozen=True, slots=True)
class FeedbackGamificacao:
    """Mensagem motivacional estruturada e desacoplada de componentes visuais."""

    categoria: CategoriaFeedback
    titulo: str
    mensagem: str
    selo: str
    icone_chave: str
    cor_hex: str


@dataclass(frozen=True, slots=True)
class MetricasDashboard:
    """Indicadores agregados do historico de compras salvas."""

    total_compras_salvas: int
    total_gasto_centavos: int
    total_economizado_centavos: int
    ticket_medio_centavos: int
    taxa_adesao_orcamento: Decimal | None
    ultima_compra: SessaoCompra | None


def _validar_centavos_nao_negativos(valor: object, nome_campo: str) -> int:
    """Garante inteiro puro (rejeitando bool e float) maior ou igual a zero."""
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise ErroGamificacao(
            f"O campo '{nome_campo}' deve ser um inteiro em centavos."
        )
    if valor < 0:
        raise ErroGamificacao(
            f"O campo '{nome_campo}' nao pode ser negativo."
        )
    return valor


def formatar_percentual_pt_br(percentual: Decimal) -> str:
    """Formata um percentual Decimal com virgula decimal no padrao PT-BR.

    Args:
        percentual: Valor percentual em Decimal.

    Returns:
        Texto formatado com duas casas decimais, virgula e simbolo '%'.
    """
    valor_arredondado = percentual.quantize(_DUAS_CASAS, rounding=ROUND_HALF_UP)
    return f"{str(valor_arredondado).replace('.', ',')}%"


def avaliar_orcamento_atual(
    total_gasto_centavos: int,
    limite_centavos: int | None,
    limiar_alerta: Decimal = LIMIAR_ALERTA_ORCAMENTO,
) -> StatusOrcamento:
    """Classifica o consumo atual do orcamento sem bloquear o registro da compra.

    Utiliza os limiares e a paleta definidos em core/config.py e realiza
    comparacoes exatas com Decimal para preservar precisao nas fronteiras.

    Args:
        total_gasto_centavos: Valor acumulado gasto na sessao ativa em centavos.
        limite_centavos: Limite de orcamento configurado em centavos, ou None.
        limiar_alerta: Limiar em Decimal (ex.: Decimal('0.80')) a partir do qual
            o orcamento entra em zona de atencao.

    Returns:
        Instancia imutavel de StatusOrcamento.
    """
    if isinstance(limiar_alerta, bool) or not isinstance(limiar_alerta, Decimal):
        raise ErroGamificacao(
            "O parametro 'limiar_alerta' deve ser um Decimal."
        )
    if limiar_alerta <= _ZERO or limiar_alerta >= LIMIAR_LIMITE_ORCAMENTO:
        raise ErroGamificacao(
            "O parametro 'limiar_alerta' deve estar entre 0 e 1 (exclusivos)."
        )

    gasto = _validar_centavos_nao_negativos(
        total_gasto_centavos, "total_gasto_centavos"
    )

    if limite_centavos is None:
        return StatusOrcamento(
            nivel=NivelAlertaOrcamento.SEM_LIMITE,
            percentual_consumido=None,
            progresso_barra=_ZERO.quantize(_QUATRO_CASAS, rounding=ROUND_HALF_UP),
            valor_restante_centavos=None,
            valor_excedente_centavos=0,
            mensagem_curta=(
                f"Sem limite definido. Total atual: {formatar_brl(gasto)}."
            ),
            cor_hex=ROXO_NEON,
        )

    limite = _validar_centavos_nao_negativos(limite_centavos, "limite_centavos")

    if limite == 0:
        if gasto == 0:
            return StatusOrcamento(
                nivel=NivelAlertaOrcamento.ATINGIDO,
                percentual_consumido=_CEM.quantize(
                    _DUAS_CASAS, rounding=ROUND_HALF_UP
                ),
                progresso_barra=_UM.quantize(_QUATRO_CASAS, rounding=ROUND_HALF_UP),
                valor_restante_centavos=0,
                valor_excedente_centavos=0,
                mensagem_curta="Limite de R$ 0,00 atingido (100%).",
                cor_hex=STATUS_LIMITE,
            )
        return StatusOrcamento(
            nivel=NivelAlertaOrcamento.EXCEDIDO,
            percentual_consumido=None,
            progresso_barra=_UM.quantize(_QUATRO_CASAS, rounding=ROUND_HALF_UP),
            valor_restante_centavos=0,
            valor_excedente_centavos=gasto,
            mensagem_curta=f"Limite excedido em {formatar_brl(gasto)}.",
            cor_hex=STATUS_LIMITE,
        )

    razao_exata = Decimal(gasto) / Decimal(limite)
    percentual_consumido = (razao_exata * _CEM).quantize(
        _DUAS_CASAS, rounding=ROUND_HALF_UP
    )
    progresso_limitado = min(max(razao_exata, _ZERO), _UM).quantize(
        _QUATRO_CASAS, rounding=ROUND_HALF_UP
    )

    if razao_exata > LIMIAR_LIMITE_ORCAMENTO:
        excedente = gasto - limite
        return StatusOrcamento(
            nivel=NivelAlertaOrcamento.EXCEDIDO,
            percentual_consumido=percentual_consumido,
            progresso_barra=progresso_limitado,
            valor_restante_centavos=0,
            valor_excedente_centavos=excedente,
            mensagem_curta=(
                f"Orçamento excedido em {formatar_brl(excedente)} "
                f"({formatar_percentual_pt_br(percentual_consumido)})."
            ),
            cor_hex=STATUS_LIMITE,
        )

    if razao_exata == LIMIAR_LIMITE_ORCAMENTO:
        return StatusOrcamento(
            nivel=NivelAlertaOrcamento.ATINGIDO,
            percentual_consumido=percentual_consumido,
            progresso_barra=progresso_limitado,
            valor_restante_centavos=0,
            valor_excedente_centavos=0,
            mensagem_curta=(
                f"Limite de {formatar_brl(limite)} atingido (100%)."
            ),
            cor_hex=STATUS_LIMITE,
        )

    restante = limite - gasto
    if razao_exata >= limiar_alerta:
        return StatusOrcamento(
            nivel=NivelAlertaOrcamento.ATENCAO,
            percentual_consumido=percentual_consumido,
            progresso_barra=progresso_limitado,
            valor_restante_centavos=restante,
            valor_excedente_centavos=0,
            mensagem_curta=(
                f"Atenção: {formatar_percentual_pt_br(percentual_consumido)} do limite usado. "
                f"Restam {formatar_brl(restante)}."
            ),
            cor_hex=STATUS_ALERTA,
        )

    return StatusOrcamento(
        nivel=NivelAlertaOrcamento.SEGURO,
        percentual_consumido=percentual_consumido,
        progresso_barra=progresso_limitado,
        valor_restante_centavos=restante,
        valor_excedente_centavos=0,
        mensagem_curta=(
            f"Orçamento seguro ({formatar_percentual_pt_br(percentual_consumido)}). "
            f"Restam {formatar_brl(restante)}."
        ),
        cor_hex=STATUS_ECONOMIA,
    )


def gerar_feedback_compra(
    sessao: SessaoCompra,
    media_gasto_anterior_centavos: int | None = None,
) -> FeedbackGamificacao:
    """Gera feedback motivacional personalizado com base no desempenho da compra.

    Args:
        sessao: Sessao de compra avaliada.
        media_gasto_anterior_centavos: Ticket medio historico opcional em centavos
            para comparacao quando a sessao nao possui limite definido.

    Returns:
        Instancia imutavel de FeedbackGamificacao pronta para a camada de UI.
    """
    if not isinstance(sessao, SessaoCompra):
        raise ErroGamificacao(
            "O parametro 'sessao' deve ser uma instancia de SessaoCompra."
        )

    media_anterior: int | None = None
    if media_gasto_anterior_centavos is not None:
        media_anterior = _validar_centavos_nao_negativos(
            media_gasto_anterior_centavos, "media_gasto_anterior_centavos"
        )

    gasto = sessao.total_gasto_centavos
    economizado_promocoes = sessao.total_economizado_centavos
    limite = sessao.limite_centavos

    if limite is None:
        partes_msg: list[str] = [
            f"Compra finalizada com total de {formatar_brl(gasto)}."
        ]
        if economizado_promocoes > 0:
            partes_msg.append(
                f"Voce economizou {formatar_brl(economizado_promocoes)} com promocoes."
            )

        if media_anterior is not None:
            if gasto < media_anterior:
                diferenca = media_anterior - gasto
                partes_msg.append(
                    f"Voce gastou {formatar_brl(diferenca)} a menos que sua "
                    f"media anterior de {formatar_brl(media_anterior)}."
                )
            elif gasto > media_anterior:
                diferenca = gasto - media_anterior
                partes_msg.append(
                    f"O total ficou {formatar_brl(diferenca)} acima da sua "
                    f"media anterior de {formatar_brl(media_anterior)}."
                )
            else:
                partes_msg.append(
                    f"O total manteve exatamente sua media anterior de "
                    f"{formatar_brl(media_anterior)}."
                )
        else:
            partes_msg.append(
                "Defina um limite na proxima compra para acompanhar sua meta em tempo real."
            )

        return FeedbackGamificacao(
            categoria=CategoriaFeedback.SEM_LIMITE_DEFINIDO,
            titulo="Resumo da compra registrado",
            mensagem=" ".join(partes_msg),
            selo="Compra Registrada",
            icone_chave="insights",
            cor_hex=ROXO_NEON,
        )

    if gasto > limite:
        excedente = gasto - limite
        partes_excedido: list[str] = [
            f"O total de {formatar_brl(gasto)} ultrapassou o limite de "
            f"{formatar_brl(limite)} em {formatar_brl(excedente)}."
        ]
        if economizado_promocoes > 0:
            partes_excedido.append(
                f"As promocoes amortizaram {formatar_brl(economizado_promocoes)} "
                "no valor final."
            )
        else:
            partes_excedido.append(
                "Aproveitar itens em promocao pode ajudar a reduzir o impacto na proxima visita."
            )

        return FeedbackGamificacao(
            categoria=CategoriaFeedback.ACIMA_DO_LIMITE,
            titulo="Orcamento ultrapassado",
            mensagem=" ".join(partes_excedido),
            selo="Atencao ao Orcamento",
            icone_chave="trending_up",
            cor_hex=STATUS_LIMITE,
        )

    if limite == 0:
        razao_exata = _UM
    else:
        razao_exata = Decimal(gasto) / Decimal(limite)

    folga_orcamento = limite - gasto

    if razao_exata < _LIMIAR_ECONOMIA_DESTAQUE:
        partes_destaque: list[str] = [
            f"Excelente controle: voce gastou {formatar_brl(gasto)} e poupou "
            f"{formatar_brl(folga_orcamento)} abaixo do limite de {formatar_brl(limite)}."
        ]
        if economizado_promocoes > 0:
            partes_destaque.append(
                f"Alem disso, as promocoes geraram {formatar_brl(economizado_promocoes)} "
                "em descontos diretos."
            )

        return FeedbackGamificacao(
            categoria=CategoriaFeedback.ECONOMIA_DESTAQUE,
            titulo="Economia de destaque",
            mensagem=" ".join(partes_destaque),
            selo="Mestre da Economia",
            icone_chave="trophy",
            cor_hex=STATUS_ECONOMIA,
        )

    partes_meta: list[str] = [
        f"Meta cumprida com gasto de {formatar_brl(gasto)} dentro do limite de "
        f"{formatar_brl(limite)}."
    ]
    if folga_orcamento > 0:
        partes_meta.append(
            f"Ainda sobraram {formatar_brl(folga_orcamento)} no seu orcamento."
        )
    if economizado_promocoes > 0:
        partes_meta.append(
            f"Voce garantiu {formatar_brl(economizado_promocoes)} de economia em promocoes."
        )

    return FeedbackGamificacao(
        categoria=CategoriaFeedback.DENTRO_DA_META,
        titulo="Dentro da meta de orcamento",
        mensagem=" ".join(partes_meta),
        selo="Orcamento Controlado",
        icone_chave="verified",
        cor_hex=ROXO_NEON,
    )


def calcular_metricas_dashboard(
    sessoes_salvas: list[SessaoCompra],
) -> MetricasDashboard:
    """Calcula metricas agregadas a partir do historico de compras salvas.

    Trata lista vazia e sessoes sem limite definido sem divisoes por zero ou
    uso de ponto flutuante.

    Args:
        sessoes_salvas: Lista de sessoes de compra salvas no historico.

    Returns:
        Instancia imutavel de MetricasDashboard.
    """
    if not isinstance(sessoes_salvas, list):
        raise ErroGamificacao(
            "O parametro 'sessoes_salvas' deve ser uma lista de SessaoCompra."
        )

    for sessao in sessoes_salvas:
        if not isinstance(sessao, SessaoCompra):
            raise ErroGamificacao(
                "Todos os elementos de 'sessoes_salvas' devem ser instancias de SessaoCompra."
            )

    total_compras = len(sessoes_salvas)
    if total_compras == 0:
        return MetricasDashboard(
            total_compras_salvas=0,
            total_gasto_centavos=0,
            total_economizado_centavos=0,
            ticket_medio_centavos=0,
            taxa_adesao_orcamento=None,
            ultima_compra=None,
        )

    total_gasto = sum(s.total_gasto_centavos for s in sessoes_salvas)
    total_economizado = sum(s.total_economizado_centavos for s in sessoes_salvas)

    ticket_medio_dec = (
        Decimal(total_gasto) / Decimal(total_compras)
    ).quantize(_UNIDADE_INTEIRA, rounding=ROUND_HALF_UP)
    ticket_medio = int(ticket_medio_dec)

    sessoes_com_limite = [
        s for s in sessoes_salvas if s.limite_centavos is not None
    ]
    taxa_adesao: Decimal | None = None
    if sessoes_com_limite:
        dentro_do_limite = sum(
            1
            for s in sessoes_com_limite
            if s.limite_centavos is not None
            and s.total_gasto_centavos <= s.limite_centavos
        )
        taxa_adesao = (
            (Decimal(dentro_do_limite) * _CEM) / Decimal(len(sessoes_com_limite))
        ).quantize(_DUAS_CASAS, rounding=ROUND_HALF_UP)

    ultima_compra = max(
        sessoes_salvas,
        key=lambda s: (s.data_fim or s.data_inicio, s.id or 0),
    )

    return MetricasDashboard(
        total_compras_salvas=total_compras,
        total_gasto_centavos=total_gasto,
        total_economizado_centavos=total_economizado,
        ticket_medio_centavos=ticket_medio,
        taxa_adesao_orcamento=taxa_adesao,
        ultima_compra=ultima_compra,
    )


__all__ = [
    "CategoriaFeedback",
    "ErroGamificacao",
    "FeedbackGamificacao",
    "MetricasDashboard",
    "NivelAlertaOrcamento",
    "StatusOrcamento",
    "avaliar_orcamento_atual",
    "calcular_metricas_dashboard",
    "formatar_percentual_pt_br",
    "gerar_feedback_compra",
]
