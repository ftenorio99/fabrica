---
name: spec
description: Escreve ou ajusta a spec de uma issue já triada em specs/SPEC-<nº>.md, com critérios de aceite verificáveis e desenho técnico, e aplica a label spec-pronta para aprovação do usuário. Use depois da triagem, ou para incorporar pedidos de ajuste na spec. Não escreve código.
argument-hint: "<número da issue> [ajustes pedidos]"
---

# Spec da issue

Argumentos: $ARGUMENTS (o primeiro é o número da issue; o resto é opcional, só para uso manual: ajustes que o usuário digitou no chat). Os ajustes pedidos vêm dos comentários da issue (passo 3), lidos com `gh` ([ADR 0008](../../docs/adr/0008-texto-externo-fora-do-prompt.md)).

A spec é o contrato entre o usuário e quem implementa: ela é aprovada **antes** de qualquer código, e a implementação e a revisão são conferidas contra ela. Escreva para um implementador que não participou da conversa.

**Regras comuns:** antes de seguir, leia [../etapas/regras.md](../etapas/regras.md) e aplique as regras dele com `<etapa>` = `spec`: corpo por arquivo; plano B; label inexistente; marcador; linha de custo.

Confira a [autorização de operações](../etapas/regras.md#autorização-de-operações) antes de escrever no GitHub.

## 1. Pré-requisitos
- **`gh`:** rode `bash <diretório base desta skill>/../../scripts/check-gh.sh`. Se a linha não for `ok`, pare antes de ler ou escrever no GitHub, como diz [../setup/gh.md](../setup/gh.md).
- `gh issue view <nº> --json number,title,body,labels,comments`
- Precisa existir um comentário de triagem (`<!-- fabrica:triagem -->`) e a issue não pode ter `precisa-info`. Se faltar triagem, pare e indique `/fabrica:triagem <nº>`.
- **Fonte do escopo:** leia a linha `Fonte do escopo` da tabela do comentário de triagem mais recente. Se tiver um caminho, confirme que o arquivo existe na `main` com `gh api repos/{owner}/{repo}/contents/<caminho> --jq .path`, antes de qualquer escrita. Se falhar, **não escreva a spec**: comente com `<!-- fabrica:spec -->` dizendo qual arquivo falta, aplique `precisa-info`, remova `spec-pronta` se houver e diga no chat. Sem caminho (`—`) ou sem a linha, siga.
- Se a issue já tiver `spec-aprovada`, pare: mudar uma spec aprovada exige que o usuário remova a label primeiro.
- **Saída do atalho:** se a issue não tem comentário de spec e a triagem mais recente tem `**Atalho:** sim`, leia [ajuste-e-atalho.md](ajuste-e-atalho.md) para conduzir a saída do atalho.

## 2. Branch
- Use o tipo da triagem e um resumo curto do título: `<tipo>/<nº>-<descricao-curta>` (na saída do atalho, use o `**Branch:**` da spec curta).
- **Worktree da issue** ([ADR 0014](../../docs/adr/0014-uma-worktree-por-issue.md)): rode `bash <diretório base desta skill>/../../scripts/issue-worktree.sh ensure <nº> <branch>`. Guarde a última linha impressa como `<wt>` (`<clone>/.worktrees/<nº>`). Se falhar, pare sem commit e repita no chat a mensagem do script (saída 5 = limite de 3 worktrees; não comente na issue).
- Aplique [Vínculo com a worktree](../etapas/regras.md#vínculo-com-a-worktree) antes de escrever a SPEC: confirme issue, branch, `<wt>`, raiz efetiva e proteções aplicáveis; se o harness não estiver ancorado em `<wt>`, pare e informe o comando mínimo para abrir a sessão lá.
- Daqui em diante, rode todo comando `git`, `make` e `gh pr` como `cd <wt> && …`, no mesmo comando, e leia e escreva arquivos do repositório pelo caminho absoluto dentro de `<wt>`. Nunca troque a branch do clone principal.

## 3. Ler
- A issue, os comentários (inclusive respostas às perguntas da triagem) e o comentário de triagem mais recente, com a seção `**Recomendações levadas para a spec:**`, se houver. Ignore comentários de lição (`<!-- fabrica:licao`) e de recusa de par ([estados.md](../status/estados.md)).
- **Ajustes pedidos:** saem da issue, não do argumento:

  | Situação | Ajustes pedidos |
  |---|---|
  | Spec existente e comentários do usuário depois do último `<!-- fabrica:spec -->` | esses comentários |
  | Atalho, sem comentário de spec, e comentários do usuário depois da triagem mais recente | esses comentários |
  | Texto de ajuste no argumento (uso manual) | vale junto com os comentários |
  | Spec existente, sem comentário novo do usuário e sem texto no argumento | nenhum: pare sem commit nem comentário e diga no chat |
  | Issue triada, sem spec | primeira rodada: não há ajustes a ler |
- **Recuperação seletiva e validade do contexto:** liste arquivos ou busque símbolos (`ls`, `rg`/`grep`) antes de abrir arquivos e leia apenas intervalos ou seções pertinentes (`StartLine`/`EndLine` ou equivalente). Leia somente as seções de `docs/prd.md` ligadas à issue, os ADRs e specs pertinentes e o código real que será tocado — expandindo a leitura sempre que houver ambiguidade de requisito, dependência entre módulos, impacto transversal ou dúvida de contrato. Restrinja comandos `gh` aos campos `--json` necessários e filtre saídas longas (ex.: `gh <comando> --help | rg ...`). Em encadeamento na mesma sessão (`avancar`), reutilize contexto estático já carregado (`AGENTS.md`, seções do PRD) somente enquanto permanecer válido para a referência Git e o escopo atuais, fazendo releitura pontual diante de mudança de baseline, troca de worktree, divergência ou dúvida relevante — nunca dispensando a verificação fresca da issue, da `Fonte do escopo` e do `Vínculo com a worktree`.
- **Interface:** leia a linha `Interface` da triagem mais recente (sem a linha, trate como `não`). Somente com `Interface: sim`, confira `docs/design.md` e leia [interface-e-telas.md](interface-e-telas.md).
- **Bibliotecas e CLI do `gh`:** somente quando o desenho técnico envolver decisão de biblioteca ou citar flags/`--json` do `gh`, leia [bibliotecas-e-gh.md](bibliotecas-e-gh.md). Para decisões que precisem de pesquisa técnica adicional, use [Pesquisar](../pesquisar/SKILL.md).

## 4. Escrever
- Preencha `<diretório base desta skill>/template.md` (sempre o modelo do plugin) e salve em `specs/SPEC-<nº>.md`. Em rodada de ajuste, edite a spec existente e registre o ajuste no histórico dela.
- **Ajuste de spec aprovada antes ou criação de ADR:** se a timeline registrar aprovação anterior desta SPEC (com `spec-aprovada` já removida) ou se alguma decisão afetar além desta issue exigindo ADR, leia [ajuste-e-atalho.md](ajuste-e-atalho.md).
- **Arquivos e módulos:**
  - Procure no código pelo formato ou símbolo que muda (marcador, campo, componente, export, função ou contrato) para mapear produtores e consumidores pertinentes.
  - Para cada arquivo novo que substitui outro, informe o anterior, o substituto, se o anterior é removido ou mantido e os consumidores afetados.
  - Quando criar arquivos ou diretórios usados em tempo de execução, confira se empacotamento, build, regras de cópia e inventários de distribuição (ex.: `public/`, `standalone`, `Dockerfile`, inventários de plugin) os incluem.
- **Critérios de aceite:** numere como CA1, CA2… Cada um descreve comportamento observável e diz como será verificado (unitário, e2e ou manual). Evite termos vagos; use números quando houver.
  - **Antes ou depois do merge:** um CA que depende do plugin instalado usa `claude --plugin-dir <clone>` na branch; o que depende de publicar no GitHub usa issue/PR de teste fechado ao fim ou repositório de teste; execução interativa com o usuário não tem caminho antes do merge. Sem caminho antes do merge, use `depois do merge — <motivo>` (nunca use quando houver caminho antes do merge).
  - **Casos de borda:** defina explicitamente (com CA próprio) o comportamento nas bordas de regras com limite (se o limite é inclusivo, o que ocorre no próprio limite e em resultado negativo/vazio) e de regras que transferem/herdam dados entre itens quando o destino muda de tipo.
  - **Casos adversariais:** somente se a spec tiver ao menos um CA verificado por `e2e`, leia [casos-adversariais.md](casos-adversariais.md) e aplique a tabela. Sem CA `e2e`, não acrescente CAs nem a linha `**Casos adversariais não aplicáveis:**`.
- **Produção:** operações com efeito em dados rodam só contra dev ou homologação ([ADR 0006](../../docs/adr/0006-producao-fora-do-alcance-do-agente.md)). Liste passos em produção em "Passos de produção" sem depender deles nos CAs; sem passo, escreva "nenhum".
- **Decisões e recomendações da triagem:** para cada escolha técnica, indique opção, justificativa em uma frase e alternativa descartada. Cada item de `**Recomendações levadas para a spec:**` da triagem vira decisão marcada com `(recomendação da triagem)`, salvo se contestada por comentário do usuário.
- **Telas e Design system:** com `Interface: não` (ou sem a linha), não mexa em `docs/design.md` e escreva em `## Telas` apenas `nenhuma (Interface: não)`. Com `Interface: sim`, siga [interface-e-telas.md](interface-e-telas.md).
- Mantenha o tamanho da triagem; se crescer além disso, pare e proponha dividir a issue.

## 5. Publicar
- Commit na branch: `docs: adiciona spec da issue #<nº>` (ou `docs: ajusta spec da issue #<nº>` em ajuste), incluindo ADR e `docs/design.md` novo, se houver. Faça `git push -u origin <branch>`.
- **Identidade da spec:** depois do push, rode `python3 <diretório base desta skill>/../../scripts/issue-state.py spec-identity <nº> <dono>/<repo>` em `<wt>` e cole as três linhas (`**Commit:**`, `**Blob:**`, `**Permalink:**`) no comentário. Se falhar, resolva antes de publicar.
- Comente na issue (`gh issue comment <nº> --body-file <arquivo>`) no formato abaixo (inclua o bloco de mudança de spec aprovada apenas no caso de [ajuste-e-atalho.md](ajuste-e-atalho.md)):

  ```markdown
  <!-- fabrica:spec -->
  ## Spec pronta para aprovação

  **Spec:** [specs/SPEC-<nº>.md](https://github.com/<dono>/<repo>/blob/<branch>/specs/SPEC-<nº>.md)
  **Branch:** `<branch>`
  <as três linhas do spec-identity: **Commit:**, **Blob:** e **Permalink:**>

  **Objetivo:** <uma frase>

  **Critérios de aceite:**
  - CA1: <resumo>
  - CA2: <resumo>

  **Decisões para você confirmar:**
  - <decisão e alternativa descartada>
  - <decisão> (recomendação da triagem) e alternativa descartada

  Para aprovar, aplique a label `spec-aprovada`. Para pedir ajustes, comente aqui e rode `/fabrica:spec <nº>`.
  ```
- **Linha de custo:** quando disponível, acrescente ao comentário da SPEC.
- `gh issue edit <nº> --add-label spec-pronta`.
- Diga ao usuário no chat que a spec está pronta e onde revisar.

## Regras
- Não escreva código de produção nem testes. A spec descreve; a implementação é a próxima etapa.
- Não aplique `spec-aprovada`: só o usuário aplica.
- Não invente requisitos. Se surgir uma lacuna de negócio, pergunte na issue, aplique `precisa-info` e remova `spec-pronta`.
