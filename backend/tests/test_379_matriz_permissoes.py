"""#379 (pós-QA E2.0/E2.1/E2.4/E2.5): matriz perfil x ação, um teste por linha.

Cada linha: os perfis permitidos passam pela autorização (a resposta não é 403;
o corpo vazio ou o id inexistente dão 404/409/422 depois dela) e os proibidos
recebem 403 com registro ``acesso.negado`` na auditoria. ILPI com os 10 perfis
padrão provisionados como em produção, banco na revisão dos modelos (051).

Também: a exceção à concessão automática do Gestor (chave clínica nova não chega
a ele nem se o banco conceder), o editor de perfis recusando chave vedada, e a
migration 051 (banco coerente, downgrade).

Somente bancos descartáveis (SQLite em tmp_path; PostgreSQL via D3_TEST_POSTGRES_URL).
"""

import asyncio
import json
import os

import pytest
from sqlalchemy import select, text

from .banco_modelo import migrar_de_modelo
from .revisoes import ESQUEMA_DOS_MODELOS
from .sessao_teste import abrir_sessao
from .test_d2_rotina import _headers, _new_id, _new_institution, _new_link, _new_user
from .test_d3_admissao import _client
from .test_d3_admissao_migration import _connection, _migrate, _ref, _url
from src.application import fase3a
from src.application.security import APLICAR_KATZ, ato_clinico, chaves_derivadas, vedada_ao_perfil
from src.infrastructure import models as m

PERFIS = tuple(fase3a.PERFIS_PADRAO_ILPI)
X = "00000000-0000-0000-0000-000000000000"
KATZ = {"residente_id": X, "tipo": "Katz", "data": "2026-12-01T10:00:00-03:00"}

# (linha da matriz, método, rota, corpo, permitidos, proibidos)
MATRIZ = [
    ("criar prescrição", "post", "/api/prescricoes/", {}, {"medico"},
     {"enfermagem", "responsavel_tecnico", "fisioterapeuta", "nutricionista", "cuidador", "ilpi_admin"}),
    ("ativar prescrição", "post", f"/api/prescricoes/{X}/ativar", {}, {"medico"},
     {"enfermagem", "responsavel_tecnico", "ilpi_admin"}),
    ("substituir prescrição", "post", f"/api/prescricoes/{X}/substituir", {}, {"medico"},
     {"enfermagem", "responsavel_tecnico", "ilpi_admin"}),
    ("suspender prescrição", "post", f"/api/prescricoes/{X}/suspender", {}, {"medico"},
     {"enfermagem", "responsavel_tecnico", "ilpi_admin"}),
    ("encerrar prescrição", "post", f"/api/prescricoes/{X}/encerrar", {}, {"medico"},
     {"enfermagem", "responsavel_tecnico", "ilpi_admin"}),
    ("cadastrar medicamento", "post", "/api/medicamentos/", {}, {"enfermagem"}, {"cuidador"}),
    ("registrar dose", "post", "/api/administracoes/", {}, {"enfermagem", "responsavel_tecnico"},
     {"cuidador", "ilpi_admin"}),
    ("registrar sinais vitais", "post", "/api/sinais-vitais/", {}, {"enfermagem", "cuidador", "responsavel_tecnico"},
     {"ilpi_admin", "administrativo"}),
    ("registrar evolução", "post", "/api/multidisciplinar/enfermagem",
     {"residente_id": X, "ocorrido_em": "2026-12-01T10:00:00-03:00", "evolucao": "Evolução de teste"}, {"enfermagem"},
     {"ilpi_admin", "administrativo"}),
    ("aplicar Katz", "post", "/api/avaliacoes/", KATZ,
     {"enfermagem", "responsavel_tecnico", "medico", "psicologo"},
     {"fisioterapeuta", "nutricionista", "ilpi_admin", "administrativo"}),
    ("confirmar grau", "post", "/api/graus-dependencia/", {}, {"responsavel_tecnico"},
     {"enfermagem", "fisioterapeuta", "nutricionista", "ilpi_admin"}),
    ("estornar registro clínico", "post", f"/api/sinais-vitais/{X}/estornar", {}, {"enfermagem", "responsavel_tecnico"},
     {"ilpi_admin"}),
    ("revisar PAIS", "post", f"/api/planos-cuidados/{X}/revisar", {}, {"responsavel_tecnico"},
     {"enfermagem", "fisioterapeuta", "cuidador", "ilpi_admin"}),
    ("aprovar PAIS", "post", f"/api/planos-cuidados/{X}/aprovar", {}, {"responsavel_tecnico"},
     {"enfermagem", "fisioterapeuta", "cuidador", "ilpi_admin"}),
    ("validar documento", "post", f"/api/documentos/{X}/validar", {}, {"ilpi_admin"}, {"administrativo"}),
    ("abrir auditoria", "get", "/api/auditoria/", None, {"ilpi_admin"}, {"responsavel_tecnico", "enfermagem"}),
    ("acesso clínico", "get", "/api/sinais-vitais/", None, {"enfermagem"}, {"administrativo"}),
    # S6.3 (#465, D7): balanço hídrico.
    ("registrar balanço hídrico", "post", "/api/balanco-hidrico/registros", {},
     {"cuidador", "enfermagem", "responsavel_tecnico"}, {"medico", "nutricionista", "ilpi_admin", "administrativo"}),
    ("corrigir balanço hídrico", "post", f"/api/balanco-hidrico/registros/{X}/estornar", {},
     {"enfermagem", "responsavel_tecnico"}, {"cuidador", "ilpi_admin"}),
    ("fechar balanço hídrico", "post", "/api/balanco-hidrico/fechamentos", {},
     {"enfermagem", "responsavel_tecnico"}, {"cuidador", "medico", "nutricionista", "ilpi_admin", "administrativo"}),
    ("ver balanço hídrico", "get", f"/api/balanco-hidrico/residentes/{X}", None,
     {"cuidador", "enfermagem", "responsavel_tecnico", "medico", "nutricionista", "ilpi_admin"}, {"administrativo"}),
]


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def api_db(request, tmp_path):
    ref = _ref(request, tmp_path)
    migrar_de_modelo(_url(ref), ESQUEMA_DOS_MODELOS)
    return ref


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def migration_db(request, tmp_path):
    return _ref(request, tmp_path)


async def _ilpi_e_equipe(db):
    ilpi = _new_institution("ILPI 379")
    db.add(ilpi)
    await db.flush()
    await fase3a.provisionar_perfis_padrao(db, ilpi.id, None, None)
    await db.flush()
    equipe = {}
    for chave in PERFIS:
        perfil = (await db.scalars(select(m.Perfil).where(m.Perfil.ilpi_id == ilpi.id, m.Perfil.chave == chave))).one()
        user = _new_user(nome=f"Pessoa {chave}")
        db.add(user)
        await db.flush()
        db.add_all([m.Funcionario(id=_new_id(), ilpi_id=ilpi.id, usuario_id=user.id, nome=user.nome, situacao="ativo"),
                    _new_link(user.id, perfil.id, ilpi.id)])
        await db.flush()
        await abrir_sessao(db, user)
        equipe[chave] = user
    await db.commit()
    return ilpi, equipe


async def _negativas(db, user_id):
    linhas = (await db.scalars(select(m.Auditoria).where(m.Auditoria.acao == "acesso.negado",
                                                         m.Auditoria.usuario_id == user_id))).all()
    return [json.loads(a.valores_posteriores) for a in linhas]


@pytest.mark.parametrize("linha", MATRIZ, ids=[linha[0] for linha in MATRIZ])
def test_linha_da_matriz(api_db, linha):
    nome, metodo, rota, corpo, permitidos, proibidos = linha

    async def operation(client, db):
        ilpi, equipe = await _ilpi_e_equipe(db)
        for chave in sorted(permitidos | proibidos):
            user = equipe[chave]
            kwargs = {"headers": _headers(user, ilpi_id=ilpi.id)}
            if corpo is not None:
                kwargs["json"] = corpo
            r = await getattr(client, metodo)(rota, **kwargs)
            if chave in permitidos:
                assert r.status_code != 403, f"{nome}: {chave} deveria passar ({r.text})"
            else:
                assert r.status_code == 403, f"{nome}: {chave} deveria receber 403 ({r.status_code} {r.text})"
                negativas = await _negativas(db, user.id)
                assert negativas, f"{nome}: 403 de {chave} sem registro na auditoria"
                ultima = negativas[-1]
                assert ultima["perfil"] == chave and ultima["permissao"]
                if ultima["rota"] is not None:
                    assert ultima["rota"] == rota
    asyncio.run(_client(api_db, operation))


def test_menu_le_a_mesma_matriz(api_db):
    """`/auth/permissoes` (o que o menu e os botões leem) já vem sem o vedado."""
    async def operation(client, db):
        ilpi, equipe = await _ilpi_e_equipe(db)
        chaves = {}
        for chave, user in equipe.items():
            r = await client.get("/api/auth/permissoes", headers=_headers(user, ilpi_id=ilpi.id))
            assert r.status_code == 200, r.text
            chaves[chave] = set(r.json()["permissoes"])
        assert not {c for c in chaves["ilpi_admin"] if ato_clinico(c)}
        assert {"sinais_vitais:ler", "prescricoes:ler", "auditoria:ler", "funcionarios:criar"} <= chaves["ilpi_admin"]
        assert {"prescricoes:criar", "prescricoes:atualizar"} <= chaves["medico"]
        for perfil in ("enfermagem", "responsavel_tecnico"):
            assert "prescricoes:ler" in chaves[perfil] and not {"prescricoes:criar", "prescricoes:atualizar"} & chaves[perfil]
        assert "avaliacoes:aplicar_katz" in chaves["enfermagem"]
        assert "avaliacoes:criar" in chaves["fisioterapeuta"] and "avaliacoes:aplicar_katz" not in chaves["fisioterapeuta"]
    asyncio.run(_client(api_db, operation))


def test_excecao_a_concessao_automatica_do_gestor(api_db):
    """Chave clínica concedida ao Gestor no banco (como a R2 da 047 faria) não vale."""
    async def operation(client, db):
        ilpi, equipe = await _ilpi_e_equipe(db)
        nova = m.Permissao(id=_new_id(), modulo="sinais_vitais", acao="validar", chave="sinais_vitais:validar")
        db.add(nova)
        await db.flush()
        for perfil in (await db.scalars(select(m.Perfil).where(m.Perfil.chave == "ilpi_admin"))).all():
            db.add(m.PerfilPermissao(perfil_id=perfil.id, permissao_id=nova.id))
            for chave in ("sinais_vitais:criar", "prescricoes:criar"):
                pid = (await db.scalars(select(m.Permissao.id).where(m.Permissao.chave == chave))).one()
                db.add(m.PerfilPermissao(perfil_id=perfil.id, permissao_id=pid))
        await db.commit()
        h = _headers(equipe["ilpi_admin"], ilpi_id=ilpi.id)
        chaves = set((await client.get("/api/auth/permissoes", headers=h)).json()["permissoes"])
        assert not {"sinais_vitais:validar", "sinais_vitais:criar", "prescricoes:criar"} & chaves
        assert (await client.post("/api/sinais-vitais/", headers=h, json={})).status_code == 403
        assert (await client.post("/api/prescricoes/", headers=h, json={})).status_code == 403
    asyncio.run(_client(api_db, operation))


def test_editor_de_perfis_recusa_chave_vedada(api_db):
    async def operation(client, db):
        ilpi, equipe = await _ilpi_e_equipe(db)
        enf = (await db.scalars(select(m.Perfil).where(m.Perfil.ilpi_id == ilpi.id, m.Perfil.chave == "enfermagem"))).one()
        atuais = set((await db.scalars(select(m.Permissao.chave).join(
            m.PerfilPermissao, m.PerfilPermissao.permissao_id == m.Permissao.id).where(
                m.PerfilPermissao.perfil_id == enf.id))).all())
        h = _headers(equipe["ilpi_admin"], ilpi_id=ilpi.id)
        r = await client.put(f"/api/perfis/{enf.id}/permissoes", headers=h,
                             json={"permissoes": sorted(atuais | {"prescricoes:criar"})})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "PERMISSAO_VEDADA_AO_PERFIL", r.text
        # Sem a vedada, a edição segue normal.
        r = await client.put(f"/api/perfis/{enf.id}/permissoes", headers=h, json={"permissoes": sorted(atuais)})
        assert r.status_code == 200, r.text
    asyncio.run(_client(api_db, operation))


def test_regra_da_matriz():
    assert vedada_ao_perfil("ilpi_admin", "sinais_vitais:criar")
    assert vedada_ao_perfil("ilpi_admin", "multidisciplinar.psicologia:registrar")
    assert vedada_ao_perfil("ilpi_admin", "avaliacoes:aplicar_katz")
    assert not vedada_ao_perfil("ilpi_admin", "sinais_vitais:ler")
    assert not vedada_ao_perfil("ilpi_admin", "medicamentos:criar")  # catálogo, não ato na residente
    assert not vedada_ao_perfil("ilpi_admin", "pia:registrar")  # P25: permissões do PIA não mudam
    assert vedada_ao_perfil("enfermagem", "prescricoes:criar") and not vedada_ao_perfil("medico", "prescricoes:criar")
    assert vedada_ao_perfil("fisioterapeuta", "avaliacoes:aplicar_katz")
    assert not vedada_ao_perfil("perfil_da_casa", "prescricoes:criar")  # perfil criado pela ILPI: decisão dela
    # S6.3 (#465, D7): fechar o balanço é da Enfermagem e do RT; o Gestor só lê.
    for perfil in ("cuidador", "medico", "fisioterapeuta", "nutricionista", "psicologo", "assistente_social", "ilpi_admin"):
        assert vedada_ao_perfil(perfil, "balanco_hidrico:fechar"), perfil
    assert not vedada_ao_perfil("enfermagem", "balanco_hidrico:fechar")
    assert not vedada_ao_perfil("responsavel_tecnico", "balanco_hidrico:fechar")
    assert vedada_ao_perfil("ilpi_admin", "balanco_hidrico:registrar") and not vedada_ao_perfil("ilpi_admin", "balanco_hidrico:ler")
    assert not vedada_ao_perfil("cuidador", "balanco_hidrico:registrar")
    # P12: aplica a Katz quem cria avaliação, menos Fisio, Nutri e Gestor (chave derivada).
    assert chaves_derivadas("enfermagem", {"avaliacoes:criar"}) == {APLICAR_KATZ}
    assert chaves_derivadas("perfil_da_casa", {"avaliacoes:criar"}) == {APLICAR_KATZ}
    assert not chaves_derivadas("fisioterapeuta", {"avaliacoes:criar"})
    assert not chaves_derivadas("nutricionista", {"avaliacoes:criar"})
    assert not chaves_derivadas("ilpi_admin", {"avaliacoes:criar"})
    assert not chaves_derivadas("enfermagem", {"avaliacoes:ler"})


# ----------------------------------------------------------------- migration ----

async def _chaves_por_perfil(connection):
    linhas = (await connection.execute(text(
        "SELECT pf.chave, p.chave FROM perfil_permissoes pp JOIN permissoes p ON p.id = pp.permissao_id "
        "JOIN perfis pf ON pf.id = pp.perfil_id WHERE pf.ilpi_id IS NULL"))).all()
    out = {}
    for perfil, chave in linhas:
        out.setdefault(perfil, set()).add(chave)
    return out


def test_051_banco_coerente_e_downgrade(migration_db):
    def ler():
        out = {}

        async def op(connection):
            out.update(await _chaves_por_perfil(connection))
        asyncio.run(_connection(migration_db, op))
        return out

    _migrate(migration_db, "050_faixa_seguranca_perfis")
    na_050 = ler()
    assert "sinais_vitais:criar" in na_050["ilpi_admin"] and "prescricoes:criar" in na_050["enfermagem"]

    _migrate(migration_db, "051_matriz_permissoes")
    na_051 = ler()
    for perfil, chaves in na_051.items():
        assert not {c for c in chaves if vedada_ao_perfil(perfil, c)}, perfil
    assert not any("avaliacoes:aplicar_katz" in c for c in na_051.values())  # derivada, sem catálogo
    assert na_051["ilpi_admin"] >= {"sinais_vitais:ler", "auditoria:ler", "medicamentos:criar"}

    _migrate(migration_db, "050_faixa_seguranca_perfis", command="downgrade")
    assert ler() == na_050
