# Configurar o corpus de pesquisa

Cadastre a projeção ou o snapshot autorizado nas instruções pessoais do harness. Use o caminho absoluto **dentro do ambiente da sessão**. Por exemplo, se a projeção está disponível na VM em `/mnt/corpus/projection-1095`, use esse caminho. Mantenha o cadastro fora do clone e dos PRs. Escolha um perfil que possa receber esse metadado.

| Harness | Arquivo de instruções pessoais |
|---|---|
| Claude Code | `~/.claude/CLAUDE.md`. Para um cadastro restrito a uma worktree, use o `CLAUDE.local.md` da raiz e mantenha o arquivo fora do Git. |
| OpenCode | `~/.config/opencode/AGENTS.md` |
| Codex | `~/.codex/AGENTS.md` ou `AGENTS.md` no `CODEX_HOME` ativo. Se houver `AGENTS.override.md` nesse diretório, use-o. |
| Antigravity CLI | `~/.gemini/GEMINI.md` |

Acrescente este bloco ao arquivo do harness em uso e substitua os valores pelos da sua projeção. Abra uma sessão no ambiente em que o recorte está disponível.

```markdown
## Corpus para a skill fabrica:pesquisar

- Projeto: dono/repositorio
- Identificação: projection-1095
- Raiz física: /mnt/corpus/projection-1095
- Procedência: projeção sanitizada do kb-vault
- Revisão de origem declarada: <SHA informado na criação da projeção>
- Uso: requer autorização para este recorte no provedor ou na sessão atual.
```

Autorize pelo identificador na sessão, por exemplo “Autorizo usar `projection-1095` somente em leitura nesta sessão Claude Code com o provedor Anthropic”. Se a política confiável da sessão já conceder a autorização para esse corpus e provedor, ela também vale. O cadastro é reutilizável em cada pesquisa. O acesso de leitura vem das permissões, da montagem ou do sandbox que você já usa para disponibilizar somente a projeção. Para uma projeção sem Git, o SHA de origem é declarado. A skill pode verificar um commit quando o corpus é um repositório Git autorizado.

Rode `/fabrica:pesquisar <questão técnica>` sem repetir o caminho. Se a sessão não encontrar um cadastro aplicável ou não puder consultar o corpus, a pesquisa informa a limitação e usa as fontes disponíveis quando a pergunta permitir. Veja [Pesquisar](../../skills/pesquisar/SKILL.md).

Os caminhos de configuração são os padrões documentados de cada harness. [Claude Code](https://code.claude.com/docs/en/memory), [OpenCode](https://opencode.ai/docs/rules/), [Codex](https://developers.openai.com/codex/guides/agents-md), [Antigravity CLI](https://antigravity.google/docs/rules-workflows).
