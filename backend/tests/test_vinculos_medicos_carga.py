"""Carga inicial explícita de vínculos médico-residente (decisão do PO, 12/12).

Simulação não grava; aplicar grava com auditoria em nome do operador;
rodar de novo não duplica; residente sem vínculo aparece no relatório (teste de
bloqueio do QA); quem não é Médico ou residente de outra ILPI vira erro.
"""
import asyncio
import json
from datetime import date

from sqlalchemy import select

from .test_379_matriz_permissoes import _ilpi_e_equipe, api_db  # noqa: F401 (fixture)
from .test_d2_rotina import _new_id
from .test_d3_admissao import _client
from src.infrastructure import models as m
from src.scripts import vinculos_medicos as carga


def test_carga_inicial_explicita_idempotente_e_auditada(api_db):
    async def operation(client, db):
        ilpi, equipe = await _ilpi_e_equipe(db)
        medico, gestor = equipe["medico"], equipe["ilpi_admin"]
        maria = m.Residente(id=_new_id(), instituicao_id=ilpi.id, nome="Maria Vinculada", situacao="Ativo",
                            data_nascimento=date(1940, 1, 1))
        rosa = m.Residente(id=_new_id(), instituicao_id=ilpi.id, nome="Rosa Prescrita", situacao="Ativo",
                           data_nascimento=date(1941, 1, 1))
        joana = m.Residente(id=_new_id(), instituicao_id=ilpi.id, nome="Joana Sem Vinculo", situacao="Ativo",
                            data_nascimento=date(1942, 1, 1))
        med = m.Medicamento(id=_new_id(), ilpi_id=ilpi.id, nome="Losartana 50 mg")
        db.add_all([maria, rosa, joana, med])
        await db.flush()
        # Prescrição ativa da Rosa feita pelo médico (antes do vínculo existir).
        db.add(m.Prescricao(id=_new_id(), ilpi_id=ilpi.id, residente_id=rosa.id, medicamento_id=med.id,
                            prescritor="Pessoa medico", dose="1", inicio=date(2026, 12, 1), situacao="ativa",
                            autor_id=medico.id))
        await db.commit()

        pares = [f"{medico.email}:{maria.id}"]
        plano = await carga.planejar(db, ilpi.id, pares, de_prescricoes=True)
        assert not plano.erros
        func_medico = (await db.scalars(select(m.Funcionario.id).where(m.Funcionario.usuario_id == medico.id))).one()
        assert set(plano.criar) == {(func_medico, maria.id), (func_medico, rosa.id)}
        assert plano.sem_medico == ["Joana Sem Vinculo"]
        assert "Joana Sem Vinculo" in carga.relatorio(plano)
        # Simulação não grava nada.
        assert (await db.scalars(select(m.ResidenteMedico))).all() == []

        assert await carga.aplicar(db, ilpi.id, gestor.email, plano) == 2
        vinculos = (await db.scalars(select(m.ResidenteMedico).where(m.ResidenteMedico.ilpi_id == ilpi.id))).all()
        assert {v.residente_id for v in vinculos} == {maria.id, rosa.id}
        assert all(v.criado_por == gestor.id and v.situacao == "ativo" for v in vinculos)
        auditoria = [json.loads(a.valores_posteriores) for a in (await db.scalars(select(m.Auditoria).where(
            m.Auditoria.acao == "vinculo_medico.criar", m.Auditoria.usuario_id == gestor.id))).all()]
        assert len(auditoria) == 2 and all(a["origem"] == "carga_inicial" for a in auditoria)

        # Idempotente: de novo, nada a criar.
        de_novo = await carga.planejar(db, ilpi.id, pares, de_prescricoes=True)
        assert de_novo.criar == [] and len(de_novo.existentes) == 2

        # Quem não é Médico e residente de fora viram erro (nada é gravado pelo script).
        ruim = await carga.planejar(db, ilpi.id, [f"{gestor.email}:{maria.id}", f"{medico.email}:{_new_id()}",
                                                  "sem-dois-pontos"], de_prescricoes=False)
        assert len(ruim.erros) == 3 and ruim.criar == []
    asyncio.run(_client(api_db, operation))
