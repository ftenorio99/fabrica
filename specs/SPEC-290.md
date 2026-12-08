# SPEC-290: Otimização focal do consumo de contexto em avancar, triagem e spec (NAT-04.1)

**Issue:** #290 · **PRD:** F5, F10 · **Fonte do escopo:** — · **Classe:** implementacao-complexa · **Tamanho:** M
**Status:** rascunho · **Atualizada em:** 2026-12-07

## Contexto
A execução de `/fabrica:avancar 6` na Fábrica Next `0.75.4` (`FAB-OBS-CTX-001` em `METREO #6`) apresentou crescimento de **151.753 tokens** na janela de contexto com **46 requisições** ao modelo, sem compactação nem subagentes no intervalo. A inspeção das skills `avancar`, `triagem` e `spec` mostra três causas diretas: a leitura integral de `skills/status/SKILL.md` e `skills/status/estados.md` (~32,5 KB) no `avancar`, a leitura ampla de documentos e saídas de `gh` sem recuperação seletiva em `triagem` e `spec`, e o carregamento obrigatório de blocos condicionais no corpo de `triagem` e `spec`. Esta spec define a otimização focal dessas três skills (PRD F5 e F10, preservando integralmente os portões humanos, o isolamento de worktrees, as proteções e a compatibilidade multi-harness da Fábrica Next).

## Objetivo
Reduzir o consumo de janela de contexto das skills `avancar`, `triagem` e `spec` por meio de coleta mínima e classificação determinística via `scripts/issue-state.py`, diretrizes de recuperação seletiva com completude garantida e carregamento progressivo de instruções condicionais em arquivos de apoio locais, sem alterar portões humanos, proteções ou compatibilidade multi-harness.

## Comportamento esperado

### 1. Identificação determinística de estado e portões de segurança em `avancar`
1. **Autorizações e proteções preservadas:** antes de qualquer ação, o `avancar` continua aplicando `Autorização de operações`, `Vínculo com a worktree` (antes de `spec`, `implementar` ou `revisar`) e todas as proteções existentes (`protect-main`, `protect-worktree`, `protect-production`).
2. **Precondições explícitas (não substituídas pelo `issue-state.py`):** ao coletar a issue alvo, o `avancar` deve **interromper com segurança** (informar o motivo e parar, sem iniciar implementação ou revisão) se ocorrer qualquer uma das condições abaixo:
   - falha na verificação do `gh` (`check-gh.sh`) ou falha em qualquer coleta obrigatória (leitura da issue, consulta de PRs, detalhes do PR aberto, `acao-status.py` quando houver `acao-externa`, ou `timeline` quando houver `em-andamento`);
   - issue fechada (`state != OPEN`);
   - issue sem a label `agente` (fora do fluxo);
   - label `em-andamento` **recente** (ver regra do limite de 2 h abaixo);
   - PR aberto sem `headRefOid` válido (SHA hexadecimal de 40 caracteres) ou falha ao ler `comments`/`reviews` do PR aberto;
   - consulta inconclusiva (`prs: null`, `pr-consulta-inconclusiva` ou listagem truncada no limite);
   - inconsistência de estado (`inconsistencia != -`).
3. **Coleta mínima por issue (`/fabrica:avancar <nº>`):**
   - `gh issue view <nº> --json number,state,labels,comments` gravado em arquivo temporário;
   - conferir `state == OPEN` e presença da label `agente`; se falhar, interromper com segurança;
   - `python3 <base>/../../scripts/issue-state.py branch <issue.json>` para obter `<branch>`;
   - **PRs (distinção obrigatória em três casos):**
     - **Ausência confirmada (`prs: []`):** somente quando `<branch>` for vazia OU quando `gh pr list --head "<branch>" --state all --limit 100 --json number,state,isCrossRepository,isDraft,url,reviewDecision,statusCheckRollup,updatedAt,mergedAt,headRefOid,body` concluir com sucesso retornando menos de 100 itens e nenhum PR do próprio repositório;
     - **Consulta inconclusiva (`prs: null` -> `pr-consulta-inconclusiva`):** quando `gh pr list` falhar, retornar payload inválido ou atingir 100 itens, ou quando o PR aberto inequívoco falhar em `gh pr view <pr> --json comments,reviews` ou não trouxer `headRefOid` válido (40 hex). Reportar estado desconhecido e parar;
     - **Associação ambígua (`pr-associacao-ambigua`):** detectada por `issue-state.py pr <lista.json>` / `state <pacote.json>` (2+ PRs abertos da branch no próprio repositório ou múltiplos encerrados sem um único aberto). Apresentar ao operador a lista de números e URLs dos PRs candidatos e aguardar resolução humana;
     - havendo um único PR aberto inequívoco, enriquecer esse PR com `gh pr view <pr> --json comments,reviews` e validar `headRefOid` antes de chamar `issue-state.py state`.
   - **Ação externa condicional:** **somente se** a issue tiver a label `acao-externa`, coletar `gh api repos/{owner}/{repo}/issues/<nº>/comments --paginate --slurp` e rodar `python3 <base>/../../scripts/acao-status.py <comentarios.json>`. Se a coleta falhar, interromper com segurança. Sem a label, usar `acao: null`.
   - **Limite de 2 h de `em-andamento` (casos de borda):** **somente se** a issue tiver a label `em-andamento`, consultar `gh api repos/{owner}/{repo}/issues/<nº>/timeline --paginate --slurp` para obter o timestamp do último evento `labeled` cujo `label.name == "em-andamento"`, calculando $\Delta = t_{\text{agora}} - t_{\text{evento}}$:
     - $\Delta < 7200\text{ s}$ (estritamente menor que 2 h, inclusive $\Delta \le 0$ por diferença de relógio/timestamp futuro): `em-andamento` **recente** -> parar sem executar etapa e informar que há execução legada em andamento;
     - $\Delta \ge 7200\text{ s}$ (exatamente 2 h no limite ou maior): `em-andamento` **esquecida** -> não bloqueia o avanço (o `avancar` prossegue normalmente);
     - falha na consulta à `timeline`, evento `labeled em-andamento` ausente apesar da label ativa ou timestamp inválido: tratar como **consulta inconclusiva** e parar com segurança informando o motivo ao operador.
   - Montar `<pacote.json>` (`{"issue": ..., "acao": ..., "prs": ...}`) e executar `python3 <base>/../../scripts/issue-state.py state <pacote.json>`, obtendo `linha=<...> etapa=<...> quem=<...> inconsistencia=<...>`.
4. **Seleção automática sem número (`/fabrica:avancar`) — sem truncamento silencioso:**
   - Listar issues abertas com a label `agente` no repositório atual usando payload mínimo e **completude garantida**: via `gh api "repos/{owner}/{repo}/issues?state=open&labels=agente&per_page=100" --paginate --slurp --jq '[.[][] | select(.pull_request == null) | {number, title, updatedAt: .updated_at}]'` (ou `gh issue list --label agente --state open --limit 100 --json number,title,updatedAt` desde que se verifique `len < 100`; atingindo o teto ou falhando a paginação, **declarar a consulta inconclusiva e parar**, sem escolher com lista parcial).
   - Aplicar a coleta mínima acima às candidatas para escolher a mais próxima do merge (em empate, menor número) cuja próxima etapa seja do agente.
5. **Fallback condicional e remoção de `status/SKILL.md`:**
   - `skills/avancar/SKILL.md` **não** referencia nem manda ler `skills/status/SKILL.md`.
   - `skills/status/estados.md` é consultado **condicionalmente** (apenas a seção pertinente, por busca ou intervalo de linhas) somente quando `quem=usuario`, `inconsistencia != -` ou houver ambiguidade que exija explicação ao operador.
6. **Releitura entre etapas encadeadas:** repetir apenas a coleta mínima + precondições + `issue-state.py`, respeitando o teto inclusivo de 4 etapas por execução e parando no primeiro portão humano, inconsistência, falha, falta de progresso ou repetição de estado+etapa.

### 2. Recuperação seletiva, completude e validade de contexto em `triagem` e `spec`
1. **Recuperação seletiva:** ambas as skills passam a instruir explicitamente:
   - listar arquivos ou buscar símbolos antes de abrir arquivos (`ls`, `rg`/`grep`), lendo apenas intervalos/seções pertinentes (`StartLine`/`EndLine` ou equivalente do harness);
   - no `docs/prd.md`, ler somente as seções e linhas ligadas à issue;
   - em `specs/`, `docs/adr/` e código-fonte, ler apenas os arquivos e trechos diretamente relacionados ao escopo, expandindo a leitura sempre que houver ambiguidade de requisito, dependência entre módulos, impacto transversal ou dúvida de contrato;
   - restringir comandos `gh` aos campos `--json` estritamente necessários e filtrar saídas longas como `gh <comando> --help`.
2. **Completude na verificação de dependências (`triagem`):**
   - Não usar truncamento silencioso (como `--limit 30`) que possa ocultar dependências abertas e alterar a decisão metodológica.
   - Para dependências já citadas no corpo da issue ou no PRD (ex.: `#N`), consultar diretamente por número com `gh issue view <nº> --json number,state`.
   - Quando for necessário varrer issues abertas do repositório para detectar dependências não citadas, usar campos mínimos (`--json number,title,labels`) com paginação completa (`gh api "repos/{owner}/{repo}/issues?state=open&per_page=100" --paginate --slurp --jq '[.[][] | select(.pull_request == null) | {number, title}]'`) ou `gh issue list --state open --limit 100 --json number,title` verificando `len < 100`; se a listagem atingir o limite ou falhar, registrar explicitamente que a consulta de dependências ficou inconclusiva em vez de assumir "nenhuma".
3. **Validade do contexto reutilizado em encadeamento (`avancar`):**
   - Em encadeamento na mesma sessão, instruções e documentação estática já carregadas (`AGENTS.md`, seções do PRD, ADRs/specs lidos na triagem) podem ser reutilizadas **somente enquanto permanecerem válidas para a referência Git/commit e o escopo atuais**.
   - Diante de mudança de baseline/branch, troca de worktree, divergência com arquivos observados ou dúvida técnica relevante, a etapa deve fazer atualização seletiva (releitura pontual do trecho afetado).
   - Nunca dispensar a verificação fresca do estado da issue no GitHub, da `Fonte do escopo` na `main` (quando aplicável) e do `Vínculo com a worktree`.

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
3. O manual em `docs/comandos.md` é atualizado nas seções de `/fabrica:avancar`, `/fabrica:triagem` e `/fabrica:spec` refletindo o uso direto de `scripts/issue-state.py`, a recuperação seletiva com completude e o carregamento progressivo, sem copiar regras ou tabelas internas.

## Telas
nenhuma (Interface: não)

## Critérios de aceite
| ID | Critério | Verificação |
|---|---|---|
| CA1 | `skills/avancar/SKILL.md` não referencia `skills/status/SKILL.md`, usa `scripts/issue-state.py` (`branch`, `pr`, `state`), restringe `acao-status.py` a `acao-externa` e `timeline` a `em-andamento`, consulta `skills/status/estados.md` só como fallback condicional e explicita interrupção segura para issue fechada, sem `agente`, falha na coleta obrigatória, PR aberto sem `headRefOid` válido, consulta inconclusiva e associação ambígua (exibindo candidatos ao operador) | unitário e manual — `bash scripts/test-otimizacao-contexto.sh` (verificação contratual/comportamental de B01) e inspeção de `skills/avancar/SKILL.md` |
| CA2 | Casos de borda do limite de 2 h de `em-andamento` em `avancar`: $\Delta < 2\text{ h}$ (inclusive $\Delta \le 0$) interrompe como recente; $\Delta = 2\text{ h}$ ou $\Delta > 2\text{ h}$ não bloqueia (esquecida); falha na `timeline`, evento `labeled em-andamento` ausente ou timestamp inválido interrompe como consulta inconclusiva | unitário — `bash scripts/test-otimizacao-contexto.sh` exercitando cada caso de borda ($\Delta < 7200$, $\Delta = 0$, $\Delta = 7200$, $\Delta > 7200$, evento ausente/inválido) |
| CA3 | Completude das consultas sem truncamento silencioso (B02): nem a seleção automática de `avancar` (sem número) nem a verificação de dependências em `triagem` usam teto silencioso como `--limit 30`; utilizam campos `--json` mínimos, filtros, consulta direta por número quando aplicável e paginação completa ou declaração explícita de consulta inconclusiva quando o teto é atingido | unitário e manual — `bash scripts/test-otimizacao-contexto.sh` (verificando ausência de truncamento silencioso e tratamento de teto atingido) e inspeção de `skills/avancar/SKILL.md` e `skills/triagem/SKILL.md` |
| CA4 | `skills/triagem/SKILL.md` e `skills/spec/SKILL.md` incluem diretrizes explícitas de recuperação seletiva e de validade do contexto reutilizado em `avancar` (reuso somente enquanto válido para a referência/escopo atuais, com atualização seletiva diante de mudança de baseline, divergência ou dúvida relevante, sem dispensar checagem fresca de estado, `Fonte do escopo` e worktree) e reduzem seus tamanhos frente à baseline (`10.786 B` e `19.902 B`) movendo blocos condicionais para arquivos locais | unitário e manual — `bash scripts/test-otimizacao-contexto.sh` (conferência de tamanho `wc -c` e presença das diretrizes) e inspeção dos arquivos |
| CA5 | Os arquivos condicionais (`atalho.md` em `triagem`; `bibliotecas-e-gh.md`, `interface-e-telas.md`, `casos-adversariais.md` e `ajuste-e-atalho.md` em `spec`) preservam integralmente os contratos, marcadores, regras de `Casos de borda`, `Casos adversariais`, `Design system`/`Telas`, `Ajuste de spec aprovada` e `Atalho: sim`, acionados por gatilhos explícitos nos respectivos `SKILL.md` e sem duplicar regras de `skills/etapas/regras.md` | unitário e manual — `bash scripts/test-regras-etapas.sh`, `bash scripts/test-otimizacao-contexto.sh` e comparação ponto a ponto contra a baseline |
| CA6 | `codex/resources.json` lista todos os novos arquivos de apoio em `files` e atualiza `dependencies` para `skills/avancar/SKILL.md`, `skills/triagem/SKILL.md` e `skills/spec/SKILL.md`, mantendo o empacotamento Codex e a paridade de versão (`0.75.5`) entre `.claude-plugin/plugin.json` e `codex/plugin.json` | unitário — `bash scripts/test-codex.sh --pacote` e `bash scripts/test-skill-frontmatter.sh` |
| CA7 | Todas as suítes unitárias de regressão exigidas passam sem falhas (`test-skill-frontmatter.sh`, `test-regras-etapas.sh`, `test-issue-state.sh`, `test-codex.sh --pacote`, `test-publication-check.sh`, `test-opencode-server.sh` e `test-otimizacao-contexto.sh`) e `docs/comandos.md` reflete o comportamento atualizado sem copiar tabelas internas | unitário e manual — execução das sete suítes em `scripts/` e leitura de `docs/comandos.md` |
| CA8 | Avaliação comparativa **antes do merge** usando instalação temporária da branch (ex.: `claude --plugin-dir <wt>` ou instalação descartável equivalente no harness) em ambiente e issue descartáveis (sem alterar a issue original `METREO #6`), mantendo equivalência de tarefa, modelo, effort, baseline, configurações e estado inicial de contexto: registra ocupação inicial e final da janela, crescimento, requisições, `cache read`, `cache write`, `input` sem cache, `output`, duração e compactações (quando disponíveis), busca a meta experimental de ~30% de redução no crescimento da janela frente ao baseline `FAB-OBS-CTX-001` (`151.753` tokens -> alvo `~106.000` ou menos, sem incentivar omissão de evidências) e valida a qualidade da SPEC gerada por revisão independente | manual antes do merge — execução controlada via instalação temporária (`claude --plugin-dir <wt>` ou equivalente) em ambiente/issue descartável, com registro da tabela de métricas e parecer independente da SPEC no PR |
| CA9 | Validação operacional nos repositórios de produto com a versão publicada após o merge, confirmando a sustentabilidade da redução de contexto e a ausência de regressão no fluxo real | depois do merge — validação operacional nos produtos reais após a publicação da versão `0.75.5` |

## Fora de escopo
- Alterações em `skills/implementar/SKILL.md`, `skills/revisar/SKILL.md`, `skills/status/SKILL.md`, `skills/metricas/SKILL.md` ou `agents/revisor.md` / `agy-agents/revisor.md`.
- Criação de novos agentes, novas skills, scripts de orquestração, infraestrutura de monitoramento ou telemetria de tokens.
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
  - `scripts/test-otimizacao-contexto.sh` (suíte unitária focal para regressão comportamental e contratual de B01, B02, carregamento progressivo e limites de tamanho; executada automaticamente pelo loop `scripts/test-*.sh` no `.github/workflows/ci.yml`)
- Removidos: nenhum.

**Dados:** nenhum (apenas arquivos temporários efêmeros em JSON na sessão para `issue-state.py` e `acao-status.py`).

**Interfaces:**
- `scripts/issue-state.py` (sem alteração de contrato):
  - `branch <issue.json>` -> nome da branch ou saída vazia
  - `pr <lista.json>` -> número do PR inequívoco ou saída vazia (erro em `pr-associacao-ambigua` / `pr-consulta-inconclusiva`)
  - `state <pacote.json>` -> `linha=<...> etapa=<...> quem=<...> inconsistencia=<...>`
- `scripts/acao-status.py` (sem alteração de contrato): lê `<comentarios.json>` e retorna linha `estado=... etapa=... ...`.
- `codex/build-plugin.py`: valida `codex/resources.json` (`files` e `dependencies`) contra links relativos e caminhos `EDITORIAL_PATH` (`scripts/...`, `skills/...`) nos arquivos Markdown.

**Decisões:**
- Extrair blocos condicionais para arquivos de apoio locais dedicados em `skills/spec/` e `skills/triagem/` (recomendação da triagem) — segue o padrão já usado em `skills/spec/template.md` e a regra do `AGENTS.md` ("Material de apoio fica ao lado do `SKILL.md`, na pasta da skill"), mantendo gatilhos explícitos e baixo acoplamento. Alternativa descartada: manter todas as regras inline no `SKILL.md` ou criar um único arquivo monolítico de referências por skill, que carregaria instruções irrelevantes junto quando apenas um gatilho se aplicasse.
- Atualizar `codex/resources.json` (inventário lido por `codex/build-plugin.py`) para registrar os novos arquivos de apoio e dependências — o `build-plugin.py` valida `EDITORIAL_PATH` e links relativos contra `manifest["dependencies"]` em `codex/resources.json`, falhando o empacotamento se um arquivo novo não estiver declarado. Alternativa descartada: alterar a lógica de descoberta do `codex/build-plugin.py`, que aumentaria o risco de regressão fora do escopo.
- Manter `skills/status/estados.md` apenas como fallback condicional no `avancar` (sem referenciar `skills/status/SKILL.md`) e explicitar na própria `skills/avancar/SKILL.md` os portões não cobertos pelo `issue-state.py` (issue fechada, ausência de `agente`, `em-andamento` recente com casos de borda de 2 h, falhas de coleta, `headRefOid` inválido e listagem truncada) — evita carregar ~32,5 KB desnecessários sem abrir brechas de segurança ou truncamento silencioso. Alternativa descartada: delegar todas as precondições ao `issue-state.py` ou usar `--limit 30` silencioso.
- Garantir completude nas consultas de listagem (`avancar` sem número e dependências em `triagem`) via paginação com `--paginate --slurp` ou checagem explícita de teto (`len < 100`), declarando consulta inconclusiva se truncar — reduz bytes trafegados via `--json`/`--jq` mínimos sem alterar a decisão metodológica. Alternativa descartada: truncar em 30 itens, o que poderia ocultar issues ou dependências válidas.
- Adicionar a suíte unitária `scripts/test-otimizacao-contexto.sh` (sem criar scripts de orquestração nem monitoramento) — cobre a regressão comportamental e contratual de B01, B02, casos de borda de 2 h e carregamento progressivo no CI padrão. Alternativa descartada: depender apenas das suítes pré-existentes, que não validam o contrato novo da coleta de `avancar` nem a ausência de truncamento silencioso.
- Incrementar a versão do plugin para `0.75.5` em `.claude-plugin/plugin.json` e `codex/plugin.json` — atende à regra do `AGENTS.md` ("Suba a `version` a cada mudança que altere comportamento") e à checagem de paridade do `codex/build-plugin.py`. Alternativa descartada: manter `0.75.4`, que violaria a regra de versionamento para mudanças de comportamento das skills.

**Fontes da documentação:**
- `gh 2.106.0` — `gh issue view --help` (`--json`, `--jq`), `gh issue list --help` (`--json`, `--limit`), `gh pr list --help` (`--json`, `--limit`), `gh pr view --help` (`--json`), `gh api --help` (`--paginate`, `--slurp`, `--jq`), todos verificados na sessão.
- `codex/build-plugin.py` e `codex/resources.json` — inspeção direta no repositório (inventário `files` e `dependencies` e validação de `EDITORIAL_PATH`).

**ADR:** nenhum (otimização interna de skills dentro dos contratos já estabelecidos pelos ADRs 0004, 0008, 0009, 0014, 0017 e 0020).

## Testes
- `bash scripts/test-otimizacao-contexto.sh`: valida o novo contrato de `avancar`, `triagem` e `spec`, incluindo: ausência de referência a `status/SKILL.md`; presença dos portões de B01 (issue fechada, sem `agente`, falha de coleta, `headRefOid` inválido, distinção ausência confirmada / inconclusiva / ambígua); casos de borda do limite de 2 h de `em-andamento` ($\Delta < 7200$, $\Delta \le 0$, $\Delta = 7200$, $\Delta > 7200$, evento ausente/inválido); ausência de truncamento silencioso e tratamento de teto atingido (B02); redução de tamanho frente à baseline (`10.786 B` e `19.902 B`); gatilhos e existência dos arquivos condicionais; diretrizes de validade de contexto reutilizado (I02).
- `bash scripts/test-skill-frontmatter.sh`: valida frontmatter de todas as skills, remissão a `autorização-de-operações`, `parseFrontmatter` do OpenCode e versão do plugin.
- `bash scripts/test-regras-etapas.sh`: valida que `skills/triagem/SKILL.md` e `skills/spec/SKILL.md` mantêm a linha exata de remissão a `skills/etapas/regras.md` antes de `## 1. ` e não duplicam regras comuns.
- `bash scripts/test-issue-state.sh`: valida integridade de `scripts/issue-state.py` (`branch`, `pr`, `state`, `spec-identity`, `spec-approved`).
- `bash scripts/test-codex.sh --pacote`: valida o empacotamento Codex via `codex/build-plugin.py` contra `codex/resources.json`.
- `bash scripts/test-publication-check.sh` e `bash scripts/test-opencode-server.sh`: validam ausência de regressão na publicação assistida e no servidor OpenCode.
- Avaliação comparativa antes do merge (CA8): executada com instalação temporária (`claude --plugin-dir <wt>` ou equivalente descartável) em ambiente e issue descartáveis sem alterar `METREO #6`, registrando todas as métricas de I03 e revisão independente da qualidade da SPEC gerada.

## Passos de produção
nenhum

## Riscos e dúvidas
- Omissão de regra condicional (ex.: `Interface: sim`, `Casos adversariais`, `Atalho: sim`) caso os gatilhos no `SKILL.md` fiquem ambíguos; mitigado com gatilhos explícitos e validação ponto a ponto no CA5.
- Falha no empacotamento Codex (`codex/build-plugin.py`) se algum link relativo ou caminho `scripts/`/`skills/` for omitido de `codex/resources.json`; mitigado pelo CA6 com `bash scripts/test-codex.sh --pacote`.
- Incentivo indevido a economizar tokens omitindo evidências ou verificações na avaliação comparativa (CA8); mitigado exigindo revisão independente de qualidade da SPEC gerada e tratando os ~30% como meta experimental sujeita à integridade técnica.

## Histórico
- 2026-12-07: criação.
- 2026-12-07: ajuste após revisão humana — incorporados B01 (portões explícitos do `avancar`, distinção de PRs e casos de borda do limite de 2 h), B02 (completude das consultas sem truncamento silencioso), B03 (avaliação comparativa antes do merge em ambiente descartável e validação operacional pós-merge), I01 (suíte focal `test-otimizacao-contexto.sh`), I02 (validade do contexto reutilizado) e I03 (métricas comparativas completas e revisão independente de qualidade).
