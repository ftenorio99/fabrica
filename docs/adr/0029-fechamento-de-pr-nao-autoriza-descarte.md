# ADR 0029: Fechar o PR não autoriza descartar a worktree

**Status:** proposto · **Data:** 2026-12-01 · **Origem:** issue #275 (Parte 1 da divisão aprovada; Partes 2 e 3 nas issues #277 e #278)

**Relação com o ADR 0014:** substitui parcialmente o [ADR 0014](0014-uma-worktree-por-issue.md), só na regra de remoção do `clean` ("remove as de PR fechado"). As demais decisões do ADR 0014 continuam valendo. A decisão histórica do ADR 0014 e da [SPEC-182](../../specs/SPEC-182.md) não é reescrita: ela continua registrando o que foi decidido em 2026-11-18.

## Contexto
A SPEC-182 e o ADR 0014 criaram uma worktree por issue em `<clone>/.worktrees/<nº>`. O `scripts/issue-worktree.sh clean`, implementado no PR #187 (`8c47586039de10b256320250d3677c4b79699492`), remove a worktree e apaga a branch local (`git branch -D`) quando o PR mais recente da branch está `MERGED` **ou** `CLOSED`, o `git status --porcelain` está vazio e o `HEAD` é igual ao `headRefOid` do PR ou ancestral dele. O CA16 da SPEC-182 chegou a usar o fechamento sem merge como procedimento de verificação. O comportamento cumpre a SPEC-182.

O problema é tratar o fechamento como autorização de descarte. A evidência vem da OP-06, no experimento **EXP-03A**, que rodou o script do baseline `09ad465765a6bb7a3f08061407df566690d3f372` (versão `0.71.0`) em repositórios descartáveis com um `gh` simulado. Os resultados estão registrados na #275:
- Num PR `CLOSED`, sem integração e sem outra referência, a limpeza removeu a worktree, a branch e o reflog dela. Dois commits ficaram inalcançáveis pelas refs e pelos reflogs. Os objetos continuavam no repositório, e o experimento só recuperou os commits localizando a ponta com `git fsck`.
- No merge tradicional, a `main` manteve os commits originais alcançáveis. No squash e no cherry-pick, o conteúdo chegou à `main` com outros SHAs, e os originais ficaram inalcançáveis depois da limpeza.

Remover uma referência não apaga os objetos de imediato. A perda definitiva depende de uma coleta posterior e da falta de outra cópia. Mesmo assim, o histórico normal deixa de chegar aos commits, e a recuperação passa a exigir uma ferramenta de baixo nível.

## Decisão
- **O fechamento de um PR sem merge não autoriza o descarte.** O `clean` preserva a worktree e a branch local de uma branch cujo único PR está `CLOSED`, com a linha `mantida <nº> <branch> pr-fechado`. Isso vale também quando a worktree está limpa, quando o `HEAD` é igual ao `headRefOid`, quando a branch foi publicada, quando não existe outra referência durável e quando o conteúdo já foi integrado à mão.
- **A ambiguidade preserva.** O `clean` não escolhe sozinho o PR mais recente. Se a branch tem mais de um PR e nenhum aberto, a worktree fica preservada com `mantida <nº> <branch> pr-ambiguo`. Com algum PR aberto, ela continua `em-andamento`.
- **A remoção automática só ocorre com um único PR, e ele `MERGED`.** Nesse caso, a regra do ADR 0014 continua como está até a Parte 2: worktree limpa, `HEAD` contido no `headRefOid`, `git worktree remove` e `git branch -D`.
- **Uma falha ou uma resposta inválida preserva o lote.** Se o `gh` sai com erro, mesmo imprimindo JSON, ou responde fora do contrato em qualquer consulta, nenhuma worktree é removida, nem as que já estavam elegíveis, e o `clean` sai com `1`. O stderr distingue o erro de parsing (stdout vazio, que não é JSON ou com mais de um valor) da resposta semanticamente inválida (não é lista, item que não é objeto, `number` que não é inteiro ≥ 1, `number` repetido, `state` desconhecido, `headRefOid` fora de `^[0-9a-f]{40}$`).
- **Só uma resposta comprovadamente completa afirma "exatamente um PR".** A consulta pede `--limit 30`, o padrão documentado do `gh`, agora explícito. Como a ajuda do `gh` não documenta total nem resposta parcial, uma lista com 30 itens é tratada como possivelmente incompleta e nunca autoriza remoção: ela cai em `em-andamento` ou `pr-ambiguo`.
- **O teto continua em 3.** Uma worktree preservada continua contando no limite de 3 worktrees de issue, que conta as worktrees registradas no Git diretamente abaixo de `.worktrees/` e com nome numérico. Na saída `5`, o `ensure` diz, por melhor esforço, a classificação de cada worktree contada. Uma worktree removível aparece como elegível pela regra atual, sem promessa de remoção: a próxima etapa reavalia antes de remover.

**Regra substituída:** no ADR 0014, o item "remove as de PR fechado (`clean`)" passa a ser lido como "remove só as de um único PR `MERGED`, limpas e contidas no PR. As de PR fechado sem merge ou com identidade ambígua ficam preservadas".

## Limitações temporárias
Estas limitações são da Parte 1, e as issues #277 e #278 tratam delas. Nada aqui declara implementado o que elas vão entregar.
- **Não há descarte explícito.** Enquanto a #278 não estiver integrada, uma worktree de PR fechado ocupa uma das 3 vagas até o usuário decidir fora da fábrica. A alternativa documentada é arquivar à mão, com autorização explícita do usuário e as pré-condições do manual: `git worktree remove <pasta>` **sem** `--force`, mantendo a branch local com os commits. O `remove` sem `--force` recusa alteração rastreada e arquivo não rastreado, mas não protege arquivos ignorados, e manter a branch não preserva os metadados próprios da worktree (reflog do `HEAD` dela, índice, refs por worktree, `config.worktree`). Por isso o manual pede revalidação logo antes e backup independente quando necessário. A fábrica não ganha comando de arquivamento.
- **A identidade do PR não é conferida.** O `--head` do `gh` não aceita `<owner>:<branch>`, e um PR de fork com o mesmo nome de branch pode entrar na contagem. A identidade completa é da #277.
- **A limpeza após merge segue como antes.** Até a #277, a limpeza após `MERGED` segue a regra atual. Ela não confere repositório, branch de destino nem `isCrossRepository`, não cria ref de recuperação e não faz a exclusão condicional da branch. No squash, que é o merge padrão da fábrica, os commits originais continuam ficando inalcançáveis depois da remoção. A Parte 1 não promete segurança integral da limpeza após merge, e os diagnósticos dizem isso.
- **A concorrência não é protegida.** A Parte 1 não cria lock nem posse. A serialização cooperativa é o CA7 original, que fica na #277. A posse cooperativa por issue da SPEC-273 está integrada desde a `0.73.0` (ADR 0028) como prova offline em fixtures, sem uso operacional em worktrees reais e sem integração com skills, dispatcher ou limpeza. Esta parte não a usa nem a altera.

## Relação com as Partes 2 e 3
- **#277, limpeza segura após merge:** identidade do PR e destino autorizado, ref local de recuperação verificada, revalidação antes de remover, falhas parciais e pré-condições de concorrência cooperativa. Quando for especificada, ela acrescenta a sua decisão a este ADR ou a um ADR próprio que o cite.
- **#278, descarte explicitamente autorizado:** uma operação separada, vinculada a PR, branch e SHA, que reaproveita a ref e a revalidação da #277 e libera a vaga sob o mesmo teto.

## Alternativas consideradas
| Alternativa | Por que não |
|---|---|
| Manter `CLOSED` igual a `MERGED` (regra do ADR 0014) | É o caminho reproduzido no EXP-03A, que deixa commits inalcançáveis sem nenhum ato explícito do usuário. |
| Preservar o `CLOSED` só quando houver trabalho local (motivo `trabalho-local`) | Uma worktree limpa e publicada também perde o reflog e a branch local, e o motivo esconde a diferença entre trabalho não enviado e PR fechado. |
| Continuar usando o PR mais recente quando há vários | O usuário descartou essa opção ao aprovar a divisão: com mais de um PR, a identidade fica ambígua. |
| Entregar a Parte 1 junto com a ref de recuperação e o descarte | O tamanho passa de 2 dias. A divisão aprovada entrega antes a proteção principal, com menor risco. |

## Consequências
- Fechar um PR deixa de ter efeito destrutivo local. Só um merge confirmado, num único PR, libera a remoção automática.
- Worktrees de PR fechado passam a ocupar vaga até o usuário decidir. A saída `5` do `ensure`, o `/fabrica:avancar` e o `/fabrica:status` mostram essas worktrees e o motivo.
- O contrato de saída do `clean` ganha dois motivos, `pr-fechado` e `pr-ambiguo`, sem mudar o formato das linhas nem as saídas `0` e `1`. O `avancar` e o `status` acompanham a mudança.
- O CA16 da SPEC-182 não serve mais como procedimento atual de verificação, porque um PR fechado sem merge agora preserva a worktree. A SPEC-182 continua como registro histórico.
