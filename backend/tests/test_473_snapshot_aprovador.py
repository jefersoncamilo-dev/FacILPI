"""#473 (decisão do PO de 18/12, E5.2): foto do aprovador do PAIS no ato da aprovação.

A troca de RT nunca altera PAIS passados: nome e registro profissional (conselho,
número e UF) do aprovador são gravados pelo servidor, a partir do funcionário da
sessão, e não mudam quando o cadastro muda ou outra RT assume. Plano sem foto lê
o cadastro como antes."""
import asyncio

from sqlalchemy import select

from src.application.pais import registro_profissional
from src.infrastructure import models as m

from .test_379_matriz_permissoes import migration_db  # noqa: F401
from .test_d1_pais import (
    ALL6, _create_ilpi_user, _create_residente, _headers, _headers_aprovador, _new_institution, _plano_payload,
    _with_client, pais_db,  # noqa: F401
)


def test_registro_profissional():
    assert registro_profissional("COREN", "123456", "SP") == "COREN 123456/SP"
    assert registro_profissional("COREN", "123456", None) == "COREN 123456"
    assert registro_profissional(" ", None, "") is None


async def _rt(db, ilpi, autora, nome, numero, uf="SP"):
    antes = set((await db.scalars(select(m.Funcionario.id).where(m.Funcionario.ilpi_id == ilpi.id))).all())
    headers = await _headers_aprovador(db, ilpi, autora)
    (alvo,) = [f for f in (await db.scalars(select(m.Funcionario).where(m.Funcionario.ilpi_id == ilpi.id))).all()
               if f.id not in antes]
    alvo.nome, alvo.conselho_profissional, alvo.numero_conselho, alvo.uf_conselho = nome, "COREN", numero, uf
    await db.commit()
    return headers, alvo


async def _em_revisao(client, res_id, h_autora, h_revisora):
    pid = (await client.post("/api/planos-cuidados/", json=_plano_payload(res_id), headers=h_autora)).json()["id"]
    await client.patch(f"/api/planos-cuidados/{pid}", json={"situacao": "em_elaboracao"}, headers=h_autora)
    await client.post(f"/api/planos-cuidados/{pid}/necessidades", json={"descricao": "N", "origem": "manual"}, headers=h_autora)
    await client.post(f"/api/planos-cuidados/{pid}/metas", json={"descricao": "M"}, headers=h_autora)
    await client.post(f"/api/planos-cuidados/{pid}/intervencoes", json={"descricao": "I"}, headers=h_autora)
    assert (await client.post(f"/api/planos-cuidados/{pid}/revisar", headers=h_revisora)).status_code == 200
    return pid


def test_troca_de_rt_nao_altera_pais_passado(pais_db):
    async def op(client, db):
        ilpi = _new_institution()
        autora = await _create_ilpi_user(db, ilpi, permissions=ALL6 | {"residentes:ler"})
        res1 = await _create_residente(db, ilpi.id)
        res2 = await _create_residente(db, ilpi.id)
        await db.commit()
        h_autora = _headers(autora, ilpi_id=ilpi.id)
        h_revisora = await _headers_aprovador(db, ilpi, autora)
        h_a, rt_a = await _rt(db, ilpi, autora, "Ana RT", "111111")
        h_b, rt_b = await _rt(db, ilpi, autora, "Bia RT", "222222", "RJ")

        # RT A aprova; o funcionario_id do corpo (de B) é ignorado: a foto é da sessão.
        p1 = await _em_revisao(client, res1.id, h_autora, h_revisora)
        r = await client.post(f"/api/planos-cuidados/{p1}/aprovar", json={"funcionario_id": rt_b.id}, headers=h_a)
        assert r.status_code == 200, r.text
        corpo = r.json()
        assert corpo["aprovador_funcionario_id"] == rt_a.id
        assert (corpo["aprovador_nome"], corpo["aprovador_registro"]) == ("Ana RT", "COREN 111111/SP")
        assert (corpo["aprovador_snapshot_conselho"], corpo["aprovador_snapshot_numero"], corpo["aprovador_snapshot_uf"]) == (
            "COREN", "111111", "SP")
        auditoria = (await db.scalars(select(m.Auditoria).where(
            m.Auditoria.acao == "planos_cuidados.aprovar", m.Auditoria.registro_id == p1))).one()
        assert "Ana RT" in auditoria.valores_posteriores and "111111" in auditoria.valores_posteriores

        # O cadastro de A muda e B assume: o PAIS de A continua com os dados do ato.
        rt_a.nome, rt_a.numero_conselho, rt_a.uf_conselho = "Ana Souza RT", "999999", "MG"
        await db.commit()
        p2 = await _em_revisao(client, res2.id, h_autora, h_revisora)
        assert (await client.post(f"/api/planos-cuidados/{p2}/aprovar", headers=h_b)).status_code == 200
        antigo = (await client.get(f"/api/planos-cuidados/{p1}", headers=h_autora)).json()
        assert (antigo["aprovador_nome"], antigo["aprovador_registro"]) == ("Ana RT", "COREN 111111/SP")
        novo = (await client.get(f"/api/planos-cuidados/{p2}", headers=h_autora)).json()
        assert (novo["aprovador_nome"], novo["aprovador_registro"]) == ("Bia RT", "COREN 222222/RJ")

        # Linha do tempo diz quem aprovou, como era no ato.
        linha = (await client.get(f"/api/residentes/{res1.id}/prontuario", params={"origem": "pais"}, headers=h_autora)).json()
        assert any("aprovado por Ana RT (COREN 111111/SP)" in e["resumo"] for e in linha["items"]), linha

        # Plano antigo, sem foto (anterior à 068), lê o cadastro como antes; nada é inventado.
        plano = await db.get(m.PlanoCuidados, p2)
        for campo in ("aprovador_snapshot_nome", "aprovador_snapshot_conselho", "aprovador_snapshot_numero",
                      "aprovador_snapshot_uf"):
            setattr(plano, campo, None)
        await db.commit()
        sem_foto = (await client.get(f"/api/planos-cuidados/{p2}", headers=h_autora)).json()
        assert sem_foto["aprovador_nome"] == "Bia RT" and sem_foto["aprovador_registro"] is None
    asyncio.run(_with_client(pais_db, op))


def test_068_upgrade_downgrade(migration_db):
    from .test_d3_admissao_migration import _migrate
    _migrate(migration_db, "068_snapshot_aprovador_pais")
    _migrate(migration_db, "067_categoria_intercorrencia", command="downgrade")
    _migrate(migration_db, "068_snapshot_aprovador_pais")
