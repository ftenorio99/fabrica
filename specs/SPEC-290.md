# SPEC-290: Otimização focal do consumo de contexto em avancar, triagem e spec (NAT-04.1)

**Issue:** #290 · **PRD:** F5, F10 · **Fonte do escopo:** — · **Classe:** implementacao-complexa · **Tamanho:** M
**Status:** rascunho · **Atualizada em:** 2026-12-07

## Contexto
A execução de `/fabrica:avancar 6` na Fábrica Next `0.75.4` (`FAB-OBS-CTX-001` em `METREO #6`) apresentou crescimento de **151.753 tokens** na janela de contexto com **46 requisições** ao modelo, sem compactação nem subagentes no intervalo. A inspeção das skills `avancar`, `triagem` e `spec` mostra três causas diretas: a leitura integral de `skills/status/SKILL.md` e `skills/status/estados.md` (~32,5 KB) no `avancar`, a leitura ampla de documentos e saídas de `gh` sem recuperação seletiva em `triagem` e `spec`, e o carregamento obrigatório de blocos condicionais no corpo de `triagem` e `spec`. Esta spec define a otimização focal dessas três skills (PRD F5 e F10, preservando o fluxo de retomada e o comportamento multi-harness da Fábrica Next).

## Objetivo
Reduzir o consumo de janela de contexto das skills `avancar`, `triagem` e `spec` por meio de classificação determinística via `scripts/issue-state.py`, diretrizes de recuperação seletiva e carregamento progressivo de instruções condicionais em arquivos de apoio locais, sem alterar os portões humanos, o isolamento de worktrees ou a compatibilidade multi-harness.

## Comportamento esperado

### 1. Identificação determinística de estado em `avancar`
1. Ao rodar `/fabrica:avancar <nº>`, a skill confere o `gh` com `check-gh.sh` e executa coleta mínima da issue:
   - `gh issue view <nº> --json number,state,labels,comments` gravado em arquivo temporário;
   - `python3 <base>/../../scripts/issue-state.py branch <issue.json>` para obter `<branch>`;
   - se `<branch>` não for vazia, `gh pr list --head "<branch>" --state all --limit 100 --json number,state,isCrossRepository,isDraft,url,reviewDecision,statusCheckRollup,updatedAt,mergedAt,headRefOid,body`; havendo PR aberto inequívoco via `issue-state.py pr <lista.json>`, enriquece esse PR com `gh pr view <pr> --json comments,reviews`. Se `<branch>` for vazia, usa `prs: []`. Se alguma consulta de PR falhar, usa `prs: null`;
   - **somente se** a issue tiver a label `acao-externa`, lê os comentários com `gh api repos/{owner}/{repo}/issues/<nº>/comments --paginate --slurp` e roda `python3 <base>/../../scripts/acao-status.py <comentarios.json>`; caso contrário, usa `acao: null`;
   - **somente se** a issue tiver a label `em-andamento`, consulta `gh api repos/{owner}/{repo}/issues/<nº>/timeline --paginate --slurp` para verificar se o último evento `labeled` de `em-andamento` tem menos de 2 h;
   - monta `<pacote.json>` (`{"issue": ..., "acao": ..., "prs": ...}`) e executa `python3 <base>/../../scripts/issue-state.py state <pacote.json>`, obtendo `linha=<...> etapa=<...> quem=<...> inconsistencia=<...>`.
2. Quando `/fabrica:avancar` for invocado **sem número**, lista apenas as issues abertas com `agente` no repositório atual com campos mínimos (`gh issue list --label agente --state open --limit 30 --json number,title,updatedAt`) e aplica a coleta mínima acima às candidatas para escolher a mais próxima do merge (em empate, menor número) cuja próxima etapa seja do agente.
3. A skill `avancar` **não** referencia nem manda ler `skills/status/SKILL.md`.
4. `skills/status/estados.md` é consultado **condicionalmente** (apenas a seção pertinente, via busca/intervalo) somente quando `quem=usuario`, `inconsistencia != -` ou houver ambiguidade (`pr-associacao-ambigua`) que exija explicação da pendência ao usuário.
5. Na releitura entre etapas encadeadas (máximo de 4 etapas), o `avancar` repete apenas a coleta mínima + `issue-state.py` (e `acao-status.py` / `timeline` somente se a respectiva label estiver presente).
6. Casos de borda do limite de etapas e consulta de PR permanecem inalterados: teto inclusivo de 4 etapas por execução, parada no primeiro portão humano (`quem=usuario`), falha, falta de progresso, repetição de estado+etapa ou `pr-consulta-inconclusiva` / `pr-associacao-ambigua`.

### 2. Recuperação seletiva em `triagem` e `spec`
1. Ambas as skills passam a instruir explicitamente:
   - listar arquivos ou buscar símbolos antes de abrir arquivos (`ls`, `rg`/`grep`), lendo apenas intervalos/seções pertinentes (`StartLine`/`EndLine` ou equivalente do harness);
   - no `docs/prd.md`, ler somente as seções e linhas ligadas à issue;
   - em `specs/`, `docs/adr/` e código-fonte, ler apenas os arquivos e trechos diretamente relacionados ao escopo, expandindo a leitura quando houver ambiguidade de requisito, dependência entre módulos, impacto transversal ou dúvida de contrato;
   - restringir comandos `gh` aos campos `--json` estritamente necessários, usar `--limit` adequado (ex.: `gh issue list --state open --limit 30 --json number,title` na checagem de dependências da triagem) e filtrar saídas longas como `gh <comando> --help`.
2. Em encadeamento na mesma sessão (`avancar`), a etapa seguinte reutiliza contexto estático já carregado na sessão (`AGENTS.md`, seções do PRD já lidas), mantendo obrigatórias a verificação fresca do estado da issue, a conferência da `Fonte do escopo` na `main` (quando aplicável) e a aplicação de `Vínculo com a worktree`.

### 3. Carregamento progressivo em `triagem` e `spec`
1. `skills/triagem/SKILL.md` mantém no corpo principal o fluxo obrigatório (`1. Ler`, `2. Classificar`, `3. Procurar lacunas`, `4. Registrar`, `Regras`) e move os critérios detalhados de elegibilidade e o modelo completo da `### Spec curta` (`Atalho: sim`) para `skills/triagem/atalho.md`, carregado somente quando a issue atender às condições iniciais do atalho (`P`, `implementacao-simples` ou `documentacao`, `Interface: não`, sem lacunas nem arquivos sensíveis).
2. `skills/spec/SKILL.md` mantém no corpo principal o fluxo obrigatório (`1. Pré-requisitos`, `2. Branch`, `3. Ler`, `4. Escrever`, `5. Publicar`, `Regras`) e move blocos condicionais para arquivos de apoio locais em `skills/spec/`:
   - `skills/spec/bibliotecas-e-gh.md`: ordem de consulta de documentação de bibliotecas (4 passos + tabela Context7) e verificação da CLI do `gh`, carregado somente quando houver decisão de biblioteca ou uso de flags/`--json` do `gh` no desenho técnico;
   - `skills/spec/interface-e-telas.md`: regras de `Design system` (`docs/design.md`, ADR 0009) e `Telas` (`## Telas`, estados, `make screenshots`, ADR 0020), carregado somente quando `Interface: sim`;
   - `skills/spec/casos-adversariais.md`: tabela de casos adversariais e regra de `**Casos adversariais não aplicáveis:**`, carregado somente quando a spec tiver ao menos um CA verificado por `e2e`;
   - `skills/spec/ajuste-e-atalho.md`: regras de `Saída do atalho`, `Ajuste de uma spec aprovada antes` (baseline, timeline, commits além da `origin/main`, bloco `Mudança na spec aprovada`) e criação de ADR (`adr-template.md`), carregado somente quando houver ajuste de spec aprovada, saída de atalho ou criação de ADR.
3. As regras comuns (`corpo por arquivo`, `plano B`, `label inexistente`, `marcador`, `linha de custo`, `Autorização de operações` e `Vínculo com a worktree`) permanecem exclusivamente em `skills/etapas/regras.md`.

### 4. Empacotamento multi-harness e documentação
1. Todos os novos arquivos de apoio em `skills/triagem/` e `skills/spec/` e as dependências atualizadas de `skills/avancar/SKILL.md` são registrados em `codex/resources.json` para validação e empacotamento pelo `codex/build-plugin.py`.
2. Os manifestos `.claude-plugin/plugin.json` e `codex/plugin.json` têm a versão incrementada em paridade de `0.75.4` para `0.75.5` (conforme `AGENTS.md`).
3. O manual em `docs/comandos.md` é atualizado na seção de `/fabrica:avancar` (e `/fabrica:triagem` / `/fabrica:spec`, se aplicável) refletindo o uso direto de `scripts/issue-state.py` e o carregamento progressivo sem copiar tabelas internas.

## Telas
nenhuma (Interface: não)

## Critérios de aceite
| ID | Critério | Verificação |
|---|---|---|
| CA1 | `skills/avancar/SKILL.md` não referencia `skills/status/SKILL.md`, instrui coleta mínima com `scripts/issue-state.py` (`branch`, `pr`, `state`), restringe `acao-status.py` à presença de `acao-externa`, restringe `timeline` à presença de `em-andamento` e usa `skills/status/estados.md` apenas como fallback condicional quando `quem=usuario`, `inconsistencia != -` ou houver ambiguidade | manual — inspeção de `skills/avancar/SKILL.md` e execução de `bash scripts/test-issue-state.sh` e `bash scripts/test-skill-frontmatter.sh` |
| CA2 | `skills/triagem/SKILL.md` e `skills/spec/SKILL.md` incluem diretrizes explícitas de recuperação seletiva (listar/buscar antes de ler, leitura por intervalo/seção, `--json`/`--limit` mínimos no `gh`, reuso de contexto estático em `avancar` sem dispensar checagem fresca de estado/worktree) e reduzem seus tamanhos em relação à baseline (`10.786 B` e `19.902 B`) movendo blocos condicionais para arquivos locais em `skills/triagem/` e `skills/spec/` | manual — inspeção dos arquivos `SKILL.md` e dos arquivos de apoio criados, conferência de tamanho (`wc -c`) e preservação do formato de saída |
| CA3 | Os blocos condicionais (`atalho.md` em `triagem`; `bibliotecas-e-gh.md`, `interface-e-telas.md`, `casos-adversariais.md` e `ajuste-e-atalho.md` em `spec`) preservam integralmente os contratos, marcadores, regras de `Casos de borda`, `Casos adversariais`, `Design system`/`Telas`, `Ajuste de spec aprovada` e `Atalho: sim`, e são acionados por gatilhos explícitos nos respectivos `SKILL.md` | manual — comparação ponto a ponto dos arquivos extraídos contra a baseline e validação de `bash scripts/test-regras-etapas.sh` |
| CA4 | `codex/resources.json` lista todos os novos arquivos de apoio em `files` e atualiza `dependencies` para `skills/avancar/SKILL.md`, `skills/triagem/SKILL.md` e `skills/spec/SKILL.md`, mantendo o empacotamento Codex e a paridade de versão (`0.75.5`) entre `.claude-plugin/plugin.json` e `codex/plugin.json` | unitário — `bash scripts/test-codex.sh --pacote` e `bash scripts/test-skill-frontmatter.sh` |
| CA5 | Todas as suítes unitárias de regressão exigidas passam sem falhas após a edição (`test-skill-frontmatter.sh`, `test-regras-etapas.sh`, `test-issue-state.sh`, `test-codex.sh --pacote`, `test-publication-check.sh`, `test-opencode-server.sh`) | unitário — execução dos seis scripts em `scripts/` |
| CA6 | `docs/comandos.md` reflete o comportamento atualizado de `/fabrica:avancar`, `/fabrica:triagem` e `/fabrica:spec` sem copiar regras ou tabelas internas das skills | manual — leitura de `docs/comandos.md` |
| CA7 | Comparação antes/depois em execução equivalente de `/fabrica:avancar` (cobrindo `triagem` e `spec` sem compactação nem subagentes) demonstra redução de ~30% no crescimento da janela de contexto frente ao baseline `FAB-OBS-CTX-001` (`151.753` tokens, `46` requisições -> alvo `~106.000` tokens ou menos), preservando qualidade e aderência ao formato | depois do merge — depende de executar `/fabrica:avancar` em issue comparável após publicação do plugin otimizado |

## Fora de escopo
- Alterações em `skills/implementar/SKILL.md`, `skills/revisar/SKILL.md`, `skills/status/SKILL.md`, `skills/metricas/SKILL.md` ou `agents/revisor.md` / `agy-agents/revisor.md`.
- Criação de novos agentes, novas skills, novos scripts de orquestração, telemetria ou monitoramento de tokens.
- Isolamento obrigatório entre etapas nesta intervenção.
- Alteração de `scripts/issue-state.py`, `scripts/acao-status.py` ou da máquina de estados em `skills/status/estados.md`.

## Desenho técnico
**Arquivos e módulos:**
- Alterados:
  - `skills/avancar/SKILL.md`
  - `skills/triagem/SKILL.md`
  - `skills/spec/SKILL.md`
  - `codex/resources.json`
  - `.claude-plugin/plugin.json` e `codex/plugin.json` (versão `0.75.4` -> `0.75.5`)
  - `docs/comandos.md`
- Criados:
  - `skills/triagem/atalho.md`
  - `skills/spec/bibliotecas-e-gh.md`
  - `skills/spec/interface-e-telas.md`
  - `skills/spec/casos-adversariais.md`
  - `skills/spec/ajuste-e-atalho.md`
- Removidos: nenhum.

**Dados:** nenhum (apenas arquivos temporários efêmeros em JSON na sessão para `issue-state.py` e `acao-status.py`).

**Interfaces:**
- `scripts/issue-state.py` (sem alteração de contrato):
  - `branch <issue.json>` -> nome da branch ou saída vazia
  - `pr <lista.json>` -> número do PR inequívoco ou saída vazia
  - `state <pacote.json>` -> `linha=<...> etapa=<...> quem=<...> inconsistencia=<...>`
- `scripts/acao-status.py` (sem alteração de contrato): lê `<comentarios.json>` e retorna linha `estado=... etapa=... ...`.
- `codex/build-plugin.py`: valida `codex/resources.json` (`files` e `dependencies`) contra links relativos e caminhos `EDITORIAL_PATH` (`scripts/...`, `skills/...`) nos arquivos Markdown.

**Decisões:**
- Extrair blocos condicionais para arquivos de apoio locais dedicados em `skills/spec/` e `skills/triagem/` (recomendação da triagem) — segue o padrão já usado em `skills/spec/template.md` e a regra do `AGENTS.md` ("Material de apoio fica ao lado do `SKILL.md`, na pasta da skill"), mantendo gatilhos explícitos e baixo acoplamento. Alternativa descartada: manter todas as regras inline no `SKILL.md` ou criar um único arquivo monolítico de referências por skill, que carregaria instruções irrelevantes junto quando apenas um gatilho se aplicasse.
- Atualizar `codex/resources.json` (inventário lido por `codex/build-plugin.py`) para registrar os novos arquivos de apoio e dependências — o `build-plugin.py` valida `EDITORIAL_PATH` e links relativos contra `manifest["dependencies"]` em `codex/resources.json`, falhando o empacotamento se um arquivo novo não estiver declarado. Alternativa descartada: alterar a lógica de descoberta do `codex/build-plugin.py`, que aumentaria o risco de regressão fora do escopo.
- Manter `skills/status/estados.md` apenas como fallback condicional no `avancar` (sem referenciar `skills/status/SKILL.md`) — evita carregar ~13,3 KB de coleta de carteira do `status` e ~19,1 KB da tabela completa quando `issue-state.py` resolve a transição de forma determinística. Alternativa descartada: remover qualquer menção a `estados.md` no `avancar`, o que dificultaria explicar inconsistências ou bloqueios ao usuário quando `quem=usuario` ou `inconsistencia != -`.
- Incrementar a versão do plugin em `0.75.5` (patch) em `.claude-plugin/plugin.json` e `codex/plugin.json` — atende à regra do `AGENTS.md` ("Suba a `version` a cada mudança que altere comportamento") e à checagem de paridade do `codex/build-plugin.py`. Alternativa descartada: manter `0.75.4`, que violaria a regra de versionamento para mudanças de comportamento das skills.

**Fontes da documentação:**
- `gh 2.106.0` — `gh issue view --help` (`--json`, `--jq`), `gh issue list --help` (`--json`, `--limit`), `gh pr list --help` (`--json`, `--limit`), `gh pr view --help` (`--json`), todos verificados na sessão.
- `codex/build-plugin.py` e `codex/resources.json` — inspeção direta no repositório (inventário `files` e `dependencies` e validação de `EDITORIAL_PATH`).

**ADR:** nenhum (otimização interna de skills dentro dos contratos já estabelecidos pelos ADRs 0004, 0008, 0009, 0014, 0017 e 0020).

## Testes
- `bash scripts/test-skill-frontmatter.sh`: valida frontmatter de todas as skills (`disallowed-tools` no `avancar`, ausência de `effort`/`model`/`context` em `triagem` e `spec`, remissão a `autorização-de-operações`, `parseFrontmatter` do OpenCode e versão do plugin).
- `bash scripts/test-regras-etapas.sh`: valida que `skills/triagem/SKILL.md` e `skills/spec/SKILL.md` mantêm a linha exata de remissão a `skills/etapas/regras.md` antes de `## 1. ` e não duplicam regras comuns.
- `bash scripts/test-issue-state.sh`: valida que `scripts/issue-state.py` (`branch`, `pr`, `state`, `spec-identity`, `spec-approved`) segue íntegro.
- `bash scripts/test-codex.sh --pacote`: valida o empacotamento Codex via `codex/build-plugin.py` contra `codex/resources.json`, incluindo referências e links dos novos arquivos de apoio.
- `bash scripts/test-publication-check.sh` e `bash scripts/test-opencode-server.sh`: validam que não há regressão na publicação assistida nem no servidor OpenCode.

## Passos de produção
nenhum

## Riscos e dúvidas
- Omissão de regra condicional (ex.: `Interface: sim`, `Casos adversariais`, `Atalho: sim`) caso os gatilhos no `SKILL.md` não sejam suficientemente explícitos; mitigado com gatilhos em destaque no ponto exato da decisão e revisão ponto a ponto no CA3.
- Falha no empacotamento Codex (`codex/build-plugin.py`) se algum link relativo ou caminho em `scripts/`/`skills/` for omitido de `codex/resources.json`; mitigado pelo CA4 com `bash scripts/test-codex.sh --pacote`.

## Histórico
- 2026-12-07: criação.
