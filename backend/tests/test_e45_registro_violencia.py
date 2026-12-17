"""Pós-QA E4.5 (P23): registro restrito de violência ou negligência.

Aceite: perfil sem permissão não vê o registro nem pela API (inclusive o
Gestor, P23, e perfis que recebam a chave por engano); cada leitura gera
auditoria, sem o conteúdo."""
import asyncio
import json

from sqlalchemy import select

from src.application.security import vedada_ao_perfil
from src.infrastructure import models as m
from .test_379_matriz_permissoes import migration_db  # noqa: F401
from .test_d4_prontuario import (  # noqa: F401
    _create_ilpi_user, _create_residente, _headers, _new_inst, _with_client, prontuario_db,
)

CHAVES = {"residentes:ler", "registro_violencia:ler", "registro_violencia:registrar"}


def _url(rid):
    return f"/api/residentes/{rid}/registro-violencia"


def test_matriz_so_servico_social_psicologia_e_rt():
    for perfil in ("assistente_social", "psicologo", "responsavel_tecnico"):
        assert not vedada_ao_perfil(perfil, "registro_violencia:ler")
        assert not vedada_ao_perfil(perfil, "registro_violencia:registrar")
    for perfil in ("ilpi_admin", "administrativo", "cuidador", "enfermagem", "medico", "fisioterapeuta",
                   "nutricionista", "perfil_personalizado", None):
        assert vedada_ao_perfil(perfil, "registro_violencia:ler"), perfil
        assert vedada_ao_perfil(perfil, "registro_violencia:registrar"), perfil


def test_sem_permissao_nao_ve_nem_pela_api_e_leitura_e_auditada(prontuario_db):
    async def op(client, db):
        ilpi = _new_inst()
        ss = await _create_ilpi_user(db, ilpi, permissions=CHAVES, profile_key="assistente_social")
        psi = await _create_ilpi_user(db, ilpi, permissions=CHAVES, profile_key="psicologo")
        # O Gestor e um perfil personalizado recebem as chaves no banco: a matriz as veda mesmo assim.
        gestor = await _create_ilpi_user(db, ilpi, permissions=CHAVES | {"auditoria:ler"}, profile_key="ilpi_admin")
        outro = await _create_ilpi_user(db, ilpi, permissions=CHAVES, profile_key="perfil_personalizado")
        enf = await _create_ilpi_user(db, ilpi, permissions={"residentes:ler"}, profile_key="enfermagem")
        res = await _create_residente(db, ilpi.id)
        await db.commit()
        h_ss = _headers(ss, ilpi_id=ilpi.id)

        r = await client.post(_url(res.id), headers=h_ss, json={
            "tipo": "financeira", "houve_denuncia": True, "denuncia_detalhe": "Delegacia do Idoso",
            "observacao": "Neto retinha o benefício"})
        assert r.status_code == 201, r.text
        registro = r.json()
        assert registro["autor_nome"] and registro["denuncia_detalhe"] == "Delegacia do Idoso"

        for usuario in (gestor, outro, enf):
            h = _headers(usuario, ilpi_id=ilpi.id)
            lido = await client.get(_url(res.id), headers=h)
            assert lido.status_code == 403, lido.text
            assert "benefício" not in lido.text
            assert (await client.post(_url(res.id), headers=h, json={"tipo": "fisica", "observacao": "x"})).status_code == 403

        # Psicologia lê; cada leitura deixa trilha sem o conteúdo.
        for _ in range(2):
            lido = await client.get(_url(res.id), headers=_headers(psi, ilpi_id=ilpi.id))
            assert lido.status_code == 200, lido.text
            assert lido.json()[0]["observacao"] == "Neto retinha o benefício"
        trilha = (await db.scalars(select(m.Auditoria).where(m.Auditoria.acao == "registro_violencia.lido",
                                                             m.Auditoria.usuario_id == psi.id))).all()
        assert len(trilha) == 2
        for a in trilha:
            texto = json.dumps([a.valores_anteriores, a.valores_posteriores], default=str)
            assert "benefício" not in texto and "Delegacia" not in texto and "financeira" not in texto

        # Correção é estorno, nunca exclusão.
        r = await client.post(f"{_url(res.id)}/{registro['id']}/estornar", headers=h_ss, json={"motivo": "Registro duplicado"})
        assert r.status_code == 200, r.text
        lido = (await client.get(_url(res.id), headers=h_ss)).json()
        assert len(lido) == 1 and lido[0]["estornado_em"] and lido[0]["motivo_estorno"] == "Registro duplicado"

        # Outra ILPI: 404 sem revelar existência.
        ilpi2 = _new_inst("Outra")
        ss2 = await _create_ilpi_user(db, ilpi2, permissions=CHAVES, profile_key="assistente_social")
        await db.commit()
        assert (await client.get(_url(res.id), headers=_headers(ss2, ilpi_id=ilpi2.id))).status_code == 404
    asyncio.run(_with_client(prontuario_db, op))


def test_estorno_so_de_quem_registrou_ou_da_rt(prontuario_db):
    """Revalidação 16/12 (menor privilégio): Psicologia tem registro_violencia:registrar,
    mas não estorna o registro de outra pessoa (403 auditado); quem registrou e a RT
    estornam; outra ILPI recebe 404 sem revelar existência."""
    async def op(client, db):
        ilpi = _new_inst()
        ss = await _create_ilpi_user(db, ilpi, permissions=CHAVES, profile_key="assistente_social")
        psi = await _create_ilpi_user(db, ilpi, permissions=CHAVES, profile_key="psicologo")
        rt = await _create_ilpi_user(db, ilpi, permissions=CHAVES, profile_key="responsavel_tecnico")
        res = await _create_residente(db, ilpi.id)
        await db.commit()
        h_ss, h_psi, h_rt = (_headers(u, ilpi_id=ilpi.id) for u in (ss, psi, rt))
        novo = {"tipo": "psicologica", "observacao": "Relato sintético"}
        primeiro = (await client.post(_url(res.id), headers=h_ss, json=novo)).json()
        segundo = (await client.post(_url(res.id), headers=h_ss, json=novo)).json()
        assert primeiro["pode_estornar"] is True

        # A tela só esconde o botão: o backend diz a quem cabe.
        for h, esperado in ((h_ss, True), (h_psi, False), (h_rt, True)):
            lista = (await client.get(_url(res.id), headers=h)).json()
            assert {i["pode_estornar"] for i in lista} == {esperado}

        # Outro perfil com a chave: 403, negativa auditada, registro intacto.
        r = await client.post(f"{_url(res.id)}/{primeiro['id']}/estornar", headers=h_psi, json={"motivo": "Não concordo"})
        assert r.status_code == 403, r.text
        assert r.json()["detail"]["code"] == "ESTORNO_SO_AUTOR_OU_RT"
        negativa = (await db.scalars(select(m.Auditoria).where(
            m.Auditoria.acao == "acesso.negado", m.Auditoria.usuario_id == psi.id))).all()
        assert len(negativa) == 1
        valores = negativa[0].valores_posteriores
        valores = json.loads(valores) if isinstance(valores, str) else valores
        assert valores["permissao"] == "registro_violencia:registrar" and valores["perfil"] == "psicologo"
        assert valores["residente_id"] == res.id
        assert "Relato" not in json.dumps(valores, default=str)
        lista = (await client.get(_url(res.id), headers=h_ss)).json()
        assert all(i["estornado_em"] is None for i in lista)

        # Outra ILPI, mesmo como RT: 404, sem negativa que revele o registro.
        ilpi2 = _new_inst("Outra")
        rt2 = await _create_ilpi_user(db, ilpi2, permissions=CHAVES, profile_key="responsavel_tecnico")
        await db.commit()
        r = await client.post(f"{_url(res.id)}/{primeiro['id']}/estornar", headers=_headers(rt2, ilpi_id=ilpi2.id),
                              json={"motivo": "Tentativa cruzada"})
        assert r.status_code == 404, r.text

        # Quem registrou estorna o próprio; a RT estorna o de outra pessoa.
        r = await client.post(f"{_url(res.id)}/{primeiro['id']}/estornar", headers=h_ss, json={"motivo": "Duplicado"})
        assert r.status_code == 200, r.text
        assert r.json()["pode_estornar"] is False
        r = await client.post(f"{_url(res.id)}/{segundo['id']}/estornar", headers=h_rt, json={"motivo": "Revisão da RT"})
        assert r.status_code == 200, r.text
        estornos = (await db.scalars(select(m.RegistroViolencia).where(m.RegistroViolencia.residente_id == res.id))).all()
        assert {e.estornado_por for e in estornos} == {ss.id, rt.id}
    asyncio.run(_with_client(prontuario_db, op))


def test_registro_valida_tipo_e_coerencia(prontuario_db):
    async def op(client, db):
        ilpi = _new_inst()
        ss = await _create_ilpi_user(db, ilpi, permissions=CHAVES, profile_key="assistente_social")
        res = await _create_residente(db, ilpi.id)
        await db.commit()
        h = _headers(ss, ilpi_id=ilpi.id)
        for payload in ({"tipo": "outra", "observacao": "x"}, {"tipo": "sexual_x", "observacao": "x"},
                        {"tipo": "fisica", "observacao": " "}, {"tipo": "fisica", "observacao": "x", "ocorrido_em": "2999-01-01"},
                        {"tipo": "fisica", "observacao": "x", "autor_nome": "Outro"}):
            assert (await client.post(_url(res.id), headers=h, json=payload)).status_code == 422, payload
        r = await client.post(_url(res.id), headers=h, json={"tipo": "outra", "tipo_outro": "Abandono", "observacao": "x",
                                                              "houve_denuncia": False, "denuncia_detalhe": "ignorado"})
        assert r.status_code == 201, r.text
        assert r.json()["tipo_outro"] == "Abandono" and r.json()["denuncia_detalhe"] is None
    asyncio.run(_with_client(prontuario_db, op))


def test_058_concede_aos_tres_e_ao_gestor_vetado_e_downgrade_preserva(migration_db):
    from sqlalchemy import text
    from .test_d3_admissao_migration import _connection, _migrate
    _migrate(migration_db, "058_registro_violencia")
    perfis = set()

    async def ler(conn):
        rows = await conn.execute(text(
            "SELECT DISTINCT pf.chave FROM perfil_permissoes pp JOIN perfis pf ON pf.id = pp.perfil_id "
            "JOIN permissoes p ON p.id = pp.permissao_id WHERE p.modulo = 'registro_violencia'"))
        perfis.update(r[0] for r in rows)
    asyncio.run(_connection(migration_db, ler))
    # O Gestor recebe no banco (guarda R2 da 047), mas a matriz veta (test_matriz_...).
    assert perfis == {"assistente_social", "psicologo", "responsavel_tecnico", "ilpi_admin"}
    assert vedada_ao_perfil("ilpi_admin", "registro_violencia:ler")

    async def gravar(conn):
        await conn.execute(text("INSERT INTO instituicoes (id, razao_social, situacao) VALUES ('i058', 'ILPI 058', 'ATIVA')"))
        await conn.execute(text("INSERT INTO residentes (id, instituicao_id, nome, data_nascimento) "
                                "VALUES ('r058', 'i058', 'R', '1940-01-01')"))
        await conn.execute(text("INSERT INTO users (id, nome, email, password_hash, ativo) "
                                "VALUES ('u058', 'U', 'u058@example.com', 'x', true)"))
        await conn.execute(text("INSERT INTO registros_violencia (id, ilpi_id, residente_id, tipo, observacao, autor_id, autor_nome) "
                                "VALUES ('v1', 'i058', 'r058', 'fisica', 'o', 'u058', 'U')"))
    asyncio.run(_connection(migration_db, gravar))
    _migrate(migration_db, "057_anamnese_social", command="downgrade", success=False)

    async def apagar(conn):
        await conn.execute(text("DELETE FROM registros_violencia"))
    asyncio.run(_connection(migration_db, apagar))
    _migrate(migration_db, "057_anamnese_social", command="downgrade")
    _migrate(migration_db, "058_registro_violencia")
