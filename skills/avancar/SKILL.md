---
name: avancar
description: Avança uma issue no repositório atual até o próximo portão humano, rodando triagem, spec, implementação ou revisão na sessão do harness. Use quando quiser continuar o fluxo sem chamar cada etapa.
argument-hint: "[número da issue]"
disallowed-tools: AskUserQuestion
---

# Avançar uma issue

Issue: $ARGUMENTS

Antes de avançar, leia [Autorização de operações](../etapas/regras.md#autorização-de-operações). Quando a próxima etapa for `spec`, `implementar` ou `revisar`, aplique também [Vínculo com a worktree](../etapas/regras.md#vínculo-com-a-worktree) antes de alterar arquivos ou SPEC.

## 1. Escolher e ler
- Confira o `gh` com `bash <diretório base desta skill>/../../scripts/check-gh.sh`. Use somente o repositório atual.
- **Precondições de interrupção segura:** o `scripts/issue-state.py` não substitui todas as precondições da etapa. Informe o motivo e **pare** (sem iniciar implementação ou revisão) diante de qualquer uma destas situações:
  - falha na verificação do `gh` ou em qualquer coleta obrigatória (issue, PRs, detalhes do PR aberto, `acao-status.py` com `acao-externa` ou `timeline` com `em-andamento`);
  - issue fechada (`state != OPEN`) ou sem a label `agente` (fora do fluxo);
  - `em-andamento` **recente** (regra do limite de 2 h abaixo);
  - PR aberto sem `headRefOid` válido (SHA hexadecimal de 40 caracteres) ou falha ao ler `comments`/`reviews`;
  - consulta inconclusiva (`prs: null`, `pr-consulta-inconclusiva` ou listagem truncada no teto);
  - inconsistência de estado (`inconsistencia != -`).
- **Sem número (completude garantida, sem truncamento silencioso):** liste todas as issues abertas com `agente` no repositório atual com payload mínimo via `gh api "repos/{owner}/{repo}/issues?state=open&labels=agente&per_page=100" --paginate --slurp --jq '[.[][] | select(.pull_request == null) | {number, title, updatedAt: .updated_at}]'` (ou `gh issue list --label agente --state open --limit 100 --json number,title,updatedAt` conferindo `len < 100`; se atingir o teto ou falhar, declare consulta inconclusiva e pare). Avalie as candidatas com a coleta mínima abaixo e escolha a mais perto do merge cuja próxima etapa seja do agente (em empate, o menor número). Trabalhe em uma issue por execução.
- **Coleta mínima da issue (com `scripts/issue-state.py`):**
  1. `gh issue view <nº> --json number,state,labels,comments > <issue.json>`. Confirme `state == OPEN` e presença da label `agente`.
  2. `python3 <diretório base desta skill>/../../scripts/issue-state.py branch <issue.json>` para obter `<branch>`.
  3. **PRs (distinção obrigatória):**
     - **Ausência confirmada (`prs: []`):** apenas se `<branch>` for vazia ou se `gh pr list --head "<branch>" --state all --limit 100 --json number,state,isCrossRepository,isDraft,url,reviewDecision,statusCheckRollup,updatedAt,mergedAt,headRefOid,body` concluir com sucesso retornando `< 100` itens e nenhum PR do próprio repositório.
     - **Consulta inconclusiva (`prs: null`):** se `gh pr list` falhar, retornar payload inválido ou `>= 100` itens, ou se o PR aberto inequívoco falhar em `gh pr view <pr> --json comments,reviews` ou não trouxer `headRefOid` de 40 hex. Pare e informe estado desconhecido.
     - **Associação ambígua (`pr-associacao-ambigua`):** detectada por `python3 <diretório base desta skill>/../../scripts/issue-state.py pr <lista.json>`. Mostre os números e URLs dos PRs candidatos ao operador e aguarde resolução humana.
     - Havendo um único PR aberto inequívoco, enriqueça-o com `gh pr view <pr> --json comments,reviews` e valide `headRefOid` antes de avaliar o estado.
  4. **Ação externa (somente com label `acao-externa`):** rode `gh api repos/{owner}/{repo}/issues/<nº>/comments --paginate --slurp > <comentarios.json>` e `python3 <diretório base desta skill>/../../scripts/acao-status.py <comentarios.json>`. Falha interrompe; sem a label, use `acao: null`.
  5. **Limite de 2 h de `em-andamento` (somente com label `em-andamento`):** consulte `gh api repos/{owner}/{repo}/issues/<nº>/timeline --paginate --slurp` para o último evento `labeled` de `em-andamento` e calcule a diferença $\Delta = t_{\text{agora}} - t_{\text{evento}}$:
     - $\Delta < 7200\text{ s}$ (estritamente menor que 2 h, inclusive $\Delta \le 0$ por diferença de relógio): **recente** — pare e informe execução legada em andamento;
     - $\Delta \ge 7200\text{ s}$ (exatamente 2 h no limite ou maior): **esquecida** — não bloqueia o avanço;
     - falha na `timeline`, evento `labeled em-andamento` ausente ou timestamp inválido: trate como **consulta inconclusiva** e pare.
  6. Monte `<pacote.json>` (`{"issue": ..., "acao": ..., "prs": ...}`) e rode `python3 <diretório base desta skill>/../../scripts/issue-state.py state <pacote.json>`.
- **Fallback condicional:** consulte apenas a seção pertinente de [estados.md](../status/estados.md) (por busca ou intervalo de linhas) somente quando `quem=usuario`, `inconsistencia != -` ou houver ambiguidade que exija explicação ao operador.

## 2. Executar até o portão
Invoque a etapa pela ferramenta nativa de skills, com apenas o número da issue como argumento. No Claude Code, use `Skill` com o nome `fabrica:<etapa>` e o número em `args`. Em um harness sem invocação equivalente, carregue a instrução vinculada na tabela e execute-a na sessão atual. Preserve o modelo, o esforço e as evidências no encadeamento.

| Próxima etapa (`etapa` em `issue-state.py`) | Skill |
|---|---|
| `triagem` | [triagem](../triagem/SKILL.md) |
| `spec` | [spec](../spec/SKILL.md) |
| `implementar` | [implementar](../implementar/SKILL.md) |
| `revisar` | [revisar](../revisar/SKILL.md) |

Releia os fatos da mesma issue depois de cada passagem repetindo apenas a coleta mínima, as precondições e `issue-state.py`. Continue enquanto houver nova etapa de agente e avance no máximo quatro etapas (teto inclusivo). Pare no primeiro portão humano, sem progresso, diante de falha, ou se o mesmo estado e etapa se repetirem. Se chegar a um portão humano, informe a decisão pendente e o link correspondente.

A aprovação da SPEC, a resposta a perguntas, a aprovação do PR e o merge são do usuário. As etapas registram seus próprios resultados. Deixe labels de modelo e o sinal legado `em-andamento` a cargo de quem os usa.
