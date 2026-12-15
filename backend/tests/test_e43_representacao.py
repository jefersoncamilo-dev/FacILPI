"""Pós-QA E4.3 (D3; P20): responsável, representação legal e curatela.

Aceite: a Assistente Social cadastra e anexa o termo sem pedir ajuda a outro
perfil; troca de curador mantém o histórico; o Cuidador vê quem responde, mas
não o número do processo, nem pela API. Processo, vara e documentos só para
Serviço Social, RT e Gestor (``representacao_legal:ler_detalhes``)."""
import asyncio

import pytest

from src import main
from .test_379_matriz_permissoes import migration_db  # noqa: F401
from .test_d4_prontuario import (  # noqa: F401
    _create_ilpi_user, _create_residente, _headers, _new_inst, _with_client, prontuario_db,
)

PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n%%EOF\n"
# Espelham os templates depois da 056 (o teste de migration confere os templates).
ASSISTENTE_SOCIAL = {"residentes:ler", "familiares:ler", "familiares:criar", "documentos:ler", "documentos:criar",
                     "documentos:anexar", "representacao_legal:ler", "representacao_legal:ler_detalhes",
                     "representacao_legal:registrar"}
CUIDADOR = {"residentes:ler", "representacao_legal:ler"}
ADMINISTRATIVO = {"residentes:ler", "documentos:ler", "documentos:criar", "documentos:anexar", "documentos:atualizar",
                  "representacao_legal:ler"}


@pytest.fixture(autouse=True)
def upload_root(tmp_path, monkeypatch):
    root = (tmp_path / "uploads").resolve()
    root.mkdir()
    monkeypatch.setattr(main, "UPLOAD_ROOT", root)
    return root


def _url(rid):
    return f"/api/residentes/{rid}/representacao-legal"


async def _cenario(db):
    ilpi = _new_inst()
    ss = await _create_ilpi_user(db, ilpi, permissions=ASSISTENTE_SOCIAL, profile_key="assistente_social")
    cuidador = await _create_ilpi_user(db, ilpi, permissions=CUIDADOR, profile_key="cuidador")
    adm = await _create_ilpi_user(db, ilpi, permissions=ADMINISTRATIVO, profile_key="administrativo")
    res = await _create_residente(db, ilpi.id)
    await db.commit()
    return ilpi, res, _headers(ss, ilpi_id=ilpi.id), _headers(cuidador, ilpi_id=ilpi.id), _headers(adm, ilpi_id=ilpi.id)


async def _familiar(client, h, rid, nome):
    r = await client.post("/api/familiares/", headers=h, json={"residente_id": rid, "nome": nome, "parentesco": "Filha"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_assistente_social_cadastra_anexa_e_troca_curador_com_historico(prontuario_db):
    async def op(client, db):
        _, res, h_ss, _, _ = await _cenario(db)
        filha = await _familiar(client, h_ss, res.id, "Maria Filha")
        filho = await _familiar(client, h_ss, res.id, "João Filho")

        # Anexa o termo sozinha: cria o documento (grafia livre vira o rótulo do catálogo) e envia o arquivo.
        d = await client.post("/api/documentos/", headers=h_ss,
                              json={"residente_id": res.id, "tipo": "termo ou certidao de curatela"})
        assert d.status_code == 201, d.text
        assert d.json()["tipo"] == "Termo ou certidão de curatela"
        doc = d.json()["id"]
        r = await client.post(f"/api/documentos/{doc}/arquivo", headers=h_ss,
                              files={"file": ("termo.pdf", PDF, "application/pdf")})
        assert r.status_code == 201, r.text

        r = await client.post(_url(res.id), headers=h_ss, json={
            "situacao": "tem", "curador_familiar_id": filha, "responde_acompanhamento": True,
            "responde_beneficios": True, "responde_bancario": True, "data_decisao": "2024-05-10",
            "vara_comarca": "2ª Vara de Família de Campinas", "numero_processo": "0001234-55.2024.8.26.0114",
            "documento_id": doc})
        assert r.status_code == 201, r.text
        primeira = r.json()
        assert primeira["curador"]["nome"] == "Maria Filha"
        assert primeira["detalhes"]["numero_processo"] == "0001234-55.2024.8.26.0114"
        assert primeira["detalhes"]["documento"]["arquivo_presente"] is True

        # Troca de curador: a anterior é encerrada e a nova aponta para ela.
        r = await client.post(_url(res.id), headers=h_ss, json={
            "situacao": "tem", "curador_familiar_id": filho, "responde_acompanhamento": True, "acompanha_saude": True})
        assert r.status_code == 201, r.text
        segunda = r.json()
        assert segunda["substitui_id"] == primeira["id"]

        lido = (await client.get(_url(res.id), headers=h_ss)).json()
        assert lido["detalhes_visiveis"] is True
        assert lido["vigente"]["id"] == segunda["id"]
        assert lido["vigente"]["responde"] == {"acompanhamento": True, "beneficios": False, "bancario": False,
                                               "saude": True}
        antiga = next(i for i in lido["historico"] if i["id"] == primeira["id"])
        assert antiga["registro"] == "encerrada" and antiga["encerrado_em"] and antiga["encerrado_por_nome"]
        assert antiga["detalhes"]["numero_processo"] == "0001234-55.2024.8.26.0114"
    asyncio.run(_with_client(prontuario_db, op))


def test_cuidador_ve_quem_responde_mas_nao_o_processo_nem_pela_api(prontuario_db):
    async def op(client, db):
        _, res, h_ss, h_cuid, h_adm = await _cenario(db)
        filha = await _familiar(client, h_ss, res.id, "Maria Filha")
        doc = (await client.post("/api/documentos/", headers=h_ss,
                                 json={"residente_id": res.id, "tipo": "Decisão judicial"})).json()["id"]
        assert (await client.post(f"/api/documentos/{doc}/arquivo", headers=h_ss,
                                  files={"file": ("decisao.pdf", PDF, "application/pdf")})).status_code == 201
        comum = (await client.post("/api/documentos/", headers=h_adm, json={"residente_id": res.id, "tipo": "RG"})).json()["id"]
        r = await client.post(_url(res.id), headers=h_ss, json={
            "situacao": "tem", "curador_familiar_id": filha, "responde_bancario": True,
            "numero_processo": "0009999-11.2023.8.26.0001", "vara_comarca": "Vara Secreta",
            "observacoes": "Detalhe sensível", "documento_id": doc})
        assert r.status_code == 201, r.text

        r = await client.get(_url(res.id), headers=h_cuid)
        assert r.status_code == 200, r.text
        corpo = r.json()
        assert corpo["detalhes_visiveis"] is False
        assert corpo["vigente"]["curador"]["nome"] == "Maria Filha"
        assert corpo["vigente"]["responde"]["bancario"] is True
        assert corpo["vigente"]["detalhes"] is None
        for sensivel in ("0009999", "Vara Secreta", "Detalhe sensível", doc):
            assert sensivel not in r.text

        # Cuidador não registra.
        assert (await client.post(_url(res.id), headers=h_cuid, json={"situacao": "nao_tem"})).status_code == 403

        # Quem tem documentos mas não os detalhes (Administrativo) não vê o documento da representação.
        lista = await client.get(f"/api/documentos/?residente_id={res.id}", headers=h_adm)
        assert lista.status_code == 200, lista.text
        assert [d["id"] for d in lista.json()] == [comum]
        for metodo, caminho in (("GET", f"/api/documentos/{doc}"), ("GET", f"/api/documentos/{doc}/arquivo")):
            assert (await client.request(metodo, caminho, headers=h_adm)).status_code == 404
        assert (await client.put(f"/api/documentos/{doc}", headers=h_adm, json={"numero": "x"})).status_code == 404
        # Nem cadastra documento desse tipo, nem transforma um comum nele.
        for tipo in ("Procuração", "PROCURACAO", " laudo de deficiencia "):
            r = await client.post("/api/documentos/", headers=h_adm, json={"residente_id": res.id, "tipo": tipo})
            assert r.status_code == 403, (tipo, r.text)
        assert (await client.put(f"/api/documentos/{comum}", headers=h_adm,
                                 json={"tipo": "Procuração"})).status_code == 403
        # A Assistente Social vê os dois.
        lista = await client.get(f"/api/documentos/?residente_id={res.id}", headers=h_ss)
        assert {d["id"] for d in lista.json()} == {doc, comum}
    asyncio.run(_with_client(prontuario_db, op))


def test_rt_registra_e_central_nao_nomeia_documento_restrito(prontuario_db):
    """Revisão do PO (Etapa 4): o RT também registra a representação (o Administrativo
    só lê) e a Central de alertas não nomeia o documento de representação para quem não
    vê os detalhes: só a pendência genérica."""
    async def op(client, db):
        ilpi, res, h_ss, _, h_adm = await _cenario(db)
        rt = await _create_ilpi_user(db, ilpi, profile_key="responsavel_tecnico", permissions={
            "residentes:ler", "familiares:ler", "documentos:ler", "alertas:ler", "representacao_legal:ler",
            "representacao_legal:ler_detalhes", "representacao_legal:registrar"})
        # Lê a Central e documentos, sem os detalhes da representação (perfil da casa).
        gestao = await _create_ilpi_user(db, ilpi, profile_key="recepcao_da_casa",
                                         permissions=ADMINISTRATIVO | {"alertas:ler"})
        await db.commit()
        h_rt, h_gestao = _headers(rt, ilpi_id=ilpi.id), _headers(gestao, ilpi_id=ilpi.id)
        filha = await _familiar(client, h_ss, res.id, "Maria Filha")

        assert (await client.post(_url(res.id), headers=h_adm, json={"situacao": "nao_tem"})).status_code == 403
        r = await client.post(_url(res.id), headers=h_rt, json={"situacao": "tem", "curador_familiar_id": filha,
                                                                "responde_acompanhamento": True})
        assert r.status_code == 201, r.text

        for tipo in ("Termo ou certidão de curatela", "RG"):
            r = await client.post("/api/documentos/", headers=h_ss, json={
                "residente_id": res.id, "tipo": tipo, "validade": "2020-01-01"})
            assert r.status_code == 201, r.text

        def vencidos(payload):
            return sorted(a["titulo"] for a in payload["alertas"] if a["regra"] == "documento_vencido")

        sem_detalhes = await client.get("/api/central-alertas/", headers=h_gestao)
        assert sem_detalhes.status_code == 200, sem_detalhes.text
        assert vencidos(sem_detalhes.json()) == ["Documento vencido", "Documento vencido: RG"]
        assert "curatela" not in sem_detalhes.text.lower()
        com_detalhes = (await client.get("/api/central-alertas/", headers=h_rt)).json()
        assert vencidos(com_detalhes) == ["Documento vencido: RG", "Documento vencido: Termo ou certidão de curatela"]
    asyncio.run(_with_client(prontuario_db, op))


def test_registro_coerente_e_do_mesmo_residente(prontuario_db):
    async def op(client, db):
        ilpi, res, h_ss, _, _ = await _cenario(db)
        outro = await _create_residente(db, ilpi.id, nome="Outro")
        await db.commit()
        de_outro = await _familiar(client, h_ss, outro.id, "Parente de outro")
        comum = (await client.post("/api/documentos/", headers=h_ss, json={"residente_id": res.id, "tipo": "RG"})).json()["id"]
        filha = await _familiar(client, h_ss, res.id, "Maria Filha")
        casos = [
            {"situacao": "tem"},  # sem curador
            {"situacao": "tem", "curador_familiar_id": de_outro},
            {"situacao": "nao_tem", "numero_processo": "123"},
            {"situacao": "nao_informado", "responde_bancario": True},
            {"situacao": "em_processo", "data_decisao": "2999-01-01"},
            {"situacao": "tem", "curador_familiar_id": filha, "documento_id": comum},  # documento que não é de representação
            {"situacao": "tem", "curador_familiar_id": filha, "ilpi_id": "x"},  # campo desconhecido
        ]
        for payload in casos:
            r = await client.post(_url(res.id), headers=h_ss, json=payload)
            assert r.status_code == 422, (payload, r.text)
        # Em processo sem curador definido é válido; não tem também.
        for payload in ({"situacao": "em_processo", "observacoes": "Pedido protocolado"}, {"situacao": "nao_tem"}):
            assert (await client.post(_url(res.id), headers=h_ss, json=payload)).status_code == 201
        lido = (await client.get(_url(res.id), headers=h_ss)).json()
        assert [i["registro"] for i in lido["historico"]].count("vigente") == 1
        # Outra ILPI não enxerga o residente.
        ilpi2 = _new_inst("Outra ILPI")
        ss2 = await _create_ilpi_user(db, ilpi2, permissions=ASSISTENTE_SOCIAL, profile_key="assistente_social")
        await db.commit()
        assert (await client.get(_url(res.id), headers=_headers(ss2, ilpi_id=ilpi2.id))).status_code == 404
    asyncio.run(_with_client(prontuario_db, op))


def test_056_concede_por_perfil_e_downgrade_preserva_historico(migration_db):
    from sqlalchemy import text
    from .test_d3_admissao_migration import _connection, _migrate
    _migrate(migration_db, "056_representacao_legal")
    chaves = {}

    async def ler(conn):
        rows = await conn.execute(text(
            "SELECT pf.chave, p.chave FROM perfil_permissoes pp JOIN perfis pf ON pf.id = pp.perfil_id "
            "JOIN permissoes p ON p.id = pp.permissao_id WHERE pf.ilpi_id IS NULL"))
        for perfil, chave in rows:
            chaves.setdefault(perfil, set()).add(chave)
    asyncio.run(_connection(migration_db, ler))
    rl = lambda perfil: {c for c in chaves.get(perfil, set()) if c.startswith("representacao_legal:")}  # noqa: E731
    assert rl("assistente_social") == {"representacao_legal:ler", "representacao_legal:ler_detalhes",
                                       "representacao_legal:registrar"}
    assert {"documentos:criar", "documentos:anexar"} <= chaves["assistente_social"]
    # Revisão do PO (Etapa 4): o RT também registra; o Administrativo só lê.
    assert rl("responsavel_tecnico") == {"representacao_legal:ler", "representacao_legal:ler_detalhes",
                                         "representacao_legal:registrar"}
    assert rl("ilpi_admin") == {"representacao_legal:ler", "representacao_legal:ler_detalhes",
                                "representacao_legal:registrar"}
    for perfil in ("cuidador", "administrativo", "enfermagem", "medico", "nutricionista", "psicologo"):
        assert rl(perfil) == {"representacao_legal:ler"}, perfil

    async def gravar(conn):
        await conn.execute(text("INSERT INTO instituicoes (id, razao_social, situacao) VALUES ('i056', 'ILPI 056', 'ATIVA')"))
        await conn.execute(text("INSERT INTO residentes (id, instituicao_id, nome, data_nascimento) VALUES ('r056', 'i056', 'R', '1940-01-01')"))
        await conn.execute(text("INSERT INTO users (id, nome, email, password_hash, ativo) "
                                "VALUES ('u056', 'U', 'u056@example.com', 'x', true)"))
        await conn.execute(text("INSERT INTO representacoes_legais (id, ilpi_id, residente_id, situacao, registro, criado_por) "
                                "VALUES ('rl1', 'i056', 'r056', 'nao_informado', 'vigente', 'u056')"))
    asyncio.run(_connection(migration_db, gravar))
    _migrate(migration_db, "055_requisitos_admissao", command="downgrade", success=False)

    async def apagar(conn):
        await conn.execute(text("DELETE FROM representacoes_legais"))
    asyncio.run(_connection(migration_db, apagar))
    _migrate(migration_db, "055_requisitos_admissao", command="downgrade")

    async def conferir(conn):
        ss = (await conn.execute(text(
            "SELECT p.chave FROM perfil_permissoes pp JOIN perfis pf ON pf.id = pp.perfil_id "
            "JOIN permissoes p ON p.id = pp.permissao_id WHERE pf.chave = 'assistente_social' AND pf.ilpi_id IS NULL"))).scalars().all()
        assert not {"documentos:criar", "documentos:anexar"} & set(ss)
        assert not [c for c in ss if c.startswith("representacao_legal")]
    asyncio.run(_connection(migration_db, conferir))
    _migrate(migration_db, "056_representacao_legal")
