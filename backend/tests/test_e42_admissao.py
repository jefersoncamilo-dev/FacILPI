"""Pós-QA E4.2 (D1, D2, D9, D16; P19): cada etapa da admissão bloqueia sem os
requisitos que a ILPI configurou e diz o que falta pelo nome. Sem configuração,
nada é inventado (P19), e a verificação diz que a ILPI ainda não definiu."""
import asyncio
from datetime import datetime, timezone

from sqlalchemy import select

from .test_d3_admissao import URL, _action, _client, _create, _setup, _until, d3_db  # noqa: F401
from .test_d2_rotina import _grant, _new_id
from .test_379_matriz_permissoes import migration_db  # noqa: F401
from src.infrastructure import models as m

CONFIG = "/api/configuracoes/"


async def _configurar(db, tenant, **valores):
    db.add(m.ParametrosIlpi(ilpi_id=tenant.id, **valores))
    await db.commit()


async def _pendencias(client, h, obj):
    r = await client.get(f"{URL}{obj['id']}/pendencias", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_sem_configuracao_nada_e_inventado_e_a_tela_sabe(d3_db):
    async def op(client, db):
        _, _, resident, _, h = await _setup(db)
        obj = await _until(client, h, await _create(client, h, resident), "documentacao")
        v = await _pendencias(client, h, obj)
        assert v["configuracao"] == {"documentos_obrigatorios": [], "escalas_obrigatorias": [],
                                     "grau_obrigatorio": False, "definida": False}
        await _action(client, h, obj, "avancar", etapa_destino="avaliacoes")
    asyncio.run(_client(d3_db, op))


def test_documentacao_sem_documento_obrigatorio_bloqueia_e_nomeia(d3_db):
    async def op(client, db):
        tenant, _, resident, _, h = await _setup(db)
        await _configurar(db, tenant, documentos_obrigatorios_admissao=["RG", "CPF"])
        obj = await _until(client, h, await _create(client, h, resident), "documentacao")

        r = await client.post(f"{URL}{obj['id']}/avancar", headers=h,
                              json={"lock_version": obj["lock_version"], "etapa_destino": "avaliacoes"})
        assert r.status_code == 422, r.text
        faltam = {(p["tipo"], p["motivo"]) for p in r.json()["detail"]["pendencias"]}
        assert faltam == {("RG", "documento_ausente"), ("CPF", "documento_ausente")}

        # Cadastrado sem validação continua pendente, agora "não validado"; grafia não importa.
        docs = {}
        for tipo in ("rg", "CPF"):
            d = await client.post("/api/documentos/", headers=h, json={"residente_id": resident.id, "tipo": tipo})
            assert d.status_code == 201, d.text
            docs[tipo] = d.json()["id"]
        v = await _pendencias(client, h, obj)
        assert {(p["tipo"], p["motivo"]) for p in v["pendencias"] if p["codigo"] == "documentacao_pendente"} == {
            ("RG", "documento_nao_validado"), ("CPF", "documento_nao_validado")}
        for doc_id in docs.values():
            assert (await client.post(f"/api/documentos/{doc_id}/validar", headers=h, json={})).status_code == 200
        obj = (await client.get(f"{URL}{obj['id']}", headers=h)).json()
        await _action(client, h, obj, "avancar", etapa_destino="avaliacoes")
    asyncio.run(_client(d3_db, op))


def test_avaliacoes_exige_escalas_e_grau_configurados(d3_db):
    async def op(client, db):
        tenant, user, resident, _, h = await _setup(db)
        await _configurar(db, tenant, escalas_obrigatorias_admissao=["katz", "morse"], grau_obrigatorio_admissao=True)
        obj = await _until(client, h, await _create(client, h, resident), "avaliacoes")

        r = await client.post(f"{URL}{obj['id']}/avancar", headers=h,
                              json={"lock_version": obj["lock_version"], "etapa_destino": "contrato"})
        assert r.status_code == 422, r.text
        pend = r.json()["detail"]["pendencias"]
        assert {p.get("instrumento") for p in pend if p["codigo"] == "avaliacao_requerida_pendente"} == {"Katz", "Morse"}
        assert any(p["codigo"] == "grau_pendente" for p in pend)

        for instrumento, tipo in (("Katz", "Funcional"), ("Morse", "Risco de queda")):
            db.add(m.Avaliacao(id=_new_id(), residente_id=resident.id, ilpi_id=tenant.id, tipo=tipo, instrumento=instrumento))
        await db.commit()
        v = await _pendencias(client, h, obj)
        assert [p["codigo"] for p in v["pendencias"] if p["codigo"] in ("avaliacao_requerida_pendente", "grau_pendente")] == ["grau_pendente"]
        assert v["grau"] is None

        db.add(m.GrauDependencia(id=_new_id(), ilpi_id=tenant.id, residente_id=resident.id, classificacao="Grau II",
                                 origem="manual", justificativa="Katz", confirmado_por=user.id,
                                 confirmado_em=datetime.now(timezone.utc), situacao="ativo"))
        await db.commit()
        v = await _pendencias(client, h, obj)
        assert v["grau"]["classificacao"] == "Grau II"
        await _action(client, h, obj, "avancar", etapa_destino="contrato")
    asyncio.run(_client(d3_db, op))


def test_leito_alocado_em_outra_tela_aparece_na_etapa(d3_db):
    async def op(client, db):
        _, _, resident, _, h = await _setup(db)
        obj = await _create(client, h, resident)
        bed = await client.post("/api/quartos_leitos/", headers=h, json={"quarto": "12", "leito": "A"})
        assert bed.status_code == 201, bed.text
        assert (await client.post(f"/api/quartos_leitos/{bed.json()['id']}/alocar", headers=h,
                                  json={"residente_id": resident.id})).status_code == 200
        v = await _pendencias(client, h, obj)
        assert v["leitos"] == [{"id": bed.json()["id"], "quarto": "12", "leito": "A", "unidade": None}]
        assert not any(p["codigo"] == "quarto_leito_pendente" for p in v["pendencias"])
    asyncio.run(_client(d3_db, op))


def test_configuracao_dos_requisitos_valida_e_normaliza(d3_db):
    async def op(client, db):
        tenant, user, _, _, h = await _setup(db)
        perfil_id = (await db.scalar(select(m.UsuarioIlpiPerfil.perfil_id).where(m.UsuarioIlpiPerfil.usuario_id == user.id)))
        await _grant(db, perfil_id, {"configuracoes:ler", "configuracoes:atualizar"})
        await db.commit()
        r = await client.put(CONFIG, headers=h, json={"escalas_obrigatorias_admissao": ["katz", "tug"]})
        assert r.status_code == 422, r.text
        r = await client.put(CONFIG, headers=h, json={"documentos_obrigatorios_admissao": [" RG ", "rg", "", "CPF"],
                                                       "escalas_obrigatorias_admissao": ["katz", "katz", "braden"],
                                                       "grau_obrigatorio_admissao": True})
        assert r.status_code == 200, r.text
        assert r.json()["documentos_obrigatorios_admissao"] == ["RG", "CPF"]
        assert r.json()["escalas_obrigatorias_admissao"] == ["katz", "braden"]
        assert r.json()["grau_obrigatorio_admissao"] is True
    asyncio.run(_client(d3_db, op))


def test_055_upgrade_downgrade_sem_descartar_configuracao(migration_db):
    from sqlalchemy import text
    from .test_d3_admissao_migration import _connection, _migrate
    _migrate(migration_db, "055_requisitos_admissao")

    async def configurar(conn):
        await conn.execute(text("INSERT INTO instituicoes (id, razao_social, situacao) VALUES ('i055', 'ILPI 055', 'ATIVA')"))
        await conn.execute(text("INSERT INTO parametros_ilpi (ilpi_id, grau_obrigatorio_admissao) VALUES ('i055', true)"))
    asyncio.run(_connection(migration_db, configurar))
    _migrate(migration_db, "054_residente_cadastro", command="downgrade", success=False)

    async def limpar(conn):
        await conn.execute(text("UPDATE parametros_ilpi SET grau_obrigatorio_admissao = NULL"))
    asyncio.run(_connection(migration_db, limpar))
    _migrate(migration_db, "054_residente_cadastro", command="downgrade")
    _migrate(migration_db, "055_requisitos_admissao")
