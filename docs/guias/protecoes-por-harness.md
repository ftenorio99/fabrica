# Proteções operacionais e perfis por harness

Este guia resume o que cada mecanismo de segurança da Fábrica garante hoje, o que depende de configuração nativa do harness e o que ainda não foi validado em execução real.

## Níveis de proteção

| Nível | O que faz | Exemplo |
|---|---|---|
| **Proteção contra erro operacional** | Barra erros inocentes em chamadas de ferramenta | `hooks/protect-main.sh`, `hooks/protect-worktree.sh`, `hooks/protect-production.sh` |
| **Permissão de ferramenta** | Restringe ferramentas nativas do harness antes da execução | `permissions.deny` no Claude, `permission.edit` no OpenCode |
| **Confinamento pelo sistema operacional** | Kernel (Landlock / Bubblewrap / Seatbelt) impede escrita fora da fronteira, inclusive via shell | `codex sandbox` com perfil, `sandbox` do Claude para Bash |
| **Limitação conhecida** | Lacuna reproduzida que os hooks não fecham sozinhos | Shell no OpenCode, janela de boot do OpenCode, `refs/heads/main` no Codex |
| **Capacidade não validada** | Documentada pelo fornecedor, mas sem validação experimental local com modelo | `--sandbox` do Antigravity, `sandbox.filesystem.denyWrite` e `--resume` no Claude (E-R1), janela com modelo no OpenCode (E-R3), `codex exec` equivalente ao `codex sandbox` (E-R4) |

## Matriz resumida por harness

| Harness | Ferramenta de arquivo | Shell | Revisor somente leitura | Sessão ↔ worktree |
|---|---|---|---|---|
| **Codex CLI (`0.173.0`)** | Kernel (com perfil) | Kernel (com perfil) | Kernel (perfil `fabrica-revisar`) | `codex -C <wt> -P <perfil>` |
| **Claude Code (`2.1.336`)** | Hooks `protect-main` + `protect-worktree` (e `permissions.deny` se configurado) | Hooks de texto; sandbox de OS só se `sandbox.enabled` estiver ativo | Instrução (`tools: Read, Grep, Glob, Bash`) | `cd <wt> && claude` |
| **OpenCode (`2.4.4`)** | `permission.edit` + `server.ts` (`protect-main`, `protect-worktree`, `canonicalPath`) | Hooks de texto; **sem sandbox de OS** | `edit: deny` no subagente `fabrica/revisor`; shell livre | `cd <wt> && opencode` |
| **Antigravity (`1.5.24`)** | Hooks `protect-main` + `protect-worktree` (`Path`, `TargetFile`, `AbsolutePath`) | Hooks de texto; `--sandbox` ainda não validado | Instrução (`agy-agents/revisor.md`) | `cd <wt> && agy` |

> [!WARNING]
> Hooks de `PreToolUse` (`protect-main.sh`, `protect-worktree.sh`, `protect-production.sh`) são **defesa complementar** contra erro operacional e falham fechados (código 2 / `deny` quando falta `jq`/`git`, JSON é inválido ou campo obrigatório falta). Eles **não** confinam redirecionamentos ou scripts arbitrários no shell. Onde não há sandbox de OS ativo, não anuncie confinamento integral.

## Configurações mínimas recomendadas (não instaladas automaticamente)

### 1. Codex CLI

Perfis nativos em `~/.codex/config.toml` (ajuste `<clone>`, `<nº>` e `<scratch>`):

```toml
[permissions.fabrica-implementar]
extends = ":workspace"

[permissions.fabrica-implementar.filesystem]
"<clone>/.git/worktrees/<nº>" = "write"
"<clone>/.git/objects" = "write"
"<clone>/.git/refs" = "write"
"<clone>/.git/logs" = "write"
"<clone>/.git/config" = "read"
"<clone>/.git/hooks" = "read"
"<clone>/.git/worktrees/<nº>/config.worktree" = "read"
"<clone>/.git/worktrees/<nº>/hooks" = "read"
# Opcional para fechar /tmp:
# ":tmpdir" = "read"
# ":slash_tmp" = "read"
# "/tmp" = "read"

[permissions.fabrica-revisar]
extends = ":read-only"

[permissions.fabrica-revisar.filesystem]
"<scratch-do-revisor>" = "write"
```

Uso:
- Implementação / SPEC: `codex -C <clone>/.worktrees/<nº> -P fabrica-implementar`
- Revisão: `codex -C <clone>/.worktrees/<nº> -P fabrica-revisar`

**Limitação conhecida (referências compartilhadas):** como `.git/refs` é compartilhado entre worktrees, `git update-ref refs/heads/main` passa dentro do sandbox. Em teste com `codex 0.173.0`, restringir `.git/refs/heads/main` e `.git/packed-refs` para `read` quebrou `git commit` na branch da worktree (`fatal: not a git repository: .../.git/worktrees/<nº>`). Por isso, a proteção da `main` no Codex depende dos `githooks/` (`pre-commit`, `pre-push`, `reference-transaction`, protegidos com `.git/config` e `.git/hooks` em `read`) **e** da proteção de branch no remoto (GitHub).

### 2. Claude Code

Exemplo mínimo em `.claude/settings.local.json` dentro da worktree (ou via `--settings`):

```json
{
  "sandbox": {
    "enabled": true,
    "filesystem": {
      "denyWrite": [
        "<clone>/.git/config",
        "<clone>/.git/hooks",
        "<clone>/.worktrees"
      ],
      "allowWrite": [
        "<clone>/.worktrees/<nº>",
        "<clone>/.git/worktrees/<nº>",
        "<clone>/.git/objects",
        "<clone>/.git/refs",
        "<clone>/.git/logs"
      ]
    }
  },
  "permissions": {
    "deny": [
      "Edit(<clone>/.git/config)",
      "Write(<clone>/.git/config)",
      "Edit(<clone>/.git/hooks/**)",
      "Write(<clone>/.git/hooks/**)"
    ]
  }
}
```

O sandbox de OS do Claude cobre **apenas comandos Bash**; as ferramentas `Edit` e `Write` são cobertas por `permissions.deny` e pelos hooks `protect-main.sh` e `protect-worktree.sh`. Inicie sempre a sessão em `<wt>`: `cd <wt> && claude` (não use `claude --worktree` quando `<clone>/.worktrees/<nº>` já existir).

### 3. OpenCode

Exemplo mínimo no `opencode.jsonc` ou via `OPENCODE_CONFIG_CONTENT`, iniciando a sessão com `cd <wt> && opencode`:

```jsonc
{
  "plugins": ["<caminho-para>/opencode"],
  "permission": {
    "edit": {
      "*": "deny",
      "<clone>/.worktrees/<nº>/**": "allow"
    }
  }
}
```

O adaptador `opencode/server.ts` aplica `protect-main.sh`, `protect-worktree.sh` e resolução canônica de links simbólicos também à ação `edit`, com falha fechada em erro ou timeout. **Limitações:**
- A janela de inicialização (`0,7–1,0 s`, 1 a 3 chamadas antes do carregamento preguiçoso do plugin) não fecha pelo plugin; só fecha se o cliente pré-carregar `GET /api/command` antes da primeira ferramenta (ver [opencode/README.md](../../opencode/README.md)). Sem esse pré-carregamento, o ambiente não está confinado desde a primeira chamada.
- O OpenCode não tem sandbox de OS para shell.

### 4. Antigravity (`agy`)

- Abra a sessão diretamente na worktree: `cd <wt> && agy`.
- Em `~/.gemini/antigravity-cli/settings.json` (ou `--settings` por sessão), evite `toolPermission: "always-proceed"` e restrinja acesso fora do workspace se precisar de bloqueio além dos hooks.
- Nos testes E-R2 com modelo no `agy 1.5.24`, código de saída 1, código de saída 2, JSON inválido e timeout no `PreToolUse` bloquearam tanto `write_file` quanto `run_command`. O `--sandbox` do `agy` permanece não validado neste ciclo.

## Revisão independente (NAT-P0.6)

Distinção obrigatória sobre o subagente `revisor`:
- **Instruído a não escrever:** `agents/revisor.md` e `agy-agents/revisor.md` mantêm `Bash` / `run_command` para rodar `make lint`, `make test` e `make e2e`.
- **Edição negada por ferramenta:** no OpenCode, `fabrica/revisor` tem `edit: deny` em `server.ts`, mas o shell continua disponível.
- **Impedido pelo sistema operacional:** apenas o Codex com o perfil `fabrica-revisar` (`:read-only`) bloqueia escrita no candidato pelo kernel. Quando testes exigirem escrita, direcione saídas temporárias para o diretório dedicado no perfil (`<scratch-do-revisor>`), sem liberar `/tmp` inteiro.
