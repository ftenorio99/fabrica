---
name: setup
description: Prepara o projeto para o fluxo da Fábrica. Confere GitHub CLI, labels, hooks Git, isolamento e CI de PR. Use num projeto novo ou quando uma etapa apontar um desses pré-requisitos.
argument-hint: "[<dono>/<repo>]"
disable-model-invocation: true
effort: medium
---

# Setup da fábrica

Repositório: $ARGUMENTS (vazio = o repositório do diretório atual)

## 1. GitHub e labels
- Rode `bash <diretório base>/../../scripts/check-gh.sh`. Se estiver sem login, ausente ou desatualizado, indique a ação correspondente no [guia do gh](gh.md). Só siga para as labels se for possível acessar o repositório.
- Rode `bash <diretório base>/../../scripts/setup-labels.sh`, com o argumento validado `<dono>/<repo>` se fornecido. O script garante as labels definidas em [estados.md](../status/estados.md). Se falhar, mostre o motivo e siga para os hooks. O argumento vale só para as labels.

## 2. Hooks Git
- Rode `bash <diretório base>/../../scripts/setup-githooks.sh --check`. Reporte a saída. `ok`, `atualizado`, `reparado`, `mais-novo` íntegra e `ocupado integra` indicam proteção instalada.
- Com `ausente`, explique que a instalação configura o `core.hooksPath` global e bloqueia commit e push na `main` e na `master`. Só com confirmação, rode `bash <diretório base>/../../scripts/setup-githooks.sh`. Substituir outro caminho global exige confirmação própria.
- Diante de divergência, trava incerta ou falha, siga [solução de problemas](../../docs/solucao-de-problemas.md#os-hooks-do-git-da-fábrica-avisam-de-outro-estado). Preserve a versão instalada e as proteções contra downgrade e publicação interrompida da [SPEC-246](../../specs/SPEC-246.md).

## 3. Isolamento e CI no clone
- Dentro de um repositório, rode `bash <diretório base>/../../scripts/setup-isolation.sh --check`. Preserve `sbx` ou `sem-sandbox` já gravado. Se o modo faltar ou for inválido, explique a diferença e confirme a escolha antes de rodar `bash <diretório base>/../../scripts/setup-isolation.sh --set <modo>`.
- No modo `sbx`, remeta à preparação e ao aceite da VM no [guia de isolamento](../../docs/guias/isolamento-do-agente.md). No modo `sem-sandbox`, informe que o projeto não configura isolamento por VM. Considere as permissões efetivas da sessão e a proteção dos hosts e literais de produção. Os hooks são uma camada adicional. A configuração de rede, as credenciais e os serviços de produção ficam com o mantenedor.
- Rode `bash <diretório base>/../../scripts/setup-ci.sh --check`. Preserve um CI existente. Com `sem-e2e`, indique o [guia de CI](../../docs/guias/ci-do-pr.md). Se estiver ausente, explique o modelo e, só com confirmação, rode `bash <diretório base>/../../scripts/setup-ci.sh --apply`. O mantenedor leva os arquivos do projeto por PR.

Resuma o estado das labels, hooks, isolamento e CI e indique só as pendências encontradas. A configuração de workflows legados continua no [guia do dispatcher](https://github.com/ftenorio99/fabrica/blob/2072908262daafdaa8a609c4d7b4b3b66dd09e58/docs/guias/dispatcher.md).
