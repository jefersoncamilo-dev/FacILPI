# Vínculos médico-residente: carga inicial e roteiro de QA

Contexto: #383 (E2.2/P15). O perfil **Médico** só abre a ficha e o prontuário, e só
prescreve, para a residente com quem tem vínculo ativo (`residente_medicos`,
migration 052). Os demais perfis não mudam. Decisão do PO (12/12): criar vínculos
explícitos antes da homologação/QA. Não há carga automática na migration.

## Carga inicial (depois da migration 052, antes do QA)

Rodar no ambiente de destino, com a `DATABASE_URL` dele e com a autorização do
responsável. Os guards de banco continuam valendo. Primeiro em simulação:

```bash
cd backend
python -m src.scripts.vinculos_medicos --ilpi-id <ILPI> --operador-email <gestora@...> \
  --par <medico@...>:<RESIDENTE_ID> --de-prescricoes
```

- `--par`: vínculo explícito (repetível), pelo e-mail do médico e o id da residente.
- `--de-prescricoes`: propõe o vínculo do médico com cada residente para quem ele
  tem prescrição **ativa** (como autor ou quem ativou).
- O relatório mostra o que será criado, o que já existe, os erros e as
  **residentes ativas que ficam sem médico**.
- Conferido o relatório, repetir com `--aplicar`. É idempotente: rodar de novo
  não duplica vínculos.
- Cada vínculo fica na auditoria como "Vínculo médico: criação", em nome do
  operador, com `origem = carga_inicial`.

**Para o QA**, garantir pelo menos:
- uma residente **vinculada** ao médico de teste (fluxo normal);
- uma residente **sem nenhum médico** (teste de bloqueio). O relatório lista as candidatas.

## Roteiro de QA

| # | Quem | Passo | Esperado |
|---|---|---|---|
| V1 | Médico | Abrir a ficha da residente vinculada e prescrever | Acesso normal; prescrição em nome do médico logado |
| V2 | Médico | Abrir a ficha ou o prontuário da residente sem vínculo | "Você não acompanha esta residente. Peça o vínculo à coordenação." Nada da ficha aparece |
| V3 | Médico | Prescrever para a residente sem vínculo (tela ou API) | 403 `SEM_VINCULO_MEDICO` |
| V4 | Gestor | Auditoria, filtro "Acesso negado" | As negativas de V2 e V3, com médico, perfil e residente |
| V5 | Médico | Lista de residentes e botão **Emergência** | Lista e busca abertas; abrir a ficha pela Emergência segue a regra do vínculo (V2) |
| V6 | Gestor ou Administrativo | Ficha da residente → aba Resumo → "Médicos que acompanham" → vincular o médico | O médico passa a abrir a ficha na hora; auditoria "Vínculo médico: criação" |
| V7 | Gestor ou Administrativo | Encerrar o vínculo de V6 | O médico volta a ser bloqueado; o vínculo encerrado continua no histórico |
| V8 | Enfermagem / RT / Cuidador | Abrir a ficha de qualquer residente | Sem mudança: a regra vale só para o perfil Médico |

### Urgência e cobertura (plantonista, médico de outra equipe)

Não existe exceção automática de urgência: P15 é vínculo simples. O fluxo hoje é:

1. **Gestor ou Administrativo** (os únicos perfis padrão com `residentes:atualizar`)
   vincula o médico de cobertura à residente (V6). O efeito é imediato.
2. O atendimento segue normalmente e fica em nome do médico logado.
3. Terminada a cobertura, o vínculo é encerrado (V7). Nada é apagado.

O QA deve registrar se esse fluxo atende à madrugada e aos fins de semana, quando
pode não haver Gestor ou Administrativo de plantão. Se não atender, a exceção
auditada de urgência entra na Etapa 5. A matriz de permissões não muda antes disso.
