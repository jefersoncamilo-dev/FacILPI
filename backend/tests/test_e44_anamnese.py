"""Pós-QA E4.4 (P21, P22): anamnese social versionada, ligada à Triagem e ao PIA.

Aceite: nova versão guarda a anterior; o Serviço Social registra e a equipe
técnica lê; autor, data e CRESS vêm da sessão e do cadastro do funcionário;
a Triagem aponta a anamnese que falta sem travar a admissão (P21)."""
import asyncio

from sqlalchemy import select

from .test_379_matriz_permissoes import migration_db  # noqa: F401
from .test_d3_admissao import URL, _action, _client, _create, _setup, _until, d3_db  # noqa: F401
from .test_d4_prontuario import (  # noqa: F401
    _create_ilpi_user, _create_residente, _headers, _new_inst, _with_client, prontuario_db,
)
from src.infrastructure import models as m

SS = {"residentes:ler", "anamnese_social:ler", "anamnese_social:registrar"}
ENFERMAGEM = {"residentes:ler", "anamnese_social:ler"}
CUIDADOR = {"residentes:ler"}


def _url(rid):
    return f"/api/residentes/{rid}/anamnese-social"


def test_versoes_guardam_a_anterior_com_autor_e_cress(prontuario_db):
    async def op(client, db):
        ilpi = _new_inst()
        ss = await _create_ilpi_user(db, ilpi, permissions=SS, profile_key="assistente_social")
        enf = await _create_ilpi_user(db, ilpi, permissions=ENFERMAGEM, profile_key="enfermagem")
        cuid = await _create_ilpi_user(db, ilpi, permissions=CUIDADOR, profile_key="cuidador")
        func = await db.scalar(select(m.Funcionario).where(m.Funcionario.usuario_id == ss.id))
        func.conselho_profissional, func.numero_conselho, func.uf_conselho = "CRESS", "12345", "SP"
        res = await _create_residente(db, ilpi.id)
        await db.commit()
        h_ss = _headers(ss, ilpi_id=ilpi.id)

        r = await client.post(_url(res.id), headers=h_ss, json={
            "com_quem_residia": "Com a filha", "motivo_acolhimento": "Cuidado contínuo", "autor_nome": "x"})
        assert r.status_code == 422, r.text  # autoria não vem do payload
        r = await client.post(_url(res.id), headers=h_ss, json={"com_quem_residia": " ", "habitos": ""})
        assert r.status_code == 422, r.text  # nada preenchido

        r = await client.post(_url(res.id), headers=h_ss, json={
            "com_quem_residia": "Com a filha", "motivo_acolhimento": "Cuidado contínuo"})
        assert r.status_code == 201, r.text
        v1 = r.json()
        assert v1["versao"] == 1 and v1["autor_registro"] == "CRESS 12345/SP" and v1["autor_nome"]

        r = await client.post(_url(res.id), headers=h_ss, json={
            "com_quem_residia": "Sozinha", "motivo_acolhimento": "Cuidado contínuo", "habitos": "Caminha cedo"})
        assert r.status_code == 201, r.text

        lido = await client.get(_url(res.id), headers=_headers(enf, ilpi_id=ilpi.id))
        assert lido.status_code == 200, lido.text
        versoes = lido.json()
        assert [v["versao"] for v in versoes] == [2, 1]
        assert versoes[1]["com_quem_residia"] == "Com a filha"  # a anterior fica intacta
        assert versoes[0]["habitos"] == "Caminha cedo"

        # Enfermagem lê mas não registra; Cuidador nem lê.
        assert (await client.post(_url(res.id), headers=_headers(enf, ilpi_id=ilpi.id),
                                  json={"habitos": "x"})).status_code == 403
        assert (await client.get(_url(res.id), headers=_headers(cuid, ilpi_id=ilpi.id))).status_code == 403

        # Outra ILPI não enxerga o residente.
        ilpi2 = _new_inst("Outra")
        ss2 = await _create_ilpi_user(db, ilpi2, permissions=SS, profile_key="assistente_social")
        await db.commit()
        assert (await client.get(_url(res.id), headers=_headers(ss2, ilpi_id=ilpi2.id))).status_code == 404
    asyncio.run(_with_client(prontuario_db, op))


def test_triagem_aponta_anamnese_sem_travar(d3_db):
    async def op(client, db):
        _, _, resident, _, h = await _setup(db)
        obj = await _until(client, h, await _create(client, h, resident), "triagem")
        v = (await client.get(f"{URL}{obj['id']}/pendencias", headers=h)).json()
        assert [a["codigo"] for a in v["avisos"]] == ["anamnese_social_pendente"]
        assert all(p["codigo"] != "anamnese_social_pendente" for p in v["pendencias"])
        # P21: é pendência, não bloqueio: a Triagem avança mesmo assim.
        await _action(client, h, obj, "avancar", etapa_destino="documentacao")
    asyncio.run(_client(d3_db, op))


def test_057_concede_por_perfil_e_downgrade_preserva(migration_db):
    from sqlalchemy import text
    from .test_d3_admissao_migration import _connection, _migrate
    _migrate(migration_db, "057_anamnese_social")
    chaves = {}

    async def ler(conn):
        rows = await conn.execute(text(
            "SELECT pf.chave, p.chave FROM perfil_permissoes pp JOIN perfis pf ON pf.id = pp.perfil_id "
            "JOIN permissoes p ON p.id = pp.permissao_id WHERE pf.ilpi_id IS NULL AND p.modulo = 'anamnese_social'"))
        for perfil, chave in rows:
            chaves.setdefault(perfil, set()).add(chave)
    asyncio.run(_connection(migration_db, ler))
    ambas = {"anamnese_social:ler", "anamnese_social:registrar"}
    assert chaves["assistente_social"] == ambas and chaves["ilpi_admin"] == ambas
    for perfil in ("enfermagem", "medico", "responsavel_tecnico", "fisioterapeuta", "nutricionista", "psicologo"):
        assert chaves[perfil] == {"anamnese_social:ler"}, perfil
    assert "cuidador" not in chaves and "administrativo" not in chaves

    async def gravar(conn):
        await conn.execute(text("INSERT INTO instituicoes (id, razao_social, situacao) VALUES ('i057', 'ILPI 057', 'ATIVA')"))
        await conn.execute(text("INSERT INTO residentes (id, instituicao_id, nome, data_nascimento) "
                                "VALUES ('r057', 'i057', 'R', '1940-01-01')"))
        await conn.execute(text("INSERT INTO users (id, nome, email, password_hash, ativo) "
                                "VALUES ('u057', 'U', 'u057@example.com', 'x', true)"))
        await conn.execute(text("INSERT INTO anamneses_sociais (id, ilpi_id, residente_id, versao, habitos, autor_id, autor_nome) "
                                "VALUES ('a1', 'i057', 'r057', 1, 'h', 'u057', 'U')"))
    asyncio.run(_connection(migration_db, gravar))
    _migrate(migration_db, "056_representacao_legal", command="downgrade", success=False)

    async def apagar(conn):
        await conn.execute(text("DELETE FROM anamneses_sociais"))
    asyncio.run(_connection(migration_db, apagar))
    _migrate(migration_db, "056_representacao_legal", command="downgrade")
    _migrate(migration_db, "057_anamnese_social")
