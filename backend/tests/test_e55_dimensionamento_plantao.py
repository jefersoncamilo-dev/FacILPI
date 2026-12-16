"""Pós-QA E5.5 (D60): quem está de plantão conta como escalado no dimensionamento.

Aceite (6.8 do QA): a Rosa, categorizada como Cuidadora e de plantão, sem
escala prevista, deixa o quadro em "Faltam 0" e sem alerta. Sem categoria, ela
segue não contando e aparece como "sem categoria" (a categoria é a da ficha
única, a mesma tabela que o quadro ajusta). Regra sem valor padrão (P28).
"""
from datetime import datetime, timezone

from .test_362_dimensionamento import (  # noqa: F401
    LER, URL_DIA, _funcionario, _regra_minima, _run, _turno_em_curso, api_db,
)
from .test_alertas_gestor import _alertas, _gestor, _por_regra
from .test_d2_rotina import _new_id
from src.infrastructure import models as m


async def _plantao(db, ilpi_id, func, turno_id, autor_id):
    p = m.Plantao(id=_new_id(), ilpi_id=ilpi_id, funcionario_id=func.id, turno_id=turno_id,
                  inicio_em=datetime.now(timezone.utc), situacao="em_andamento", iniciado_por=autor_id)
    db.add(p)
    await db.commit()
    return p


def test_rosa_de_plantao_e_categorizada_conta_e_o_alerta_some(api_db):
    async def op(client, db):
        ilpi, gestor, h = await _gestor(db, "ILPI Rosa", permissions=LER | {"alertas:ler"})
        turno = await _turno_em_curso(db, ilpi.id)
        await _regra_minima(db, ilpi.id, gestor.id, [turno.id])

        # De plantão sem categoria: não conta, aparece como sem categoria, alerta segue.
        rosa = await _funcionario(db, ilpi.id, "Rosa")
        await db.commit()
        plantao = await _plantao(db, ilpi.id, rosa, turno.id, gestor.id)
        item = (await client.get(URL_DIA, headers=h)).json()["itens"][0]
        assert (item["escalados"], item["sem_categoria"], item["faltam"], item["presentes"]) == (0, 1, 1, 1)
        assert len(_por_regra(await _alertas(client, h), "escala_insuficiente")) == 1

        # Categoria da ficha (Cuidadora): conta como escalada; faltam 0 e sem alerta.
        db.add(m.FuncionarioCategoria(funcionario_id=rosa.id, ilpi_id=ilpi.id, categoria="cuidador", atualizado_por=gestor.id))
        await db.commit()
        item = (await client.get(URL_DIA, headers=h)).json()["itens"][0]
        assert (item["escalados"], item["sem_categoria"], item["faltam"], item["situacao"]) == (1, 0, 0, "suficiente")
        assert _por_regra(await _alertas(client, h), "escala_insuficiente") == []

        # Plantão iniciado sem turno também conta no turno em curso; uma vez por pessoa.
        plantao.turno_id = None
        await db.commit()
        item = (await client.get(URL_DIA, headers=h)).json()["itens"][0]
        assert (item["escalados"], item["faltam"]) == (1, 0)

        # Plantão encerrado deixa de contar.
        plantao.situacao, plantao.fim_em, plantao.encerrado_por = "encerrado", datetime.now(timezone.utc), gestor.id
        await db.commit()
        item = (await client.get(URL_DIA, headers=h)).json()["itens"][0]
        assert (item["escalados"], item["faltam"]) == (0, 1)
    _run(api_db, op)


def test_plantao_de_outra_ilpi_nao_conta(api_db):
    async def op(client, db):
        ilpi, gestor, h = await _gestor(db, "ILPI A", permissions=LER)
        outra, gestor_b, _ = await _gestor(db, "ILPI B", permissions=LER)
        turno = await _turno_em_curso(db, ilpi.id)
        await _regra_minima(db, ilpi.id, gestor.id, [turno.id])
        alheia = await _funcionario(db, outra.id, "De outra ILPI", "cuidador")
        await db.commit()
        # Plantão sem turno (o caso que conta no turno em curso) de outra ILPI.
        await _plantao(db, outra.id, alheia, None, gestor_b.id)
        item = (await client.get(URL_DIA, headers=h)).json()["itens"][0]
        assert (item["escalados"], item["faltam"]) == (0, 1)
    _run(api_db, op)
