# Correção do fuso de programações antigas (revalidação de 16/12)

## O problema

Antes do E1.1 (#371), ativar uma prescrição ou programar um cuidado do PAIS gravava
o fuso do navegador na programação (`programacoes_medicacao.timezone` e
`programacoes_cuidado.timezone`). Com o navegador em UTC, ficou `UTC`. A geração
diária de doses e cuidados lê esse fuso, então "08:00" continuou nascendo às 08:00Z
(05:00 em Brasília), inclusive em doses geradas depois do deploy do E1.1. Na
homologação, as programações da ILPI "qa" criadas em 11/12 estão assim, com
`instituicoes.fuso_horario = 'America/Sao_Paulo'`.

## O que já impede programação nova errada

- A API grava o fuso da ILPI e ignora o do navegador (E1.1).
- Trava no ORM (`application/tempo.py`): gravar programação com fuso diferente do
  da ILPI falha, na criação e na troca de fuso, venha de onde vier (API, script,
  carga). Atualizar outra coluna de uma programação antiga continua funcionando,
  para a geração diária não parar antes da correção.

## Corrigir as antigas

Script `src.scripts.corrigir_fuso_programacoes`. **Não roda sozinho nem na migration.**
Rodar no ambiente de destino, com a `DATABASE_URL` dele, só com autorização do
responsável. Os guards de banco continuam valendo.

1. Simulação de todas as ILPIs (não grava nada):

   ```bash
   cd backend
   python -m src.scripts.corrigir_fuso_programacoes
   ```

2. Simulação da ILPI escolhida, conferindo o relatório:

   ```bash
   python -m src.scripts.corrigir_fuso_programacoes --ilpi-id <ILPI>
   ```

3. Aplicar (uma transação por ILPI):

   ```bash
   python -m src.scripts.corrigir_fuso_programacoes --ilpi-id <ILPI> \
     --operador-email <gestora@...> --motivo "Correção técnica do fuso das programações (E1.1)" --aplicar
   ```

### O que o script faz com cada programação ativa de fuso errado

| Item | O que acontece |
|---|---|
| Previsto, sem registro, no futuro (no horário gravado ou no corrigido) | Cancelado com o motivo informado e gerado de novo no horário certo |
| Previsto já no horário certo | Mantido |
| Com qualquer registro (feito, recusado, estornado, anulado) | Nunca muda. Se o horário corrigido dele ainda está por vir, o relatório mostra em **ATENÇÃO** e esse horário **não** é gerado, para não duplicar a dose dada |
| Passado e sem registro | Fica como histórico (aparece como atrasado, como antes). Só é contado |
| Prescrição ou PAIS fora de vigência | Só o fuso é corrigido; nada é gerado |

Também troca o fuso da programação para o da ILPI e ajusta a cobertura. Nada é
apagado. Na auditoria: `…corrigir_fuso` (fuso antes e depois, motivo e totais),
`…cancelar` para cada item cancelado e `…prever`/`…materializar` para cada item
gerado, todos em nome do operador. Rodar de novo não encontra mais nada a corrigir.

### Depois de aplicar

- Conferir no Meu Plantão, na aba Hoje e na Medicação que a dose das 08:00 aparece 08:00.
- Doses e cuidados passados e sem registro, com a hora deslocada, continuam como
  atrasados: o script não reescreve o passado nem gera horário retroativo.

## Atenção

Trocar o fuso da ILPI em Configurações depois de existirem programações recria o
problema para elas (passam a divergir do novo fuso). Se isso acontecer, rode o
script de novo.
