# Publicação assistida na Fabrica

A Next preserva o verificador da SPEC-270 no checkout confiável do operador. A prova estrutural Codex faz parte do preflight. O aceite da árvore instalada nos outros harnesses continua como evidência separada. Consulte a [distribuição filtrada](distribuicao-next.md).

O utilitário `scripts/publication-check.py` coleta fatos em leitura. A pessoa que opera a publicação recebe um relatório em português no stdout e um recibo JSON local. O recibo descreve o que foi observado naquele intervalo. A publicação e os portões de aprovação continuam com o mantenedor.

## Preparar a consulta

Use Linux, Python 3, Git, Bash e um `gh` autenticado que passe em `scripts/check-gh.sh`. A credencial precisa ter leitura de repositório, issues e Actions, incluindo jobs e logs. Chame a CLI a partir de uma **cópia confiável** da ferramenta, separada da árvore candidata. O perfil desta entrega é `github.com/ftenorio99/fabrica` com base `main` e branches de issue do próprio repositório.

Crie uma raiz privada de recibos com permissão `0700`, fora de qualquer clone e sob controle do operador. Informe a raiz absoluta em `--receipts-root` nos dois modos. Informe também caminhos absolutos sob essa raiz para a saída e, se usado, o recibo de preflight. Use um nome novo a cada observação. A CLI exige que a raiz, seus subdiretórios usados e o recibo de entrada pertençam ao operador e vedem acesso a grupo e outros. Links simbólicos e destinos existentes são recusados.

## Conferir o candidato

Preencha as variáveis abaixo com os valores observados. `CHECKPOINT` é a ref completa de uma tag local anotada. `REMOTE_HEAD` vale `absent` quando a branch ainda não existe no remoto. `VERSION_POLICY` vale `same` para a mesma versão da base ou `bump` para uma versão maior, conforme a decisão do operador.

```bash
python3 -I /copia/confiavel/scripts/publication-check.py preflight \
  --repo ftenorio99/fabrica --issue "$ISSUE" --worktree "$WORKTREE" \
  --baseline "$BASELINE" --candidate "$CANDIDATE" --head "$HEAD_PUBLICACAO" \
  --checkpoint "$CHECKPOINT" --branch "$BRANCH" --remote-head "$REMOTE_HEAD" \
  --expected-version "$VERSION" --version-policy "$VERSION_POLICY" \
  --approval-comment "$APPROVAL_ID" --receipts-root "$RECEIPTS_ROOT" \
  --receipt "$RECIBO_PREFLIGHT"
```

O candidato e o head podem coincidir. Quando forem diferentes, o head deve ser o filho direto que muda apenas a versão nos dois manifestos. A worktree gerenciada precisa estar limpa. A CLI usa uma cópia privada dos metadados Git e valida a distribuição com o builder confiável. Um builder divergente ou formato Git fora do perfil requer conferência manual.

Na issue observada, o operador informa o ID do comentário humano que declara a identidade aprovada no piloto. A declaração é uma linha própria sem formatação. Para spec completa, use a primeira forma. Para spec curta, use a segunda, com o SHA-256 do corpo integral em UTF-8 retornado pela API.

```text
fabrica:aprovo-spec caminho=specs/SPEC-<issue>.md blob=<sha40>
fabrica:aprovo-spec comentario=<id> sha256=<sha256-do-corpo-integral>
```

O marcador tem uso transitório nesta CLI. A conferência depende também de `spec-aprovada` vigente, aplicada pelo mantenedor. A migração futura deve consumir a fonte normativa operacional da #262 quando houver uma mudança aprovada para isso.

## Observar o CI do PR

Capture `DESDE` em UTC com segundos antes da publicação manual. Use o mesmo instante na retomada para manter a janela original. O recibo de preflight é opcional e serve para correlacionar o candidato com as fontes atuais.

```bash
python3 -I /copia/confiavel/scripts/publication-check.py ci \
  --repo ftenorio99/fabrica --pr "$PR" --head "$HEAD_PUBLICACAO" \
  --since "$DESDE" --receipts-root "$RECEIPTS_ROOT" \
  --receipt "$RECIBO_CI" --preflight-receipt "$RECIBO_PREFLIGHT"
```

A observação prova a tentativa vigente e o checkout do workflow conhecido `.github/workflows/ci.yml`, no evento `pull_request`. A API de steps entrega somente o log do checkout do job identificado na tentativa. O fallback lê uma entrada isolada do ZIP da tentativa quando ela existe no formato conhecido. O SHA testado pode ser o merge sintético do PR. Seus pais precisam ser a base e o head, nessa ordem. [Logs de steps no GitHub Actions](https://docs.github.com/en/rest/actions/workflow-jobs#download-step-logs-for-a-workflow-run-job)

O modo optativo de `ci-wait.sh` fornece os limites e a listagem do workflow. A CLI consulta normalmente a cada 30 s, em fatias de até 100 s e com até 15 s por consulta. O saldo disponível desde a entrada inclui autenticação e releitura. Aos 600 s, a ausência de run passa por confirmação. Para um run pendente, a última observação começa nos 15 s finais do teto de 3600 s e a CLI responde assim que a releitura termina. Se a releitura ultrapassar esse teto, o resultado é `error`.

A quinta falha consecutiva encerra a espera, inclusive em releituras e entre fatias. Uma falha transitória pode ter nova tentativa dentro do saldo restante. Uma chamada que cruza o prazo mantém o orçamento original. Uma retomada iniciada depois dele permite uma observação pontual limitada, sem nova espera. A invocação legada de três argumentos mantém suas saídas e regras.

## Estados, recibo e retomada

| Saída | Estado JSON | Próxima ação |
|---:|---|---|
| 0 | `ok` | Conferir a publicação manual ou encaminhar a evidência para revisão. |
| 1 | `failed` | Examinar a falha comprovada do CI obrigatório. |
| 2 | `invalid_input` | Corrigir argumentos, destino ou recibo anterior. |
| 3 | `mismatch` | Conferir as identidades divergentes. |
| 4 | `absent` | Conferir o disparo do CI. |
| 5 | `pending` | Observar novamente a tentativa vigente com o mesmo início UTC. |
| 6 | `inconclusive` | Conferir a evidência. Inclui perfil ou checkout sem prova suficiente e conclusões `skipped` ou `neutral`. |
| 7 | `error` ou estado da observação se a gravação falhar | Corrigir a leitura, dependência ou destino. |

O recibo tem `schema_version: 1`, modo, estado, código, identidade tipada, verificações, horários, contagens e ação sugerida. Uma observação classificada pode gerar recibo mesmo com resultado negativo. Corpo de issue ou PR, log bruto, URL assinada, ambiente e caminho local ficam fora do recibo e do relatório. Os contratos Execution Result v1, Usage Record v1 e Review Result v1 mantêm seus formatos.

A CLI valida os caminhos e todo o recibo de preflight fornecido antes das consultas. Na escrita, sincroniza um arquivo temporário anônimo com permissão `0600` e publica o JSON completo em uma operação de link exclusivo. Reconfere a identidade e a localização da raiz e do diretório antes do link e novamente após sincronizar o diretório. A operação requer Linux com `O_TMPFILE`, `/proc/self/fd` e um sistema de arquivos que suporte essas operações e `fsync`. Uma dependência ausente impede a confirmação.

O relatório em stdout informa `persistencia=confirmada` separadamente do resultado da observação, inclusive se ela for negativa. Uma falha durante a gravação, sincronização, validação final ou fechamento do temporário produz `persistencia=indeterminada` e saída `7`. Um JSON pode estar visível após uma falha ou interrupção entre o link e a confirmação. O temporário anônimo é liberado ao fechar seu descritor. A CLI preserva qualquer entrada no nome final, inclusive uma substituição feita por outro escritor. Em caso de incerteza, inspecione o destino e use um nome novo para observar novamente.

Mantenha a raiz e o caminho até ela estáveis durante a operação. A exclusividade e a publicação atômica pressupõem essa estabilidade, e a confirmação de durabilidade depende do `fsync` do sistema de arquivos. Um processo com autoridade equivalente pode mover a raiz entre a checagem e o link e tornar um recibo visível em outro local. As verificações podem detectar a mudança, mas não impedem essa visibilidade. A suíte offline caracteriza esse limite do modelo de confiança.

Para retomar, use um destino novo e leia novamente as fontes vigentes. Compare a identidade observada antes de reaproveitar uma referência de outro turno. A aprovação, a identidade do PR e a tentativa atual vêm das fontes da nova observação.

Em uma falha parcial de paginação, a contagem de consultas pode ficar abaixo do total de páginas tentadas pelo `gh`.

### Verificações no recibo

Cada `checks[].id` identifica uma fase e `reason` carrega um código estável. Os sufixos `divergente`, `mudou` e `nao_ancestral` sinalizam contradição observada. `indeterminado`, `indisponivel`, `insuficiente` e `fora_do_perfil` identificam a prova faltante ou uma limitação. `conferido` e `revalidada` registram o que foi comprovado.

| ID | Motivos e informação associada |
|---|---|
| `repository` | `repositorio_conferido` registra o ID. `repositorio_divergente`, `proprietario_indeterminado` e `gh_indisponivel` mostram a origem da interrupção. |
| `git` | `git_conferido` registra baseline e head remoto. `baseline_divergente` pode incluir o drift observado. `worktree_suja`, `checkpoint_divergente` e `delta_publicacao_divergente` indicam qual identidade ou condição exige atenção. |
| `approval` | `identidade_normativa_conferida` registra o blob ou ID e hash do comentário. `aprovacao_sem_identidade`, `aprovacao_ambigua`, `aprovacao_revogada` e `spec_divergente` indicam quais fontes precisam ser verificadas. |
| `distribution` | `pacote_estrutural_conferido` registra o builder, os blobs e a versão gerada, com as verificações de paridade aplicáveis. `builder_candidato_divergente`, `builder_recusou_pacote`, `inventario_invalido` e `manifestos_divergentes` apontam a etapa da distribuição. |
| `pull_request` | `pr_conferido` registra head, base e branch. `recibo_preflight_divergente` indica conflito entre handoff e fontes atuais. |
| `workflow` e `wait` | `workflow_conferido` registra ID e caminho. `run_ci_ausente`, `run_ci_pendente`, `consulta_ci_falhou` e `listagem_ci_incompleta` descrevem a descoberta e a espera. |
| `checkout` | `checkout_conferido` registra SHA, job, step e blob do workflow. `perfil_workflow_desconhecido`, `prova_checkout_ambigua_ou_ausente`, `ref_checkout_divergente`, `pais_checkout_divergentes` e `conclusao_ci_insuficiente` apontam a prova que faltou ou divergiu. |
| `recheck` e `result` | `fontes_revalidadas` marca a releitura. `fontes_mudaram` e `tentativa_ci_mudou` invalidam a observação. `ci_obrigatorio_falhou` registra falha comprovada. |

## Validação offline e medição do piloto

Rode `bash scripts/test-publication-check.sh` em Linux com `libseccomp.so.2`. A suíte usa Git temporário, relógio e GitHub simulados, bloqueia rede nos processos de fixture e exercita as duas interfaces com recibo de handoff. `bash scripts/test-ci-wait.sh` cobre também o modo legado.

O CA10 exige autorização específica para um piloto real. Quando o piloto for autorizado, compare tarefas equivalentes e registre chamadas do agente, consultas do coletor, tempo ativo, duração da espera e do job, espera humana e cobertura de evidência. Compare contadores de tokens apenas com a mesma fonte e escopo. [Critérios da SPEC-270](../../specs/SPEC-270.md)
