"""#367: perfis padrao em toda ILPI, Gestor/Administrador completo e permissoes por funcao.

Decisoes aprovadas em 09/12/2026 (PLAN perfis padrao, D1/D2/D3/D5/D6 e R1-R3):

- R2: o template ``ilpi_admin`` e todos os clones recebem toda chave concedivel
  em escopo ILPI (lista explicita abaixo). Reverte a decisao #15 (034, D3 =
  opcao B): as escritas clinicas voltam ao administrador. Fora dele, por
  definicao (``security.PERMISSOES_NAO_CONCEDIVEIS_ILPI``): acoes so-globais de
  ``ilpis``, ``portal_familia:ler`` e ``tarefas:*``. Chave nova em migration
  futura deve ser concedida ao ``ilpi_admin`` (template e clones); o teste
  ``test_367_perfis_padrao`` falha se faltar.
- R3: acrescimos por funcao, so acrescimos, templates e clones existentes por
  chave (padrao 031/040/043). Nada e retirado de ninguem.
- D2: cada ILPI existente ganha o clone que falta dos 10 perfis padrao, copiado
  do template ja atualizado. Clone existente nunca e alterado alem dos
  acrescimos acima. Cada clone criado aqui gera ``perfil.clonado`` na auditoria
  com ``origem = 047``.
- D6 (dados): descricoes legiveis e acentuadas no catalogo. O downgrade nao
  restaura os textos antigos (apresentacao, sem efeito de acesso).

Downgrade: retira os acrescimos de R2/R3 dos perfis dessas chaves e apaga os
clones criados aqui que continuem sem nenhum vinculo de usuario; recusa se
algum deles ja tiver vinculo.

Revision ID: 047_perfis_padrao
Revises: 046_dimensionamento
"""

import json
import uuid
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "047_perfis_padrao"
down_revision: Union[str, None] = "046_dimensionamento"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ORIGEM = "047"

# Copia literal de fase3a.PERFIS_PADRAO_ILPI: migration nao importa a aplicacao.
PERFIS_PADRAO = (
    "ilpi_admin", "administrativo", "cuidador", "enfermagem", "medico", "responsavel_tecnico",
    "fisioterapeuta", "nutricionista", "psicologo", "assistente_social",
)

MULTI = tuple(f"multidisciplinar.{a}:{x}" for a in ("enfermagem", "fisioterapia", "nutricao", "psicologia",
                                                   "servico_social") for x in ("ler", "registrar"))

# R2: o que o ilpi_admin (template) nao tinha na 046 e e concedivel.
ADMIN = (
    "administracoes:corrigir", "administracoes:criar", "administracoes:ler",
    "alergias:inativar", "alergias:registrar",
    "avaliacoes:atualizar", "avaliacoes:corrigir", "avaliacoes:criar",
    "dimensionamento:gerenciar", "doses_previstas:ler", "estoque:movimentar",
    "execucoes:corrigir", "execucoes:criar", "grau_dependencia:criar",
    "intercorrencias:atualizar", "intercorrencias:corrigir", "intercorrencias:criar",
    "medicamentos:atualizar", "medicamentos:criar", "medicamentos:ler",
    *MULTI,
    "ocorrencias:cancelar", "pia:registrar",
    "planos_cuidados:aprovar", "planos_cuidados:atualizar", "planos_cuidados:criar",
    "planos_cuidados:encerrar", "planos_cuidados:revisar",
    "prescricoes:atualizar", "prescricoes:confirmar_alerta", "prescricoes:criar", "prescricoes:ler",
    "programacoes:atualizar", "programacoes:criar", "programacoes:inativar",
    "sinais_vitais:corrigir", "sinais_vitais:criar",
)

# R3: acrescimos por funcao (rotina da ILPI). Justificativa por linha no PLAN aprovado.
GRANTS = {
    "ilpi_admin": ADMIN,
    "administrativo": (
        "admissoes:ler", "admissoes:criar", "admissoes:atualizar", "admissoes:avancar", "admissoes:cancelar",
        "quartos_leitos:ler", "quartos_leitos:criar", "quartos_leitos:atualizar", "quartos_leitos:inativar",
        "ausencias:ler", "estoque:ler", "agenda:ler", "agenda:gerenciar", "escala:ler",
        "financeiro:ler", "financeiro:gerenciar",
        "funcionarios:ler", "funcionarios:criar", "funcionarios:atualizar",
    ),
    "cuidador": ("grau_dependencia:ler", "sinais_vitais:criar"),
    "enfermagem": (
        "familiares:ler", "quartos_leitos:ler", "ausencias:ler", "ausencias:criar", "ausencias:atualizar",
        "avaliacoes:criar", "grau_dependencia:ler", "doses_previstas:ler",
    ),
    "medico": (
        "ausencias:ler", "grau_dependencia:ler",
        "multidisciplinar.enfermagem:ler", "multidisciplinar.fisioterapia:ler", "multidisciplinar.nutricao:ler",
        "multidisciplinar.psicologia:ler", "multidisciplinar.servico_social:ler",
    ),
    "responsavel_tecnico": (
        "familiares:ler", "admissoes:ler", "admissoes:avancar", "admissoes:concluir", "quartos_leitos:ler",
        "ausencias:ler", "ausencias:criar", "ausencias:atualizar", "sinais_vitais:criar", "administracoes:criar",
        "doses_previstas:ler", "escala:gerenciar", "funcionarios:ler",
    ),
    "fisioterapeuta": ("avaliacoes:ler", "avaliacoes:criar", "grau_dependencia:ler", "planos_cuidados:ler",
                       "alertas:ler", "alertas:assumir"),
    "nutricionista": ("alergias:ler", "avaliacoes:ler", "avaliacoes:criar", "grau_dependencia:ler",
                      "planos_cuidados:ler", "alertas:ler", "alertas:assumir"),
    "psicologo": ("avaliacoes:ler", "avaliacoes:criar", "planos_cuidados:ler", "alertas:ler", "alertas:assumir"),
    "assistente_social": ("familiares:ler", "familiares:criar", "familiares:atualizar", "documentos:ler",
                          "admissoes:ler", "planos_cuidados:ler", "alertas:ler", "alertas:assumir",
                          "portal_familia:publicar"),
}

_MULTI_AREA = {"enfermagem": "Enfermagem", "fisioterapia": "Fisioterapia", "nutricao": "Nutrição",
               "psicologia": "Psicologia", "servico_social": "Serviço Social"}

# D6: descricoes que estavam genericas ou sem acento.
DESCRICOES = {
    "residentes:inativar": "Inativar residente preservando prontuário e histórico.",
    "familiares:inativar": "Inativar familiar preservando o histórico.",
    "administracoes:corrigir": "Estornar e corrigir o registro de administração de dose.",
    "administracoes:criar": "Registrar a administração de dose (administrada, recusada ou omitida).",
    "administracoes:ler": "Ver as doses administradas aos residentes.",
    "admissoes:atualizar": "Editar os dados de uma admissão em andamento.",
    "admissoes:avancar": "Avançar a admissão para a próxima etapa.",
    "admissoes:cancelar": "Cancelar uma admissão, preservando o histórico.",
    "admissoes:concluir": "Concluir a admissão e efetivar a entrada do residente.",
    "admissoes:criar": "Abrir a admissão de um novo residente.",
    "admissoes:ler": "Ver as admissões em andamento e concluídas.",
    "admissoes:reabrir": "Reabrir uma admissão cancelada.",
    "agenda:gerenciar": "Marcar, alterar e cancelar consultas e compromissos dos residentes.",
    "agenda:ler": "Ver a agenda de consultas e compromissos dos residentes.",
    "alertas:assumir": "Assumir, iniciar o atendimento e liberar alertas (a resolução vem da origem).",
    "alertas:ler": "Ver a Central de Alertas (só os alertas dos módulos que a pessoa já pode ver).",
    "dimensionamento:gerenciar": "Gravar nova versão da regra de dimensionamento da equipe.",
    "dimensionamento:ler": "Ver se a escala de cada turno cobre a equipe mínima.",
    "doses_previstas:ler": "Ver as doses previstas de cada residente.",
    "escala:gerenciar": "Organizar áreas, leitos das áreas, turnos e responsáveis.",
    "escala:ler": "Ver áreas, turnos, plantões e quem responde por cada área.",
    "estoque:ler": "Ver saldo por lote, validade e movimentos do estoque.",
    "estoque:movimentar": "Registrar entradas, saídas e ajustes de estoque.",
    "execucoes:corrigir": "Estornar a execução de um cuidado.",
    "execucoes:criar": "Registrar a execução de um cuidado.",
    "execucoes:ler": "Ver os cuidados executados.",
    "financeiro:gerenciar": "Lançar e baixar mensalidades dos residentes.",
    "financeiro:ler": "Ver as mensalidades dos residentes.",
    "intercorrencias:atualizar": "Completar uma intercorrência aberta ou encerrá-la.",
    "intercorrencias:corrigir": "Estornar e substituir uma intercorrência.",
    "intercorrencias:criar": "Registrar uma intercorrência.",
    "intercorrencias:ler": "Ver as intercorrências registradas.",
    "medicamentos:atualizar": "Editar o cadastro de um medicamento.",
    "medicamentos:criar": "Cadastrar um medicamento.",
    "medicamentos:ler": "Ver o cadastro de medicamentos.",
    "ocorrencias:cancelar": "Cancelar um cuidado previsto que ainda não foi feito.",
    "ocorrencias:ler": "Ver os cuidados previstos do dia.",
    "passagem_plantao:ler": "Ver as passagens de plantão.",
    "passagem_plantao:registrar": "Entregar e receber a passagem de plantão.",
    "pia:ler": "Ver o Plano Individual de Atendimento (PIA).",
    "pia:registrar": "Registrar e atualizar o PIA.",
    "planos_cuidados:aprovar": "Aprovar e colocar em vigor o plano de cuidados (PAIS).",
    "planos_cuidados:atualizar": "Editar o rascunho do PAIS e gerar nova versão.",
    "planos_cuidados:criar": "Criar o plano de cuidados (PAIS) de um residente.",
    "planos_cuidados:encerrar": "Encerrar o PAIS vigente.",
    "planos_cuidados:ler": "Ver o plano de cuidados (PAIS).",
    "planos_cuidados:revisar": "Registrar a revisão técnica do PAIS.",
    "plantao:ler": "Ver o Meu Plantão e a rotina do turno.",
    "plantao:registrar": "Iniciar e encerrar o próprio plantão.",
    "portal_familia:ler": "Ver o portal do próprio residente vinculado (familiar).",
    "portal_familia:publicar": "Liberar o portal e publicar recados para a família.",
    "prescricoes:atualizar": "Ativar, suspender ou encerrar uma prescrição.",
    "prescricoes:confirmar_alerta": "Confirmar, com justificativa, alerta de alergia ou duplicidade na prescrição.",
    "prescricoes:criar": "Registrar uma prescrição.",
    "prescricoes:ler": "Ver as prescrições dos residentes.",
    "programacoes:atualizar": "Ajustar os horários de um cuidado programado.",
    "programacoes:criar": "Programar um cuidado do plano.",
    "programacoes:inativar": "Cancelar um cuidado programado.",
    "programacoes:ler": "Ver os cuidados programados.",
    "residentes:estornar_saida": "Estornar uma saída registrada por engano, preservando o registro.",
    "residentes:registrar_saida": "Registrar a saída do residente (óbito, transferência, desligamento, retorno à família).",
    "sinais_vitais:corrigir": "Estornar e substituir um sinal vital.",
    "sinais_vitais:criar": "Registrar sinais vitais.",
    "sinais_vitais:ler": "Ver os sinais vitais dos residentes.",
    "tarefas:atualizar": "Módulo de tarefas ainda não disponível.",
    "tarefas:criar": "Módulo de tarefas ainda não disponível.",
    "tarefas:inativar": "Módulo de tarefas ainda não disponível.",
    "tarefas:ler": "Módulo de tarefas ainda não disponível.",
    **{f"multidisciplinar.{a}:ler": f"Ver os atendimentos de {n}." for a, n in _MULTI_AREA.items()},
    **{f"multidisciplinar.{a}:registrar": f"Registrar e estornar atendimentos de {n}." for a, n in _MULTI_AREA.items()},
}


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("047 suporta somente SQLite e PostgreSQL")
    return bind.dialect.name

# D6: descricoes de perfil com termo tecnico (035). So onde ainda esta o texto original.
PERFIS_DESCRICOES = {
    "nutricionista": ("Atendimentos de nutricao, agenda e PIA.", "Atendimentos de nutrição, agenda e PIA."),
    "assistente_social": ("Atendimentos de servico_social, agenda e PIA.", "Atendimentos de Serviço Social, agenda e PIA."),
}

# Descricoes da 046, restauradas no downgrade: migrations antigas conferem o
# registro original ao reverter (ex.: 022 recusa permissao "adulterada").
DESCRICOES_046 = {
    'familiares:inativar': 'Inativar familiar preservando o histÃ³rico.',
    'residentes:inativar': 'Inativar residente preservando prontuÃ¡rio e histÃ³rico.',
    'administracoes:corrigir': 'Estornar e corrigir administracao na ILPI atual.',
    'administracoes:criar': 'Registrar administracao na ILPI atual.',
    'administracoes:ler': 'Consultar administracoes da ILPI atual.',
    'admissoes:atualizar': 'Admissoes: atualizar na ILPI da sessao; atribuicao explicita S.1.',
    'admissoes:avancar': 'Admissoes: avancar na ILPI da sessao; atribuicao explicita S.1.',
    'admissoes:cancelar': 'Admissoes: cancelar na ILPI da sessao; atribuicao explicita S.1.',
    'admissoes:concluir': 'Admissoes: concluir na ILPI da sessao; atribuicao explicita S.1.',
    'admissoes:criar': 'Admissoes: criar na ILPI da sessao; atribuicao explicita S.1.',
    'admissoes:ler': 'Admissoes: ler na ILPI da sessao; atribuicao explicita S.1.',
    'admissoes:reabrir': 'Admissoes: reabrir na ILPI da sessao; atribuicao explicita S.1.',
    'agenda:gerenciar': 'Gerenciar em agenda na ILPI atual.',
    'agenda:ler': 'Ler em agenda na ILPI atual.',
    'alertas:assumir': 'Assumir, iniciar atendimento e liberar alertas da ILPI atual (a resolucao vem da fonte).',
    'alertas:ler': 'Ver os alertas derivados da ILPI atual (projecao somente leitura).',
    'dimensionamento:gerenciar': 'Gravar nova versao da regra de dimensionamento da ILPI atual.',
    'dimensionamento:ler': 'Ver o dimensionamento da equipe por turno na ILPI atual.',
    'doses_previstas:ler': 'Consultar doses previstas da ILPI atual.',
    'escala:gerenciar': 'Gerir areas operacionais, leitos das areas, turnos e responsabilidades da ILPI atual.',
    'escala:ler': 'Ver areas operacionais, turnos, plantoes e quem responde por cada area na ILPI atual.',
    'estoque:ler': 'Ler em estoque na ILPI atual.',
    'estoque:movimentar': 'Movimentar em estoque na ILPI atual.',
    'execucoes:corrigir': 'Estornar execucao de cuidado na ILPI atual.',
    'execucoes:criar': 'Registrar execucao de cuidado na ILPI atual.',
    'execucoes:ler': 'Consultar execucoes de cuidado da ILPI atual.',
    'financeiro:gerenciar': 'Gerenciar em financeiro na ILPI atual.',
    'financeiro:ler': 'Ler em financeiro na ILPI atual.',
    'intercorrencias:atualizar': 'Corrigir intercorrencia aberta ou encerra-la explicitamente na ILPI atual.',
    'intercorrencias:corrigir': 'Estornar e substituir intercorrencia na ILPI atual.',
    'intercorrencias:criar': 'Criar intercorrencia na ILPI atual.',
    'intercorrencias:ler': 'Consultar intercorrencias da ILPI atual.',
    'medicamentos:atualizar': 'Atualizar medicamento da ILPI atual.',
    'medicamentos:criar': 'Criar medicamento na ILPI atual.',
    'medicamentos:ler': 'Consultar medicamentos da ILPI atual.',
    'multidisciplinar.enfermagem:ler': 'Ler em multidisciplinar.enfermagem na ILPI atual.',
    'multidisciplinar.enfermagem:registrar': 'Registrar em multidisciplinar.enfermagem na ILPI atual.',
    'multidisciplinar.fisioterapia:ler': 'Ler em multidisciplinar.fisioterapia na ILPI atual.',
    'multidisciplinar.fisioterapia:registrar': 'Registrar em multidisciplinar.fisioterapia na ILPI atual.',
    'multidisciplinar.nutricao:ler': 'Ler em multidisciplinar.nutricao na ILPI atual.',
    'multidisciplinar.nutricao:registrar': 'Registrar em multidisciplinar.nutricao na ILPI atual.',
    'multidisciplinar.psicologia:ler': 'Ler em multidisciplinar.psicologia na ILPI atual.',
    'multidisciplinar.psicologia:registrar': 'Registrar em multidisciplinar.psicologia na ILPI atual.',
    'multidisciplinar.servico_social:ler': 'Ler em multidisciplinar.servico_social na ILPI atual.',
    'multidisciplinar.servico_social:registrar': 'Registrar em multidisciplinar.servico_social na ILPI atual.',
    'ocorrencias:cancelar': 'Cancelar ocorrencia futura sem execucao na ILPI atual.',
    'ocorrencias:ler': 'Consultar ocorrencias de cuidado da ILPI atual.',
    'passagem_plantao:ler': 'Ver passagens de plantao da ILPI atual (itens filtrados pela leitura de origem).',
    'passagem_plantao:registrar': 'Entregar e receber passagens de plantao na ILPI atual.',
    'pia:ler': 'Ler em pia na ILPI atual.',
    'pia:registrar': 'Registrar em pia na ILPI atual.',
    'planos_cuidados:aprovar': 'Aprovar e ativar vigencia do PAIS na ILPI atual.',
    'planos_cuidados:atualizar': 'Atualizar rascunho do PAIS e gerar nova versao na ILPI atual.',
    'planos_cuidados:criar': 'Criar plano de cuidados/PAIS na ILPI atual.',
    'planos_cuidados:encerrar': 'Encerrar PAIS vigente na ILPI atual.',
    'planos_cuidados:ler': 'Consultar planos de cuidados/PAIS da ILPI atual.',
    'planos_cuidados:revisar': 'Registrar revisao tecnica do PAIS na ILPI atual.',
    'plantao:ler': 'Consultar projecao Meu Plantao da ILPI atual.',
    'plantao:registrar': 'Iniciar e encerrar o proprio plantao na ILPI atual.',
    'portal_familia:ler': 'Ver o portal do proprio residente vinculado.',
    'portal_familia:publicar': 'Liberar o portal e publicar recados para a familia.',
    'prescricoes:atualizar': 'Transicionar prescricao da ILPI atual.',
    'prescricoes:confirmar_alerta': 'Confirmar, com justificativa, alerta de alergia ou duplicidade ao ativar prescricao.',
    'prescricoes:criar': 'Criar versao de prescricao na ILPI atual.',
    'prescricoes:ler': 'Consultar prescricoes da ILPI atual.',
    'programacoes:atualizar': 'Atualizar ou reconciliar programacao ativa na ILPI atual.',
    'programacoes:criar': 'Criar programacao de cuidado na ILPI atual.',
    'programacoes:inativar': 'Cancelar programacao ativa na ILPI atual.',
    'programacoes:ler': 'Consultar programacoes de cuidado da ILPI atual.',
    'residentes:estornar_saida': 'Estornar saida registrada por engano, preservando o registro original.',
    'residentes:registrar_saida': 'Registrar a saida do residente (obito, transferencia, desligamento, retorno a familia).',
    'sinais_vitais:corrigir': 'Estornar e substituir sinal vital na ILPI atual.',
    'sinais_vitais:criar': 'Registrar sinais vitais de residente da ILPI atual.',
    'sinais_vitais:ler': 'Consultar sinais vitais de residentes da ILPI atual.',
    'tarefas:atualizar': 'Atualizar e transitar a situaÃ§Ã£o da tarefa com justificativa quando exigida.',
    'tarefas:criar': 'Criar tarefa vinculada a residente da ILPI atual.',
    'tarefas:inativar': 'Cancelar ou inativar tarefa preservando o histÃ³rico.',
    'tarefas:ler': 'Consultar tarefas da ILPI atual.',
}


def _permissao_ids(bind) -> dict[str, str]:
    return dict(bind.execute(sa.text("SELECT chave, id FROM permissoes")).all())


def upgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    ids = _permissao_ids(bind)
    faltando = sorted({c for chaves in GRANTS.values() for c in chaves} - set(ids))
    if faltando:
        raise RuntimeError(f"047 exige as chaves {faltando}; execute as migrations em ordem")

    # R2/R3: templates e clones existentes, so o que falta.
    for perfil_chave, chaves in GRANTS.items():
        perfis = [r[0] for r in bind.execute(sa.text("SELECT id FROM perfis WHERE chave = :c"),
                                             {"c": perfil_chave}).all()]
        for perfil in perfis:
            atuais = set(bind.execute(sa.text("SELECT permissao_id FROM perfil_permissoes WHERE perfil_id = :p"),
                                      {"p": perfil}).scalars().all())
            for chave in chaves:
                if ids[chave] not in atuais:
                    bind.execute(sa.text("INSERT INTO perfil_permissoes (perfil_id, permissao_id) VALUES (:p, :m)"),
                                 {"p": perfil, "m": ids[chave]})

    # D2: clones que faltam em cada ILPI.
    templates = {}
    for chave in PERFIS_PADRAO:
        row = bind.execute(sa.text("SELECT id, nome, descricao FROM perfis WHERE chave = :c AND ilpi_id IS NULL"),
                           {"c": chave}).first()
        if row is None:
            raise RuntimeError(f"047 exige o template {chave}; execute as migrations em ordem")
        templates[chave] = row
    for (ilpi_id,) in bind.execute(sa.text("SELECT id FROM instituicoes")).all():
        existentes = set(bind.execute(sa.text("SELECT chave FROM perfis WHERE ilpi_id = :i"),
                                      {"i": ilpi_id}).scalars().all())
        for chave in PERFIS_PADRAO:
            if chave in existentes:
                continue
            template_id, nome, descricao = templates[chave]
            clone = str(uuid.uuid4())
            bind.execute(sa.text("INSERT INTO perfis (id, ilpi_id, nome, chave, descricao, escopo, situacao) "
                                 "VALUES (:id, :i, :n, :c, :d, 'ilpi', 'ativo')"),
                         {"id": clone, "i": ilpi_id, "n": nome, "c": chave, "d": descricao})
            n = bind.execute(sa.text("INSERT INTO perfil_permissoes (perfil_id, permissao_id) "
                                     "SELECT :p, permissao_id FROM perfil_permissoes WHERE perfil_id = :t"),
                             {"p": clone, "t": template_id}).rowcount
            bind.execute(sa.text("INSERT INTO auditoria (id, ilpi_id, usuario_id, acao, entidade, registro_id, "
                                 "valores_posteriores) VALUES (:id, :i, NULL, 'perfil.clonado', 'perfis', :r, :v)"),
                         {"id": str(uuid.uuid4()), "i": ilpi_id, "r": clone,
                          "v": json.dumps({"chave": chave, "template_id": template_id, "permissoes": n,
                                           "origem": ORIGEM})})

    for chave, descricao in DESCRICOES.items():
        bind.execute(sa.text("UPDATE permissoes SET descricao = :d WHERE chave = :c"), {"d": descricao, "c": chave})
    for chave, (antiga, nova) in PERFIS_DESCRICOES.items():
        bind.execute(sa.text("UPDATE perfis SET descricao = :n WHERE chave = :c AND descricao = :a"),
                     {"n": nova, "c": chave, "a": antiga})


def downgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    clones = [r for r in bind.execute(sa.text(
        "SELECT registro_id, valores_posteriores FROM auditoria WHERE acao = 'perfil.clonado' "
        "AND usuario_id IS NULL AND entidade = 'perfis'")).all()
        if json.loads(r[1] or "{}").get("origem") == ORIGEM]
    criados = [r[0] for r in clones]
    for perfil in criados:
        if bind.execute(sa.text("SELECT 1 FROM usuario_ilpi_perfis WHERE perfil_id = :p LIMIT 1"),
                        {"p": perfil}).first():
            raise RuntimeError("047 recusa downgrade: perfil padrao criado por ela ja tem usuario vinculado")
    for perfil in criados:
        bind.execute(sa.text("DELETE FROM perfil_permissoes WHERE perfil_id = :p"), {"p": perfil})
        bind.execute(sa.text("DELETE FROM perfis WHERE id = :p"), {"p": perfil})
    ids = _permissao_ids(bind)
    for perfil_chave, chaves in GRANTS.items():
        for chave in chaves:
            bind.execute(sa.text(
                "DELETE FROM perfil_permissoes WHERE permissao_id = :m "
                "AND perfil_id IN (SELECT id FROM perfis WHERE chave = :c)"), {"m": ids[chave], "c": perfil_chave})
    for chave, descricao in DESCRICOES_046.items():
        bind.execute(sa.text("UPDATE permissoes SET descricao = :d WHERE chave = :c"), {"d": descricao, "c": chave})
    for chave, (antiga, nova) in PERFIS_DESCRICOES.items():
        bind.execute(sa.text("UPDATE perfis SET descricao = :a WHERE chave = :c AND descricao = :n"),
                     {"n": nova, "c": chave, "a": antiga})
