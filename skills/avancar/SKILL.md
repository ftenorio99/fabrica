---
name: avancar
description: Avança uma issue no repositório atual até o próximo portão humano, rodando triagem, spec, implementação ou revisão na sessão do harness. Use quando quiser continuar o fluxo sem chamar cada etapa.
argument-hint: "[número da issue]"
disable-model-invocation: true
disallowed-tools: AskUserQuestion
---

# Avançar uma issue

Issue: $ARGUMENTS

## 1. Escolher e ler
- Confira o `gh` com `bash <diretório base desta skill>/../../scripts/check-gh.sh`. Use somente o repositório atual.
- Com número, leia essa issue. Sem número, escolha uma issue aberta com `agente` cuja próxima etapa seja do agente. Prefira a mais perto do merge e, em empate, o menor número. Trabalhe em uma issue por execução.
- Use a coleta e as regras de [Status](../status/SKILL.md#1-coletar) e [estados.md](../status/estados.md) para ler labels, comentários, branch, PR, CI e ações externas da issue. Se a leitura falhar, a issue estiver fora do fluxo, houver inconsistência ou `em-andamento` recente de uma execução legada, informe o motivo e pare.

## 2. Executar até o portão
Leia o arquivo da etapa e execute suas instruções na sessão atual, com apenas o número da issue como argumento. Use modelo, esforço e ferramentas nativos da sessão. Quando a etapa encadear outra, siga o encadeamento e preserve suas evidências.

| Próxima etapa em Status | Instruções |
|---|---|
| Triagem | [triagem](../triagem/SKILL.md) |
| SPEC ou ajuste da SPEC | [spec](../spec/SKILL.md) |
| Implementação ou retomada | [implementar](../implementar/SKILL.md) |
| Revisão, pedido no PR ou retomada | [revisar](../revisar/SKILL.md) |

Releia os fatos da mesma issue depois de cada passagem. Continue enquanto houver nova etapa de agente e avance no máximo quatro etapas. Pare no primeiro portão humano, sem progresso, diante de falha, ou se o mesmo estado e etapa se repetirem. Se chegar a um portão humano, informe a decisão pendente e o link correspondente.

A aprovação da SPEC, a resposta a perguntas, a aprovação do PR e o merge são do usuário. As etapas registram seus próprios resultados. Deixe labels de modelo e o sinal legado `em-andamento` a cargo de quem os usa.
