# Regras comuns das etapas

Regras que valem para mais de uma etapa. Cada `SKILL.md` de etapa manda ler este arquivo e diz quais seções se aplicam a ela; aplique só essas. Onde aparece `<etapa>`, use o nome que a remissão da skill informa. O `<diretório base desta skill>` é o da skill da etapa, não esta pasta. As exceções e os casos próprios de cada etapa estão no `SKILL.md` dela.

## Autorização de operações

- Antes de comentar, alterar labels, fazer push, publicar telas ou criar ou editar PR, confira se a autorização do usuário ou da execução delegada cobre a operação, o repositório e a demanda. Carregar a skill só carrega instruções. Se faltar autorização, informe o passo pendente e pare antes da operação. Uma autorização válida para a demanda pode ser reutilizada no encadeamento até o limite concedido.
- Só o usuário aprova a SPEC, responde por si, aprova o PR e autoriza o merge. Aplique as proteções da `main`, de produção e as restrições a operações destrutivas em qualquer forma de invocação.

## Corpo por arquivo
- Publique todo corpo de issue, comentário ou PR a partir de um arquivo: escreva-o com a ferramenta Write na pasta temporária da sessão e passe `--body-file <arquivo>` ao `gh`. Não monte o corpo com heredoc, `echo`, `--body` ou stdin: o hook `protect-main` lê o texto do comando Bash e barra corpos que citam as opções que desligam os hooks do git.

## Plano B
- Se um `gh pr edit` ou um `gh issue edit` falhar por um erro do próprio `gh`, use o plano B de [../setup/gh.md](../setup/gh.md#plano-b-por-rest) e avise no chat.

## Label inexistente
- Uma label que não existe não é erro do `gh`: o plano B não se aplica. Se `gh issue edit` falhar porque uma label não existe, pare, comente na issue e diga no chat: "A label `<label>` não existe neste repositório. Rode `/fabrica:setup` e repita a etapa." Não crie a label sozinho.

## Marcador
- Todo comentário seu, na issue ou no PR, começa com o marcador `<!-- fabrica:<etapa> -->` numa linha própria. Os comentários do agente e do usuário saem da mesma conta do GitHub, e o marcador é o que os distingue (veja [estados.md](../status/estados.md)).

## Linha de custo
- A medição é opcional. Se a sessão já fornece uma linha de custo, anexe-a ao comentário apontado pela etapa. A ausência de medição não afeta a etapa. A coleta histórica fica no comando de métricas.

## Vínculo com a worktree
- Criar a worktree com `issue-worktree.sh ensure` não muda o diretório nem o workspace do harness já aberto. Antes de alterar código ou SPEC (`specs/SPEC-<nº>.md`), confirme:
  1. a identidade da issue e a branch esperada;
  2. a worktree esperada (`<wt>`, em `<clone>/.worktrees/<nº>`, sem criar worktree redundante com `--worktree` ou `-w` do harness quando a da issue já existe);
  3. a raiz efetiva das ferramentas (`pwd` ou workspace da sessão) e as proteções aplicáveis (hooks ativos e sandbox ou permissões do harness).
- Se a raiz efetiva da sessão não estiver em `<wt>` e o harness não trocar o workspace de modo confiável, pare antes de editar arquivos e informe o comando mínimo para abrir a sessão já em `<wt>`:
  - Claude Code: `cd <wt> && claude`
  - Codex CLI: `codex -C <wt> -P <perfil>`
  - OpenCode: `cd <wt> && opencode` (ou sessão com `location.directory=<wt>`)
  - Antigravity (`agy`): `cd <wt> && agy`
- Preserve a convenção `.worktrees/<número>` e não faça limpeza automática de worktrees.
