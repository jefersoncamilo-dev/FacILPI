"""E3.4 (D27, D29, D48): mensagens de validação em português, sem "Value error",
regex, nome técnico de campo ou inglês."""
import asyncio
import re

import pytest
from pydantic import ValidationError

from src.application import schemas as s
from src.application.mensagens_validacao import HORARIO_INVALIDO, traduzir

from . import test_fase5a3b_sinais_vitais_rbac_tenant as h
from .test_c5_medicacao import MED, PRE, _post, _prescription, _setup, c5_db, clock  # noqa: F401
from .test_c5_medicacao_migration import c5_migration_db  # noqa: F401

TECNICO = re.compile(r"Value error|should|pattern|\^|Field required|Input should|nao |obrigatoria")


def _msgs(modelo, **dados):
    with pytest.raises(ValidationError) as erro:
        modelo(**dados)
    return [traduzir(e) for e in erro.value.errors()]


def test_horario_25h_diz_o_formato_sem_regex():
    msgs = _msgs(s.C5Ativacao, horarios=["25:00"], vigencia_inicio="2026-12-01T10:00:00Z")
    assert msgs == [HORARIO_INVALIDO]


def test_campo_obrigatorio_e_tipo_errado_em_portugues():
    msgs = _msgs(s.C5Ativacao, horarios=["08:00"], vigencia_inicio="ontem")
    assert msgs == ["Data e hora inválidas."]
    msgs = _msgs(s.C5Ativacao, horarios=["08:00"])
    assert msgs == ["Preencha os campos obrigatórios."]


def test_mensagem_propria_sem_prefixo_e_custom_error_intacto():
    assert traduzir({"type": "value_error", "msg": "Value error, Informe a dose"}) == "Informe a dose"
    assert traduzir({"type": "senha_invalida", "msg": "Senha deve conter número"}) == "Senha deve conter número"
    assert traduzir({"type": "greater_than", "msg": "Input should be greater than 0", "ctx": {"gt": 0}}) == "O valor deve ser maior que 0."


@pytest.mark.parametrize("frequencia", ["SOS", "8/8h", "de 12 em 12 horas"])
def test_p17_sos_e_intervalo_dizem_que_so_horarios_fixos(c5_db, clock, frequencia):
    async def scenario(client, db):
        _, _, resident, headers = await _setup(db)
        medicine = await _post(client, MED, headers, {"nome": "Paracetamol"})
        r = await client.post(PRE, headers=headers, json=_prescription(resident, medicine, frequencia=frequencia))
        assert r.status_code == 422, r.text
        msgs = [d["msg"] for d in r.json()["detail"]]
        # #434: SOS e intervalo passaram a ser tipos de posologia; o texto livre aponta para eles.
        assert len(msgs) == 1 and msgs[0].startswith("Para \"se necessário\" (SOS) ou \"a cada X horas\", escolha o tipo de posologia"), msgs
        assert not TECNICO.search(msgs[0])
    asyncio.run(h._with_client(c5_db, scenario))
