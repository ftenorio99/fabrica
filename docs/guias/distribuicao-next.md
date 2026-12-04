# Distribuição da Fábrica Next

Gere os pacotes de um SHA explícito em um diretório descartável. Use os metadados e o empacotador do mesmo checkout exportado pelo Git. A versão nos manifestos identifica a montagem local e não define o número da release oficial. A pasta com o SHA identifica a origem dos três artefatos. O conteúdo é reprodutível a partir do mesmo commit.

```bash
set -euo pipefail
sha=$(git rev-parse --verify 'HEAD^{commit}')
destino=$(mktemp -d)
pacotes="$destino/$sha"
mkdir -p "$destino/origem" "$pacotes"
git archive "$sha" | tar -x -C "$destino/origem"
builder="$destino/origem/codex/build-plugin.py"
python3 -I "$builder" --source "$destino/origem" --output "$pacotes/codex"
python3 -I "$builder" --native --source "$destino/origem" --output "$pacotes/nativo"
python3 -I "$builder" --antigravity --source "$destino/origem" --output "$pacotes/antigravity"
printf '%s\n' "$pacotes"
```

A árvore `nativo` serve ao Claude Code e ao OpenCode. O marketplace Claude nela mantém a origem relativa `./`. Use a árvore filtrada como origem do teste, em um perfil separado da instalação habitual. O marketplace Git existente ainda aponta para a raiz do repositório e segue com seu canal atual.

| Harness | Instalação no perfil de teste | Recursos a conferir |
|---|---|---|
| Claude Code | `claude plugin marketplace add <pacotes>/nativo` e `claude plugin install fabrica@fabrica` | As 14 skills, o revisor, o manifesto de hooks e as proteções de shell, edição e sessão. |
| Codex | `codex plugin marketplace add <pacotes>/codex` e `codex plugin install fabrica@fabrica-local` | As 14 skills, a referência do revisor, as permissões nativas da sessão e os hooks Git. O pacote não registra hooks nativos Codex. |
| OpenCode | No projeto de teste, inclua `<pacotes>/nativo/opencode` em `plugins` no `opencode.jsonc` e recarregue o serviço. | As 14 skills e comandos, o revisor e os hooks do adaptador. Confira os limites de primeira carga e de ferramentas de arquivo. |
| Antigravity | `agy plugin install <pacotes>/antigravity` converte o manifesto Claude e usa o agente do Antigravity. Rode `agy plugin validate` na pasta instalada indicada por `agy plugin list --json`. | As 14 skills, o revisor, os hooks convertidos e o acesso aos recursos do pacote. Confira as permissões de shell e de escrita separadamente. |

Guarde a origem anterior para reversão antes de atualizar. No Claude e no Codex, desinstale a entrada do perfil de teste, troque a origem do marketplace e reinstale. No OpenCode, troque a pasta da entrada e recarregue. No Antigravity, remova o plugin do perfil de teste e instale a árvore anterior. Para encerrar o teste, remova a entrada do plugin ou a referência de configuração e confirme a ausência do catálogo. Os hooks Git pertencem ao ambiente, com atualização pelo Setup e proteção contra downgrade.

As skills delegam execução, modelo, esforço e revisão independente à sessão. O inventário exclui os executores, o dispatcher, o núcleo formal de revisão e os recursos exclusivos desses caminhos. Os artefatos mantêm a aprovação da SPEC, o parecer pelo head do PR, as verificações de CI e base, as telas e a aprovação humana do merge. A pesquisa continua com [corpus autorizado por sessão ou provedor](pesquisa.md).

O operador conserva o procedimento de publicação assistida da SPEC-270 no clone da Fábrica. O empacotamento estrutural e a instalação descartável são evidências distintas da invocação com modelo, do isolamento e da homologação funcional.
