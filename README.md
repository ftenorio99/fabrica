# fabrica

Fábrica de software pessoal: eu entro com requisitos e revisão; agentes de IA fazem triagem, especificação, implementação e verificação. As skills são compartilhadas por Claude Code, Codex, OpenCode e Antigravity.

```
prd → backlog → [aplico agente] → triagem → spec → [aprovo a spec] → implementação → revisão → PR → [aprovo o PR] → merge
```

## Instalação
No Claude Code:
```
/plugin marketplace add ftenorio99/fabrica
/plugin install fabrica@fabrica
```
A origem acima é o canal existente. Para testar a Next em perfil isolado, [gere os artefatos filtrados a partir de um SHA](docs/guias/distribuicao-next.md). No projeto, rode `/fabrica:setup` para conferir `gh`, labels, hooks Git, isolamento e CI.

## Manual
O manual de uso está em [`docs/`](docs/README.md): primeiros passos, fluxo, comandos, princípios, solução de problemas, glossário e guias.

## Conteúdo
| Caminho | O que é |
|---|---|
| `skills/` | Uma skill por etapa (`prd`, `backlog`, `setup`, `triagem`, `spec`, `implementar`, `revisar`, `status`), o `avancar`, que executa as etapas de agente até um portão, e a pesquisa técnica (`pesquisar`) e as de melhoria da fábrica: `licao`, para registrar lições aprendidas, `metricas`, que mede o fluxo pelos eventos do GitHub, e `retro`, que propõe mudanças nas skills |
| `agents/` | Subagentes usados pelas skills (`revisor`) |
| `githooks/`, `hooks/` | Proteção da `main`: hooks do git e hooks do Claude Code ([ADR 0002](docs/adr/0002-protecao-da-main-por-hooks-do-git.md)) |
| `scripts/` | Checagem do `gh`, setup das labels e dos hooks do git, e os testes |
| `templates/`, `specs/`, `docs/` | Modelos para os projetos, specs das issues desta fábrica e o manual |

A **Fase 0** está concluída: o fluxo roda com o Claude Code local, sem GitHub Actions, e o `/fabrica:avancar` é o primeiro passo da **Fase 1**.
