# SPEC-275: protege trabalho não integrado na limpeza de worktrees (Parte 1 — proteção imediata)

**Issue:** #275 · **PRD:** nenhuma funcionalidade específica (infraestrutura da fábrica, como a SPEC-182) · **Fonte do escopo:** — · **Classe:** implementacao-complexa · **Tamanho:** M (só a Parte 1)
**Status:** rascunho · **Atualizada em:** 2026-12-01

## Contexto
A [SPEC-182](SPEC-182.md) e o [ADR 0014](../docs/adr/0014-uma-worktree-por-issue.md) criaram a worktree por issue. O `scripts/issue-worktree.sh clean` remove a worktree e a branch local quando o PR mais recente da branch está `MERGED` **ou** `CLOSED`, a worktree está limpa e o `HEAD` está contido no `headRefOid` ([`scripts/issue-worktree.sh:154`](../scripts/issue-worktree.sh#L154)). No EXP-03A, executado sobre o baseline `09ad465`, um PR `CLOSED` sem integração e sem outra referência perdeu a worktree, a branch e o reflog, e dois commits só foram recuperados com `git fsck`. O usuário aprovou dividir a #275 em três partes ([resposta](https://github.com/ftenorio99/fabrica/issues/275#issuecomment-7319595591), [triagem rodada 2](https://github.com/ftenorio99/fabrica/issues/275#issuecomment-7319645427)). Esta spec cobre só a **Parte 1, proteção imediata**. A Parte 2 é a [#277](https://github.com/ftenorio99/fabrica/issues/277) e a Parte 3 é a [#278](https://github.com/ftenorio99/fabrica/issues/278).

## Objetivo
O fechamento de um PR sem merge deixa de autorizar o descarte local. O `clean` só remove sozinho a worktree de um único PR `MERGED` e preserva, com motivo explícito, todo o resto.

## Comportamento esperado
### `clean`
Para cada pasta em `<clone>/.worktrees/`, nesta ordem:

1. A pasta não é worktree registrada ou está com `HEAD` destacado: a linha é `mantida <nome> - desconhecida`, sem consulta. Isso não muda.
2. **Consulta obrigatória:** `gh pr list --head <branch> --state all --json number,state,headRefOid`, a mesma consulta de hoje, sem campo novo. Todas as consultas acontecem antes de qualquer remoção, como já é hoje.
3. **Validação da resposta:** ela precisa ser JSON válido, uma lista, e cada item precisa ser um objeto com `number` inteiro ≥ 1, `state` igual a `OPEN`, `CLOSED` ou `MERGED`, e `headRefOid` com 40 caracteres hexadecimais minúsculos (`^[0-9a-f]{40}$`).
4. **Falha ou resposta inválida** em qualquer consulta: nenhuma worktree do lote é removida, inclusive as já consultadas e elegíveis. Nenhuma linha `removida` é impressa, o stderr leva a mensagem atual com o nome da branch e a saída é `1`. As linhas `desconhecida` já impressas no passo 1 continuam podendo aparecer.
5. **Decisão**, na primeira linha da tabela que casar:

| Situação dos PRs da branch | Condição local | Ação | Linha |
|---|---|---|---|
| nenhum PR | — | mantém | `mantida <nº> <branch> em-andamento` |
| algum PR `OPEN`, com qualquer quantidade de PRs | — | mantém | `mantida <nº> <branch> em-andamento` |
| 2 ou mais PRs, nenhum `OPEN` | — | mantém; não escolhe o mais recente | `mantida <nº> <branch> pr-ambiguo` |
| exatamente 1 PR, `CLOSED` | qualquer: limpa ou suja, com o `HEAD` igual, atrás ou à frente do `headRefOid`, publicada ou não, com o conteúdo integrado ou não | mantém worktree, branch e reflog | `mantida <nº> <branch> pr-fechado` |
| exatamente 1 PR, `MERGED` | `git status --porcelain` não vazio, **ou** o próprio `git status` falhou | mantém | `mantida <nº> <branch> trabalho-local` |
| exatamente 1 PR, `MERGED` | `HEAD` não ancestral de `headRefOid` nem igual a ele, ou o `merge-base` falhou | mantém | `mantida <nº> <branch> trabalho-local` |
| exatamente 1 PR, `MERGED` | limpa e contida no PR | `git worktree remove` + `git branch -D`, como hoje | `removida <nº> <branch>` (ou `mantida <nº> <branch> erro`, se um dos dois comandos falhar, como hoje) |

6. No fim, `git worktree prune` e saída `0`, como hoje.

**Fronteiras da contagem de PRs:** 0 PR, 1 PR e 2 ou mais PRs são os três casos, sem outro. "Mais recente" deixa de decidir qualquer coisa.

**O que não muda:** o formato das linhas (`<ação> <nome> <branch|-> [<motivo>]`), as saídas `0` e `1`, os motivos `em-andamento`, `trabalho-local`, `desconhecida` e `erro`, e o caminho de um único PR `MERGED`. Esse caminho continua sem conferir destino, repositório nem ref de recuperação, porque isso é da #277.

### `ensure` na saída `5`
- A contagem não muda: só pastas com nome numérico em `.worktrees/` contam, e o limite de 3 é inclusivo. Com 3 ocupadas, a quarta criação é recusada; com 2, ela é aceita. Uma worktree preservada (`pr-fechado`, `pr-ambiguo`, `trabalho-local`) conta como qualquer outra. Reusar uma worktree existente continua com saída `0`, mesmo com 3 ocupadas.
- A primeira linha do stderr continua idêntica à de hoje: `issue-worktree: já há <n> worktrees de issue neste clone: #<a> (<branch>), …. A fábrica aceita 3; termine uma antes.`
- **Diagnóstico novo**, só no caminho da saída `5`: depois da primeira linha, vem uma linha no stderr por worktree numérica ocupada. Ela é calculada pela mesma consulta, validação e tabela do `clean`, por melhor esforço, sem remover nada:

| Classificação | Linha (`issue-worktree: #<nº> (<branch>): …`) |
|---|---|
| `em-andamento` | `em andamento (PR #<n> aberto)` ou `em andamento (sem PR)` |
| `pr-fechado` | `preservada: o PR #<n> foi fechado sem merge, e fechar o PR não autoriza o descarte. A fábrica ainda não tem o descarte explícito; decida você (docs/solucao-de-problemas.md).` |
| `pr-ambiguo` | `preservada: a branch tem <k> PRs (#<a>, #<b>…) e nenhum aberto; a fábrica não escolhe um deles. Decida você (docs/solucao-de-problemas.md).` |
| `trabalho-local` | `preservada: o PR #<n> foi mergeado, mas há trabalho fora dele. Envie o trabalho ou decida você (docs/solucao-de-problemas.md).` |
| removível (um único `MERGED`, limpa e contida) | `pode ser removida: rode a próxima etapa ou o /fabrica:avancar, que a remove.` |
| `gh` falhou, resposta inválida ou `HEAD` destacado | `motivo desconhecido (o gh falhou ou respondeu fora do esperado).` |

- A saída continua `5` e nada é criado, com o `gh` funcionando ou falhando. No caminho de sucesso, o `ensure` continua sem chamar o `gh`.

### Consumidores
| Consumidor | Hoje | Depois |
|---|---|---|
| `skills/avancar/SKILL.md`, passo 1 e relatório | alerta das linhas `removida` e `mantida … trabalho-local` | alerta também de `mantida … pr-fechado` e `mantida … pr-ambiguo`. A saída `1` continua anotada nos alertas |
| `skills/status/SKILL.md`, alertas | "worktree que sobrou" para o PR mais recente `MERGED` **ou** `CLOSED`, com "a próxima etapa ou o `/fabrica:avancar` a remove" | três textos, pelos PRs da branch que ele já lê (`number,state`). **Um único `MERGED`:** o texto atual. **Um único `CLOSED`:** "`<repo>`: a worktree da #<nº> está preservada: o PR #<pr> foi fechado sem merge. Ela ocupa uma das 3 vagas até você decidir ([como](../../docs/solucao-de-problemas.md))." **2 ou mais PRs, nenhum aberto:** "`<repo>`: a worktree da #<nº> está preservada: a branch tem mais de um PR e nenhum aberto. Decida você ([como](../../docs/solucao-de-problemas.md))." |
| `skills/spec/SKILL.md` e `skills/implementar/SKILL.md`, passo 2 | "remove as worktrees de PRs já fechados" | "remove as worktrees de PRs já mergeados (as de PR fechado sem merge ficam preservadas)". O uso da saída do `clean` não muda: só a saída `1` gera aviso |
| `skills/status/estados.md`, linha da worktree da issue | "removida depois do PR fechado" | "removida depois do merge do PR; a de PR fechado sem merge fica preservada ([ADR 0029](../../docs/adr/0029-fechamento-de-pr-nao-autoriza-descarte.md))". Labels, marcadores e estados não mudam |
| `scripts/dispatch.sh`, `templates/workflows/agente.yml`, `opencode/` | não leem a saída do `clean` (o OpenCode lê o texto das skills) | sem mudança |
| `scripts/test-issue-worktree.sh` | o caso `feat/40-x` (um `CLOSED` com `headRefOid` `aaaa` e um `MERGED`) espera `removida`. O caso `feat/43-x` (`CLOSED` com commit fora) espera `trabalho-local` | `feat/40-x` passa a esperar `pr-ambiguo`, e a fixture usa SHAs válidos. `feat/43-x` passa a esperar `pr-fechado`. O caso de remoção com um único `MERGED` (`feat/40-x` com só o PR `MERGED`, ou um caso novo equivalente) continua esperando `removida` |

### Alternativa enquanto a #278 não existe
O manual (`docs/solucao-de-problemas.md`) passa a orientar, para `pr-fechado` e `pr-ambiguo`: se a worktree estiver limpa, `git worktree remove <pasta>`, **sem** `--force`. Esse comando libera a vaga e mantém a branch local com os commits, e um `ensure` posterior reusa a branch. Apagar a branch fica como decisão separada do usuário. Nenhuma etapa da fábrica executa essa orientação.

## Telas
nenhuma (Interface: não)

## Critérios de aceite
| ID | Critério | Verificação |
|---|---|---|
| CA1 | Um único PR `CLOSED`, worktree limpa, `HEAD` igual ao `headRefOid`, branch publicada no remote local: `clean` imprime `mantida <nº> <branch> pr-fechado` e sai com `0`. A pasta, `refs/heads/<branch>` (com o mesmo SHA) e o reflog da branch continuam lá | unitário (`scripts/test-issue-worktree.sh`, repositório temporário com remote `--bare` e `gh` falso) |
| CA2 | Um único PR `CLOSED` e a worktree com 2 commits locais além do `headRefOid`: `pr-fechado`, e os 2 commits continuam alcançáveis por `refs/heads/<branch>` | unitário |
| CA3 | Um único PR `CLOSED`, branch nunca publicada e nenhuma outra ref contendo os commits (`git for-each-ref --contains <ponta>` só lista a branch): `pr-fechado`, e depois do `clean` a ponta continua alcançável pela branch, sem `git fsck` | unitário |
| CA4 | Um único PR `CLOSED` cujos commits foram aplicados por cherry-pick na `origin/main` (conteúdo igual, SHAs diferentes): `pr-fechado`, sem remoção | unitário |
| CA5 | Um único PR `CLOSED` e worktree suja: `pr-fechado`, sem remoção, e o arquivo não commitado continua lá | unitário |
| CA6 | Um PR `OPEN`: `em-andamento`. Sem PR: `em-andamento`. Um `CLOSED` antigo e um `OPEN` novo na mesma branch: `em-andamento`. Nenhum deles é removido | unitário |
| CA7 | Dois PRs, nenhum `OPEN`, com `{CLOSED, MERGED}` e com `{MERGED, MERGED}`, em que o `HEAD` está contido no `headRefOid` do mais recente: `mantida <nº> <branch> pr-ambiguo` nos dois casos, sem remoção | unitário |
| CA8 | Um único PR `MERGED`, limpa e contida: `removida <nº> <branch>`, sem a pasta e sem a branch local. Um único `MERGED` com arquivo não commitado, ou com commit fora do PR: `trabalho-local`. Pasta que não é worktree: `mantida <nome> - desconhecida`, intocada | unitário |
| CA9 | Um único `MERGED` e o `git status` falhando na worktree (índice ilegível com `chmod 000 .git/worktrees/<nº>/index`): `trabalho-local`, sem remoção | unitário |
| CA10 | Lote com 2 worktrees, a primeira elegível à remoção (um único `MERGED`, limpa e contida) e o `gh` falso falhando só na segunda consulta: saída `1`, nenhuma linha `removida`, as duas pastas e branches intactas e o stderr com o nome da segunda branch | unitário (`gh` falso que falha a partir da N-ésima chamada) |
| CA11 | Resposta inválida em qualquer worktree do lote, com a primeira elegível: texto que não é JSON; objeto em vez de lista; item sem `number`; `state` fora de `OPEN`/`CLOSED`/`MERGED` (ex.: `"DRAFT"`, `null`); `headRefOid` que não tem 40 hex (ex.: `"aaaa"`, maiúsculas). Em cada caso, saída `1`, nenhuma linha `removida` e nada removido | unitário |
| CA12 | Com 3 worktrees numéricas, sendo uma de PR `CLOSED` preservada, e uma pasta não numérica (ex.: `7-x`) em `.worktrees/`: `ensure` de uma quarta issue sai com `5`, não cria pasta nem branch e mantém a primeira linha do stderr no formato atual. O `ensure` da worktree preservada sai com `0` e o mesmo caminho. Com só 2 numéricas, mais a não numérica, o `ensure` de uma nova sai com `0` | unitário |
| CA13 | Na saída `5` do CA12, com o `gh` falso respondendo, o stderr tem uma linha por worktree numérica, com a classificação da tabela "Diagnóstico novo". A de PR `CLOSED` cita o número do PR e diz que a fábrica ainda não tem o descarte explícito. Com o `gh` falso falhando, cada linha diz `motivo desconhecido` e a saída continua `5`. No caminho de sucesso do `ensure` (criação e reuso), um `gh` falso que falha se chamado não é chamado | unitário |
| CA14 | Os consumidores acompanham o contrato. O `skills/avancar/SKILL.md` cita `pr-fechado` e `pr-ambiguo` entre as linhas de alerta. O `skills/status/SKILL.md` não diz mais que a worktree de PR `CLOSED` "a próxima etapa ou o `/fabrica:avancar` a remove" e tem os textos de `CLOSED` e de mais de um PR. O `skills/spec/SKILL.md`, o `skills/implementar/SKILL.md` e o `skills/status/estados.md` não dizem mais que a remoção é "depois do PR fechado" ou "de PRs já fechados" | unitário (`grep` no `scripts/test-issue-worktree.sh`, como o CA17 da SPEC-182) |
| CA15 | Fluxo real: num clone **temporário** do repositório, fora do `~/projetos/fabrica`, com o plugin da branch (`claude --plugin-dir <clone temporário>`), uma issue de teste com worktree e PR de teste fechado sem merge. O `/fabrica:avancar` mantém a worktree e a branch, e o relatório mostra `mantida <nº> <branch> pr-fechado`. No fim, a issue e o PR de teste recebem um comentário dizendo que eram teste, e o clone temporário é apagado | manual — `claude --plugin-dir <clone temporário>` na branch, com issue e PR de teste no próprio repositório |
| CA16 | A decisão histórica fica intacta: `git diff origin/main -- specs/SPEC-182.md` vem vazio, e o ADR 0014 mantém o texto da decisão (no máximo a linha de remissão do item "ADR 0014" em Decisões). O ADR 0029 existe com status, regra substituída, motivação, evidência do EXP-03A, limitações temporárias e relação com #277 e #278 | manual (revisor) |

## Rastreabilidade dos critérios originais da #275
| CA original | Nesta spec | Outra parte |
|---|---|---|
| CA1 — Preservação de PR `CLOSED` | integral: CA1, CA3, CA4 (limpa e `HEAD` igual, publicada, sem outra ref, cherry-pick) e CA2 e CA5 (commits locais e suja) | — |
| CA2 — Caminhos seguros | integral: CA6 (`OPEN` e sem PR), CA7 e CA8 (identidade ambígua ou desconhecida), CA8 e CA9 (trabalho local e suja), CA10 e CA11 (falha e resposta inválida abortam o lote) | — |
| CA3 — Limpeza automática após merge | não | #277 |
| CA4 — Descarte explícito | não | #278 |
| CA5 — Referência de recuperação | não | #277 |
| CA6 — Revalidação | não | #277 |
| CA7 — Concorrência | não | #277 |
| CA8 — Limite de worktrees | contagem da preservada, quarta com saída `5` e reuso: CA12. Diagnóstico: CA13 (a alternativa é a decisão manual documentada) | a liberação da vaga por remoção autorizada fica na #278 |
| CA9 — Regressões | linha `CLOSED` limpo e publicado: CA1 · commits locais: CA2 · sem outra ref, só preservação: CA3 · cherry-pick: CA4 · `OPEN`: CA6 · falha na segunda consulta: CA10 · fixtures de resposta inválida: CA11 · identidade desconhecida: CA7 e CA8 · limite de três: CA12 | `MERGED` tradicional, squash, destino arbitrário, mudança entre verificações e colisão ou falha da ref ficam na #277. Descarte explícito recuperado pela ref e autorizações inválidas ficam na #278 |

O comportamento atual de um único PR `MERGED` (CA8 desta spec) é **regressão preservada**, e não o CA3 original. Ele não confere destino, repositório nem ref de recuperação.

## Fora de escopo
- Ref local de recuperação, identidade ampliada do PR (`headRefName`, `baseRefName`, `isCrossRepository`, `mergedAt`), destino autorizado, revalidação e exclusão condicional da branch: #277.
- Novo protocolo de concorrência, `flock` ou posse. A posse por issue é da #273, que não é tocada.
- O comando `discard` e a liberação da vaga por remoção autorizada: #278.
- Arquivamento automático de worktrees. Nenhuma etapa executa a orientação manual do manual.
- Migrar as worktrees existentes, fazer limpeza distribuída, mudar o limite de 3 worktrees ou de 3 issues com `spec-aprovada`, alterar a #262 ou reabrir a SPEC-182.
- Repetir o EXP-03A. Os testes desta spec são fixtures novas e não reproduzem o experimento sobre o clone oficial.

## Desenho técnico
**Arquivos e módulos:**
- `scripts/issue-worktree.sh` (alterado):
  - `cmd_clean` ganha a validação do passo 3 e a tabela de decisão do passo 5. A expressão `jq` de hoje, `max_by(.number)`, sai. No lugar dela, uma função de classificação lê a lista inteira e devolve `classe` e dados, por exemplo `em-andamento`, `pr-ambiguo <números>`, `pr-fechado <n>`, `merged <n> <oid>` ou `invalida`.
  - A mesma função serve ao diagnóstico da saída `5` do `ensure`, sem remover nada.
  - Os comentários do topo trocam "remove as worktrees de PR fechado e limpas" por "remove as de um único PR mergeado, limpas e contidas no PR", citando o ADR 0029.
- `scripts/test-issue-worktree.sh` (alterado): CA1 a CA14, com os ajustes de fixture da tabela "Consumidores". O `gh` falso ganha um modo que falha a partir da N-ésima chamada (CA10) e um modo que registra chamadas (CA13).
- `skills/avancar/SKILL.md`, passo 1 e modelo do relatório; `skills/status/SKILL.md`, alerta de worktree; `skills/spec/SKILL.md` e `skills/implementar/SKILL.md`, passo 2; `skills/status/estados.md`, linha 40: o texto da tabela "Consumidores".
- Manual:
  - `docs/fluxo.md`, seção "Uma worktree por issue", item "Quem remove", com as limitações temporárias.
  - `docs/solucao-de-problemas.md`, item "Limite de worktrees (saída 5)" e item "Uma worktree de PR fechado não some": `pr-fechado`, `pr-ambiguo`, a alternativa manual sem `--force` e a ausência temporária do descarte explícito.
  - `docs/glossario.md`, verbete "Worktree da issue": "sai depois do merge do PR".
- `docs/adr/0029-fechamento-de-pr-nao-autoriza-descarte.md` (novo, nesta spec).
- `docs/adr/0014-uma-worktree-por-issue.md`: só se você confirmar a decisão abaixo.
- `.claude-plugin/plugin.json`: a implementação sobe a `version` (minor), conforme o `AGENTS.md`. Nesta etapa, nada muda.
- `AGENTS.md`: sem mudança. A descrição do `issue-worktree.sh` ("cria, reusa e limpa") continua correta.

**Dados:** nenhum. O estado continua local, nas pastas de `.worktrees/` e nas branches.

**Interfaces:**
- `issue-worktree.sh clean`: linhas `removida <nº> <branch>` e `mantida <nome> <branch|-> <motivo>`, com os motivos `em-andamento`, `pr-ambiguo`, `pr-fechado`, `trabalho-local`, `desconhecida` e `erro`. Saídas `0` e `1`.
- `issue-worktree.sh ensure <nº> <branch>`: saídas `0`, `1`, `2`, `3`, `4` e `5`, sem mudança. Na `5`, a primeira linha do stderr fica igual e as linhas de diagnóstico vêm depois.
- `issue-worktree.sh list`: sem mudança e sem `gh` (CA13 da SPEC-182).

**Decisões:**
- **Motivo próprio `pr-fechado` para todo PR único `CLOSED`, mesmo com trabalho local** (recomendação da triagem) — o fechamento é por si só o motivo da preservação, e uma regra só é mais fácil de ler e testar. Alternativa descartada: manter `trabalho-local`, que esconde a diferença entre trabalho não enviado e PR fechado. Também foi descartado dar prioridade a `trabalho-local` quando os dois valem.
- **Ambiguidade: 2 ou mais PRs sem nenhum aberto dão `pr-ambiguo`, e a remoção só segue com um único PR `MERGED`** (recomendação da triagem; diretriz da resposta do usuário) — é a política conservadora mínima para não descartar trabalho de um PR `CLOSED` escondido atrás de um mais recente, e o reflog da branch apagada pode ser a única ref dos commits do PR fechado. Isso muda o caso `{CLOSED, MERGED}` da suíte atual. Alternativa descartada: o "mais recente" da SPEC-182. Também foi descartado conferir se o `headRefOid` do PR fechado é ancestral do `HEAD`, que antecipa a verificação de identidade da #277.
- **Validação mínima do JSON** (recomendação da triagem) — lista, `number` inteiro, `state` conhecido e `headRefOid` com 40 hex bastam para o CA2 sem pedir campo novo ao `gh`. Alternativa descartada: ampliar agora para `headRefName,baseRefName,isCrossRepository,mergedAt`, que é a identidade da #277.
- **Diagnóstico só na saída `5`, por melhor esforço, pela mesma classificação do `clean`** (recomendação da triagem) — o `list` e o caminho de sucesso do `ensure` continuam sem `gh`, e a regra fica num lugar só. Alternativa descartada: o `clean` gravar uma nota local por worktree, que é mais um estado para manter coerente.
- **O `status` mantém a leitura própria (`list` + `gh pr list`) e só troca os textos** — o `status` só lê, e chamar o `clean` nele removeria worktrees. Alternativa descartada: um subcomando novo de classificação só leitura, que é mudança de interface fora do recorte.
- **A alternativa temporária é `git worktree remove` sem `--force`, mantendo a branch**, só no manual — ela libera a vaga sem perder ref e já foi usada no arquivamento da #245. Alternativa descartada: recomendar `--force` e `git branch -D`, que repete o caminho do EXP-03A.
- **Remissão no ADR 0014 (para você confirmar)** — recomendo acrescentar ao cabeçalho do ADR 0014 só a linha "Regra de remoção do `clean` substituída parcialmente pelo [ADR 0029](0029-fechamento-de-pr-nao-autoriza-descarte.md)", sem tocar no texto da decisão, para quem chega pelo ADR antigo achar o novo. Alternativa: não editar o ADR 0014, deixando a remissão só no ADR 0029 e na SPEC-275.

**Fontes da documentação:**
- gh 2.106.0 — `gh pr list --help` (`--head`, `--state`, `--json`, campos `number`, `state`, `headRefOid`).
- git 2.53.0 — `git worktree remove` (sem `--force` recusa worktree suja), `git status --porcelain`, `git merge-base --is-ancestor`, `git for-each-ref --contains`: não verificada nesta etapa além da versão. São os mesmos comandos já usados pelo script.
- jq 1.8.1 — `type`, `all`, `test`: não verificada (uso básico, o mesmo da suíte atual).

**ADR:** [docs/adr/0029-fechamento-de-pr-nao-autoriza-descarte.md](../docs/adr/0029-fechamento-de-pr-nao-autoriza-descarte.md) (proposto). Ele substitui parcialmente o ADR 0014 na regra de remoção.

## Testes
- `bash scripts/test-issue-worktree.sh`: CA1 a CA14. Cada fixture cria o próprio repositório temporário em `mktemp -d`, com remote `--bare` local e o `gh` falso em `FABRICA_GH_BIN`. Nenhum teste toca o clone oficial nem o GitHub.
  - CA1 a CA5: monte a branch, o PR falso e o estado local, rode o `clean` e confira a linha, a pasta, `git rev-parse refs/heads/<branch>` antes e depois, `git reflog show <branch>` não vazio e, no CA3, `git for-each-ref --contains`.
  - CA4: faça o cherry-pick dos commits na `main` do remote antes do `clean`.
  - CA7: dois objetos no JSON falso.
  - CA9: `chmod 000` no índice da worktree e restauração no `trap`.
  - CA10: contador de chamadas no `gh` falso.
  - CA11: um caso por variante de resposta inválida.
  - CA12 e CA13: 3 worktrees numéricas e uma `7-x`, com o `gh` falso respondendo, falhando e registrando chamadas.
  - CA14: `grep` nos `SKILL.md` e no `estados.md`.
- As suítes que já existem continuam verdes, em especial `bash scripts/test-protect-main.sh` (CA14 da SPEC-182).
- CA15 e CA16: verificação manual, descrita na tabela.

## Passos de produção
nenhum

## Riscos e dúvidas
- **Vagas presas:** até a #278, cada PR fechado sem merge prende uma das 3 vagas até você decidir. O diagnóstico e o manual dizem isso, mas o fluxo fica mais lento enquanto houver worktrees assim.
- **Squash segue arriscado até a #277:** a remoção após `MERGED` continua deixando os originais inalcançáveis no squash, que é o merge padrão. A Parte 1 não muda isso, e o ADR 0029 registra a limitação.
- **Mudança na suíte da SPEC-182:** o caso `{CLOSED, MERGED}` da suíte atual deixa de remover. Quem usava uma branch reaproveitada depois de um PR fechado verá `pr-ambiguo` até decidir à mão.
- **Conflito textual com a #262:** a branch `feat/262-review-result-operacional` altera `skills/spec/SKILL.md` e `skills/status/estados.md`. O segundo PR a entrar faz rebase. Não há dependência funcional.
- **CA15 usa o GitHub:** o teste pede uma issue e um PR de teste no próprio repositório e um clone temporário. Ele não ocupa vaga no clone oficial.

## Histórico
- 2026-12-01: criação (Parte 1 da divisão aprovada; Partes 2 e 3 em #277 e #278).
