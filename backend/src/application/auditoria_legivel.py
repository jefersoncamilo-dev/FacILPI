"""#387 (pós-QA E2.7): auditoria legível.

O registro gravado não muda (append-only, #337). Aqui só se traduz na leitura:
ação com nome legível, campos com rótulo e IDs trocados pelo nome da pessoa, do
residente, do medicamento ou do perfil. ID que não se resolve fica como está,
para não esconder informação.
"""
from __future__ import annotations

import json
import unicodedata
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..infrastructure import models as m

ENTIDADES = {
    "acesso": "Acesso", "admissao": "Admissão", "alergias": "Alergia", "alerta_estados": "Alerta",
    "auth": "Login", "ausencias": "Ausência", "avaliacoes": "Avaliação", "administracoes": "Administração de dose",
    "configuracoes": "Configurações", "dimensionamento": "Dimensionamento", "documentos": "Documento",
    "doses_previstas": "Dose prevista", "execucoes_cuidado": "Cuidado executado", "funcionario": "Funcionário",
    "graus_dependencia": "Grau de dependência", "ilpi": "Instituição", "intercorrencias": "Intercorrência",
    "medicamentos": "Medicamento", "passagens_plantao": "Passagem de plantão", "perfil": "Perfil",
    "planos_cuidados": "PAIS", "portal_familia": "Portal da família", "prescricoes": "Prescrição",
    "programacoes_medicacao": "Horários da prescrição", "prontuario": "Prontuário", "quartos_leitos": "Quarto e leito",
    "representacao_legal": "Representação legal", "anamnese_social": "Anamnese social",
    "registro_violencia": "Registro restrito",
    "residente": "Residente", "residentes": "Residente", "sinais_vitais": "Sinais vitais", "usuario": "Usuário",
    "usuario_ilpi_perfil": "Perfil do usuário", "vinculo_medico": "Vínculo médico",
}

VERBOS = {
    "acesso": "acesso", "admissao_concluida": "admissão concluída", "alocar": "alocação", "anexar": "anexo",
    "aprovar": "aprovação", "atender": "atendimento", "ativar": "ativação", "atualizado": "atualização",
    "atualizadas": "atualização", "atualizar": "atualização", "cancelar": "cancelamento",
    "categoria_assistencial": "categoria definida", "confirmar_alerta": "alerta confirmado", "corrigir": "correção",
    "criado": "criação", "criar": "criação", "encerrar": "encerramento", "entregar": "entrega",
    "estornar": "estorno", "estornar_saida": "saída estornada", "inativado": "inativação", "inativar": "inativação",
    "liberar": "liberação", "login": "entrada", "login_recusado": "entrada recusada", "logout": "saída",
    "negado": "negado", "perfil_trocado": "perfil trocado", "permissoes_atualizadas": "permissões alteradas",
    "reativado": "reativação", "receber": "recebimento", "registrar": "registro", "registrada": "registro", "registrar_saida": "saída registrada",
    "revisar": "revisão", "revogado": "revogação", "revogar": "revogação", "acesso_revogado": "acesso revogado",
    "senha_alterada": "senha alterada", "senha_redefinida": "senha redefinida", "substituir": "substituição",
    "suspender": "suspensão", "transferencia": "transferência", "usuario_desvinculado": "usuário desvinculado",
    "usuario_vinculado": "usuário vinculado", "validar": "validação", "versao_criada": "nova versão", "lido": "leitura", "registrado": "registro", "estornado": "estorno",
}

CAMPOS = {
    "residente_id": "Residente", "usuario_id": "Usuário", "autor_id": "Autor", "funcionario_id": "Funcionário",
    "medicamento_id": "Medicamento", "perfil_id": "Perfil", "perfil_ids": "Perfis", "prescricao_id": "Prescrição",
    "substitui_id": "Substitui o registro", "estornado_por": "Estornado por", "motivo_estorno": "Motivo do estorno",
    "estornado_em": "Estornado em", "permissao": "Permissão", "perfil_nome": "Perfil", "rota": "Tela ou rota",
    "metodo": "Operação", "pressao_sistolica": "Pressão sistólica", "pressao_diastolica": "Pressão diastólica",
    "frequencia_cardiaca": "Frequência cardíaca", "frequencia_respiratoria": "Frequência respiratória",
    "temperatura": "Temperatura", "saturacao": "Saturação", "glicemia": "Glicemia", "peso": "Peso",
    "observacao": "Observação", "situacao": "Situação", "motivo": "Motivo", "justificativa": "Justificativa",
    "data": "Data", "nome": "Nome", "perfis": "Perfis", "revisor_funcionario_id": "Revisor",
    "aprovador_funcionario_id": "Aprovador", "responsavel_funcionario_id": "Responsável",
    "criado_por": "Criado por", "encerrado_por": "Encerrado por", "validado_por": "Validado por",
}

# Chave -> modelo cujo nome substitui o ID.
_POR_CHAVE = {
    "residente_id": "residente", "medicamento_id": "medicamento", "perfil_id": "perfil", "perfil_ids": "perfil",
    "prescricao_id": "prescricao",
}


def _tipo_da_chave(chave: str) -> str | None:
    if chave in _POR_CHAVE:
        return _POR_CHAVE[chave]
    if chave.endswith("funcionario_id") or chave == "profissional_designado_id":
        return "funcionario"
    if chave.endswith("_por") or chave in ("usuario_id", "autor_id", "executor_id"):
        return "usuario"
    return None


def _sem_acento(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()


def _humanizar(codigo: str) -> str:
    texto = codigo.replace("_", " ").strip()
    return texto[:1].upper() + texto[1:]


def rotulo_acao(acao: str) -> str:
    prefixo, _, verbo = acao.partition(".")
    if prefixo == "acesso" and verbo == "negado":
        return "Acesso negado"
    ent = ENTIDADES.get(prefixo, _humanizar(prefixo))
    if not verbo:
        return ent
    return f"{ent}: {VERBOS.get(verbo, verbo.replace('_', ' '))}"


def acoes_que_casam(texto: str, acoes: Iterable[str]) -> list[str]:
    """Ações cujo código ou rótulo contém o texto (sem acento e sem caixa)."""
    alvo = _sem_acento(texto.strip())
    return [a for a in acoes if alvo in _sem_acento(a) or alvo in _sem_acento(rotulo_acao(a))]


def _json(texto: str | None) -> dict:
    if not texto:
        return {}
    try:
        valor = json.loads(texto)
    except (TypeError, ValueError):
        return {"valor": texto}
    return valor if isinstance(valor, dict) else {"valor": valor}


def _ids(valores: dict) -> dict[str, set[str]]:
    achados: dict[str, set[str]] = {}
    for chave, valor in valores.items():
        tipo = _tipo_da_chave(chave)
        if tipo is None:
            continue
        for v in (valor if isinstance(valor, list) else [valor]):
            if isinstance(v, str) and v:
                achados.setdefault(tipo, set()).add(v)
    return achados


async def resolver_nomes(db: AsyncSession, ilpi_id: str, registros: Iterable[tuple[dict, dict]]) -> dict[str, str]:
    """id -> nome legível, sempre dentro da ILPI da sessão (usuários: os desta ILPI)."""
    por_tipo: dict[str, set[str]] = {}
    for antes, depois in registros:
        for parte in (antes, depois):
            for tipo, ids in _ids(parte).items():
                por_tipo.setdefault(tipo, set()).update(ids)
    nomes: dict[str, str] = {}
    if ids := por_tipo.get("residente"):
        nomes.update((await db.execute(select(m.Residente.id, m.Residente.nome).where(
            m.Residente.id.in_(ids), m.Residente.instituicao_id == ilpi_id))).all())
    if ids := por_tipo.get("funcionario"):
        nomes.update((await db.execute(select(m.Funcionario.id, m.Funcionario.nome).where(
            m.Funcionario.id.in_(ids), m.Funcionario.ilpi_id == ilpi_id))).all())
    if ids := por_tipo.get("medicamento"):
        nomes.update((await db.execute(select(m.Medicamento.id, m.Medicamento.nome).where(
            m.Medicamento.id.in_(ids), m.Medicamento.ilpi_id == ilpi_id))).all())
    if ids := por_tipo.get("perfil"):
        nomes.update((await db.execute(select(m.Perfil.id, m.Perfil.nome).where(
            m.Perfil.id.in_(ids), (m.Perfil.ilpi_id == ilpi_id) | m.Perfil.ilpi_id.is_(None)))).all())
    if ids := por_tipo.get("prescricao"):
        linhas = (await db.execute(select(m.Prescricao.id, m.Medicamento.nome)
            .join(m.Medicamento, m.Medicamento.id == m.Prescricao.medicamento_id)
            .where(m.Prescricao.id.in_(ids), m.Prescricao.ilpi_id == ilpi_id))).all()
        nomes.update({pid: f"Prescrição de {nome}" for pid, nome in linhas})
    if ids := por_tipo.get("usuario"):
        nomes.update((await db.execute(select(m.User.id, m.User.nome)
            .join(m.UsuarioIlpiPerfil, m.UsuarioIlpiPerfil.usuario_id == m.User.id)
            .where(m.User.id.in_(ids), m.UsuarioIlpiPerfil.ilpi_id == ilpi_id).distinct())).all())
    return nomes


# Valores tecnicos com texto proprio.
VALORES = {"ABRIR_TELA": "Abrir a tela", "GET": "Consultar", "POST": "Registrar", "PUT": "Alterar",
           "PATCH": "Alterar", "DELETE": "Excluir"}


def _valor_legivel(chave: str, valor: Any, nomes: dict[str, str]) -> Any:
    if chave == "metodo" and isinstance(valor, str):
        return VALORES.get(valor, valor)
    if _tipo_da_chave(chave) is not None:
        if isinstance(valor, list):
            return ", ".join(nomes.get(v, v) for v in valor if isinstance(v, str))
        if isinstance(valor, str):
            return nomes.get(valor, valor)
    if isinstance(valor, bool):
        return "Sim" if valor else "Não"
    if isinstance(valor, list):
        return ", ".join(str(v) for v in valor)
    if isinstance(valor, dict):
        return json.dumps(valor, ensure_ascii=False)
    return valor


def detalhes(antes: dict, depois: dict, nomes: dict[str, str]) -> list[dict]:
    """Uma linha por campo, com rótulo e valores legíveis; ``perfil_ids`` some quando há ``perfis``."""
    linhas = []
    for chave in list(dict.fromkeys([*antes.keys(), *depois.keys()])):
        if chave == "perfil_ids" and ("perfis" in antes or "perfis" in depois):
            continue
        rotulo = CAMPOS.get(chave) or _humanizar(chave.removesuffix("_id"))
        linhas.append({
            "campo": chave, "rotulo": rotulo,
            "antes": _valor_legivel(chave, antes[chave], nomes) if chave in antes else None,
            "depois": _valor_legivel(chave, depois[chave], nomes) if chave in depois else None,
        })
    return linhas


__all__ = ["rotulo_acao", "acoes_que_casam", "resolver_nomes", "detalhes", "_json"]
