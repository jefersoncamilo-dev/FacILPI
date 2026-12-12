"""#173: alerta assumido de residente que saiu encerra como ``encerrado``
(encerramento ``saida``), nunca como "resolvido pela fonte" nem "expirado".

Somente bancos descartaveis (SQLite em tmp_path; PostgreSQL via D3_TEST_POSTGRES_URL).
"""

import asyncio
import os
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError

from .test_alertas_gestor import GESTOR, _agora, _alertas, _gestor, _residente
from .test_d2_rotina import _create_funcionario, _new_id, _prog_payload, _setup_pais_vigente
from .test_d3_admissao import _client
from .test_d3_admissao_migration import _migrate, _ref, _url
from .banco_modelo import migrar_de_modelo
from .revisoes import ESQUEMA_DOS_MODELOS
from src.infrastructure import models as m

HEAD = "038_alerta_encerramento_saida"
ANTES = "037_portal_familia_config"
URL = "/api/central-alertas"
PERMISSOES = GESTOR | {"alertas:assumir", "residentes:ler", "residentes:registrar_saida", "residentes:estornar_saida"}


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def saida_db(request, tmp_path):
    ref = _ref(request, tmp_path)
    # A API usa os modelos atuais (a projecao le avaliacoes.estornado_em, 040):
    # o banco funcional fica na revisao que eles mapeiam, nao na 038.
    migrar_de_modelo(_url(ref), ESQUEMA_DOS_MODELOS)
    return ref


def _run(ref, operation):
    asyncio.run(_client(ref, operation))


async def _cuidado_assumido(client, db):
    """Residente com UM cuidado atrasado na janela, e o alerta dele assumido."""
    ilpi, _, h = await _gestor(db, "ILPI Saida", permissions=PERMISSOES)
    res = await _residente(db, ilpi.id, "Iolanda Sintetica")
    revisor = await _create_funcionario(db, ilpi)
    await db.commit()
    pais_id, intervencao_id = await _setup_pais_vigente(client, h, res.id, revisor.id, db=db)
    r = await client.post("/api/programacoes-cuidado/", headers=h, json=_prog_payload(pais_id, intervencao_id, inicio_horas=-3))
    assert r.status_code == 201, r.text
    ocorrencias = (await db.scalars(select(m.OcorrenciaCuidado).where(
        m.OcorrenciaCuidado.programacao_id == r.json()["id"]).order_by(m.OcorrenciaCuidado.previsto_em))).all()
    for n, ocorrencia in enumerate(ocorrencias[1:], start=1):
        await db.execute(update(m.OcorrenciaCuidado).where(m.OcorrenciaCuidado.id == ocorrencia.id)
                         .values(previsto_em=_agora() + timedelta(days=3, minutes=n)))
    alvo = ocorrencias[0]
    await db.execute(update(m.OcorrenciaCuidado).where(m.OcorrenciaCuidado.id == alvo.id)
                     .values(previsto_em=_agora() - timedelta(hours=2)))
    await db.commit()
    alerta = f"cuidados_sem_registro:{res.id}"
    assert alerta in {a["id"] for a in (await _alertas(client, h))["alertas"]}
    assert (await client.post(f"{URL}/assumir", headers=h, json={"alerta_id": alerta})).status_code == 200
    return h, res, alvo, alerta


async def _estado(db, alerta_id):
    return (await db.execute(select(m.AlertaEstado).where(m.AlertaEstado.alerta_id == alerta_id)
                             .order_by(m.AlertaEstado.assumido_em.desc())
                             .execution_options(populate_existing=True))).scalars().first()


def _quando():
    return (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()


def test_173_saida_encerra_como_saida_mesmo_fora_da_janela_e_estorno_nao_reabre(saida_db):
    async def op(client, db):
        h, res, alvo, alerta = await _cuidado_assumido(client, db)

        # O tempo passa (o cuidado tambem sai da janela sem registro) e o residente sai.
        await db.execute(update(m.AlertaEstado).where(m.AlertaEstado.alerta_id == alerta)
                         .values(assumido_em=_agora() - timedelta(hours=3)))
        await db.execute(update(m.OcorrenciaCuidado).where(m.OcorrenciaCuidado.id == alvo.id)
                         .values(previsto_em=_agora() - timedelta(hours=25)))
        await db.commit()
        r = await client.post(f"/api/residentes/{res.id}/saida", headers=h,
                              json={"tipo": "obito", "local_obito": "hospital", "ocorrido_em": _quando()})
        assert r.status_code == 201, r.text

        assert alerta not in {a["id"] for a in (await _alertas(client, h))["alertas"]}
        estado = await _estado(db, alerta)
        assert (estado.situacao, estado.encerramento) == ("encerrado", "saida"), "saida nao e resolver nem expirar"
        assert estado.encerrado_em is not None
        auditoria = (await db.scalars(select(m.Auditoria.acao).where(
            m.Auditoria.entidade == "alerta_estados", m.Auditoria.registro_id == estado.id))).all()
        assert "alerta_estados.encerrado_por_saida" in auditoria
        assert "alerta_estados.resolvido_pela_fonte" not in auditoria
        assert "alerta_estados.expirado_sem_registro" not in auditoria
        hist = (await client.get(f"{URL}/historico", headers=h, params={"alerta_id": alerta})).json()
        assert [(e["situacao"], e["encerramento"]) for e in hist] == [("encerrado", "saida")]

        # O estorno da saida nao reabre o estado ja encerrado.
        e = await client.post(f"/api/residentes/{res.id}/saida/estornar", headers=h,
                              json={"motivo": "Registrado por engano"})
        assert e.status_code == 200, e.text
        await _alertas(client, h)
        depois = (await db.execute(select(m.AlertaEstado).where(m.AlertaEstado.id == estado.id)
                                   .execution_options(populate_existing=True))).scalar_one()
        assert (depois.situacao, depois.encerramento) == ("encerrado", "saida")
        abertos = (await db.scalars(select(m.AlertaEstado.id).where(
            m.AlertaEstado.alerta_id == alerta, m.AlertaEstado.situacao.in_(("assumido", "em_atendimento"))))).all()
        assert abertos == []
    _run(saida_db, op)


def test_173_sem_saida_continua_resolvido_pela_fonte(saida_db):
    async def op(client, db):
        h, _res, alvo, alerta = await _cuidado_assumido(client, db)
        r = await client.post("/api/execucoes-cuidado/", headers=h, json={
            "ocorrencia_id": alvo.id, "resultado": "executada", "ocorrido_em": _agora().isoformat()})
        assert r.status_code == 201, r.text
        assert alerta not in {a["id"] for a in (await _alertas(client, h))["alertas"]}
        estado = await _estado(db, alerta)
        assert (estado.situacao, estado.encerramento) == ("resolvido", "fonte")
    _run(saida_db, op)


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def pre038_db(request, tmp_path):
    ref = _ref(request, tmp_path)
    _migrate(ref, target=ANTES)
    return ref


def test_038_amplia_checks_mantem_indice_e_recusa_downgrade_com_saida(pre038_db):
    _migrate(pre038_db, target=HEAD)

    async def depois(client, db):
        ilpi, gestor, _ = await _gestor(db, "ILPI 038")
        base = dict(ilpi_id=ilpi.id, regra="cuidados_sem_registro", assumido_por=gestor.id, assumido_em=_agora())
        db.add(m.AlertaEstado(id=_new_id(), alerta_id="cuidados_sem_registro:x", situacao="encerrado",
                              encerramento="saida", encerrado_em=_agora(), **base))
        await db.commit()
        # encerrado exige encerramento 'saida'
        db.add(m.AlertaEstado(id=_new_id(), alerta_id="cuidados_sem_registro:y", situacao="encerrado",
                              encerramento="fonte", encerrado_em=_agora(), **base))
        with pytest.raises(IntegrityError):
            await db.commit()
        await db.rollback()
        # 'saida' nao vale para outra situacao
        db.add(m.AlertaEstado(id=_new_id(), alerta_id="cuidados_sem_registro:v", situacao="resolvido",
                              encerramento="saida", encerrado_em=_agora(), **base))
        with pytest.raises(IntegrityError):
            await db.commit()
        await db.rollback()
        # Os encerramentos anteriores continuam valendo.
        db.add(m.AlertaEstado(id=_new_id(), alerta_id="cuidados_sem_registro:u", situacao="expirado",
                              encerramento="janela", encerrado_em=_agora(), **base))
        await db.commit()
        # O indice unico parcial continua valendo depois da recriacao da tabela: um aberto por alerta.
        db.add(m.AlertaEstado(id=_new_id(), alerta_id="cuidados_sem_registro:z", situacao="assumido", **base))
        await db.commit()
        db.add(m.AlertaEstado(id=_new_id(), alerta_id="cuidados_sem_registro:z", situacao="assumido", **base))
        with pytest.raises(IntegrityError):
            await db.commit()
        await db.rollback()
    asyncio.run(_client(pre038_db, depois))
    falha = _migrate(pre038_db, target=ANTES, command="downgrade", success=False)
    assert "ha estados 'encerrado'" in falha.stdout + falha.stderr

    async def limpar(client, db):
        await db.execute(text("DELETE FROM alerta_estados WHERE situacao = 'encerrado'"))
        await db.commit()
    asyncio.run(_client(pre038_db, limpar))
    _migrate(pre038_db, target=ANTES, command="downgrade")

    async def voltou(client, db):
        ilpi, gestor, _ = await _gestor(db, "ILPI 037 de volta")
        db.add(m.AlertaEstado(id=_new_id(), ilpi_id=ilpi.id, alerta_id="cuidados_sem_registro:w", regra="cuidados_sem_registro",
                              assumido_por=gestor.id, assumido_em=_agora(), situacao="encerrado",
                              encerramento="saida", encerrado_em=_agora()))
        with pytest.raises(IntegrityError):
            await db.commit()
        await db.rollback()
    asyncio.run(_client(pre038_db, voltou))
