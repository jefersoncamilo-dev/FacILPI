"""#439 (DECISOES_PO 18/12, transferência hospitalar): pausa durante a internação.

Residente internado é o que tem ausência ``hospitalizacao`` em andamento
(``ausencias``, 008): ela começa quando a equipe registra a ida ao hospital e
termina no retorno (``POST /ausencias/{id}/encerrar``). A situação cadastral do
residente não muda (continua "Ativo"): a internação é derivada da ausência,
sem segunda fonte de verdade.

Dose prevista ou cuidado programado cujo horário cai dentro de uma internação
fica **pausado**: não vira alerta "sem registro", não aparece como pendência no
Meu Plantão, na agenda nem na passagem, e não entra no percentual do portal.
Nada é cancelado nem apagado: a dose segue ``prevista``, o histórico das doses
já registradas fica intacto e o registro continua possível. No retorno, o que é
previsto depois volta a valer; o que caiu dentro da internação continua pausado.
Saída temporária (``saida_temporaria``) não pausa.
"""

from __future__ import annotations

from sqlalchemy import exists, or_

from ..infrastructure import models as m

HOSPITALIZACAO = "hospitalizacao"


def em_internacao(modelo):
    """Expressão SQL: o ``previsto_em`` da linha cai numa internação do residente.

    Serve para ``DosePrevista`` e ``OcorrenciaCuidado`` (``ilpi_id``,
    ``residente_id`` e ``previsto_em``). Use ``~em_internacao(...)`` para
    excluir os pausados.
    """
    return exists().where(
        m.Ausencia.instituicao_id == modelo.ilpi_id,
        m.Ausencia.residente_id == modelo.residente_id,
        m.Ausencia.tipo == HOSPITALIZACAO,
        m.Ausencia.data_inicio <= modelo.previsto_em,
        or_(m.Ausencia.data_fim.is_(None), m.Ausencia.data_fim > modelo.previsto_em),
    )
