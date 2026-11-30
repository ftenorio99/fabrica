# SPEC-270 · Verificação do candidato e evidências do CI

**Issue** #270 · **Classe** `implementacao-complexa` · **Tamanho** G · **Interface** CLI · **Data** 30/11/2026

**Status** Spec canônica para aprovação normativa · **Baseline** `f1cd7fdb04a1f09220f88c5598b8d05cd0e2e2e1` (Fabrica 0.70.0)

Esta revisão incorpora a decisão técnica sobre a raiz privada e a confirmação da persistência de CA8/CA9. A identidade canônica anterior é o commit `0560c6cca23fc254cf05a00c1cab7cca775ebda1`, blob `4cbac8e2b2ad726bf6c80cceae7b7c01bad1aefd`. A identidade desta revisão está no portão de aprovação humana. [Rascunho de referência](https://github.com/ftenorio99/fabrica/issues/270#issuecomment-7267883656)

## Objetivo

O operador da Fábrica faz uma chamada antes da publicação manual e uma depois. Cada modo mostra as identidades conferidas, as lacunas e o próximo passo, e grava um recibo local que outra sessão consegue usar para repetir a observação. O escopo vem do corpo da issue e da P10 da reavaliação do backlog. F6 e F9 do PRD orientam CI e medição.

## Interface proposta

Chamar `python3 scripts/publication-check.py` a partir de uma cópia confiável da ferramenta. O perfil inicial cobre `github.com/ftenorio99/fabrica`, base `main` e branches de issue do próprio repositório.

```text
publication-check.py preflight --repo OWNER/REPO --issue N --worktree PATH
  --baseline SHA --candidate SHA --head SHA --checkpoint refs/tags/...
  --branch BRANCH --remote-head SHA|absent --expected-version X.Y.Z
  --version-policy bump|same --approval-comment ID --receipts-root DIR --receipt FILE

publication-check.py ci --repo OWNER/REPO --pr N --head SHA
  --since YYYY-MM-DDTHH:MM:SSZ --receipts-root DIR --receipt FILE [--preflight-receipt FILE]
```

Flags obrigatórias explícitas, IDs positivos, SHA Git de 40 hexadecimais minúsculos e datas UTC válidas com segundos. `--receipts-root` é obrigatório nos dois modos e indica um diretório absoluto existente. Exigir o argumento a cada invocação, sem fallback para ambiente, diretório corrente, pasta temporária ou configuração do candidato. Os caminhos de `--receipt` e, quando fornecido, `--preflight-receipt` são absolutos e ficam sob essa raiz. `--since` é o início da publicação manual, capturado antes de publicar e reutilizado na retomada. O instante inicial é inclusivo e uma data futura dá uso inválido. Em ambos os modos, o relatório em português vai para stdout e resume estado da observação, estado da persistência, identidades, referências, motivo e ação prevista. stderr contém apenas diagnósticos sanitizados da CLI.

## Pré-publicação

1. **Repositório, branch e worktree.** Usar `check-gh.sh` e consultas GET do GitHub no host fixo. Conferir nome e ID do repositório retornado, issue aberta, URLs efetivas de fetch e push de `origin` e a branch `<tipo>/<issue>-<descrição>`. Validar a worktree registrada em `<clone>/.worktrees/<issue>` pelo diretório comum do Git e pelo par ref/HEAD em `git worktree list --porcelain -z`. A worktree deve estar limpa de mudanças rastreadas e arquivos não ignorados. Arquivos ignorados ficam fora da leitura de conteúdo e do pacote. Conferir que a branch remota está ausente ou no SHA declarado e que, quando presente, seu SHA é antecessor ou igual ao head de publicação. Identidade de remoto divergente, HEAD destacado, worktree errada ou branch movida bloqueiam a conferência.
2. **Baseline e checkpoint.** Ler a `main` corrente no GitHub e exigir igualdade com `--baseline`, disponível localmente como commit e ancestral do candidato. Usar o diagnóstico do `base-drift.sh local` quando a base observada avançar e estiver disponível localmente. O diagnóstico roda em cópia descartável, pois o modo local de `git merge-tree --write-tree` pode gravar objetos. Avanço da base bloqueia o resultado positivo, inclusive sem sobreposição. Conferir tag local anotada `refs/tags/checkpoint/<issue>-…`, objeto da tag e alvo direto igual a `--candidate`. Ler tudo por SHA completo. O head de publicação é o candidato ou um único commit filho direto que exclusivamente altera os campos `version` de `.claude-plugin/plugin.json` e `codex/plugin.json`, preservando os demais campos e modos. Divergência ou objeto obrigatório indisponível é reportado com o motivo e o SHA observável.
3. **Spec normativa.** Ler da issue a label vigente e o comentário de aprovação indicado, pertencente à própria issue. Exigir comentário sem edição, atribuído pela API ao ID do proprietário do repositório, e um registro explícito da identidade aprovada. Para spec completa, o registro fixa caminho `specs/SPEC-<issue>.md` e SHA do blob, que deve coincidir no candidato e no head. Para spec curta, deve ser a spec de atalho da triagem aplicável e o registro fixa ID e SHA-256 do corpo UTF-8 integral devolvido pela API. Se existe spec completa aplicável, sua identidade prevalece. Usar os campos declarativos abaixo em uma linha independente do comentário de aprovação. Fonte ausente, formato ambíguo ou autorização ilegível dão `inconclusive`. Uma identidade diferente ou uma revogação observável dão `mismatch`. A label e o recibo isolados carecem da identidade aprovada. Reusar as identidades do [ADR 0024](https://github.com/ftenorio99/fabrica/blob/f1cd7fdb04a1f09220f88c5598b8d05cd0e2e2e1/docs/adr/0024-contrato-de-revisao-agnostico-de-runtime.md).

```text
fabrica:aprovo-spec caminho=specs/SPEC-<issue>.md blob=<sha40>
fabrica:aprovo-spec comentario=<id> sha256=<sha256-do-corpo-integral>
```

No piloto, `fabrica:aprovo-spec` é um marcador transitório de entrada desta CLI. Junto da label `spec-aprovada` vigente, permite conferir se a identidade declarada é a mesma que o mantenedor aprovou. A sequência de eventos da label precisa atribuir sua aplicação vigente ao mantenedor. Usar a declaração explícita mais recente do proprietário e exigir que corresponda ao ID de entrada. Uma remoção posterior ao comentário exige novo registro explícito. Registros históricos que a CLI não consiga verificar seguem o fluxo humano vigente.

A convergência futura deve fazer a CLI consumir a mesma fonte normativa operacional da #262 e retirar o marcador após uma transição compatível, em mudança própria aprovada. Durante o piloto, `fabrica:aprovo-spec` tem efeito exclusivamente local nesta verificação e a #262 mantém seu contrato. Skills, estados, leitores de aprovação e a operação da #262 ficam fora do incremento.

4. **Versão e distribuição.** Ler os manifestos do candidato/head e da baseline pelos blobs. Exigir identidade `fabrica`, versões válidas, paridade Claude/Codex e igualdade com a versão esperada no head. Comparar componentes numericamente à baseline. `bump` exige versão maior e `same` exige igualdade. O operador indica a política apropriada à mudança. Verificar que o marketplace Claude aponta para `./`.

   A validação estrutural do pacote executa apenas o builder e auxiliares de uma cópia confiável, com identidade de código conferida antes da execução. Em diretório temporário privado, materializar os blobs do head como dados. Colocar o manifesto e o inventário do head junto à cópia confiável do builder, pois são lidos a partir de seu diretório. Tratar os recursos do candidato como dados para leitura, validação ou cópia, inclusive quando forem scripts. Executar em ambiente controlado, sem importar módulos, fazer `source`, rodar testes ou invocar outros executáveis da árvore candidata. Recusar redirecionamentos e tipos de arquivo incompatíveis. Se o builder do head divergir do confiável ou a validação exigir executar código do candidato, registrar `inconclusive` e encaminhar para revisão. Mesmo que o pacote contenha scripts byte a byte, sua validação estrutural termina sem instalá-lo ou executá-lo.

   Registrar blobs, identidade do builder, versão gerada e resultado. Para superfícies compartilhadas tocadas, indicar quais verificações de paridade Claude/Antigravity e OpenCode se aplicam e quais ainda exigem evidência.
5. **Releitura.** Antes de fechar o recibo, reler HEAD/ref, estado da worktree, checkpoint, refs remotas, fonte de aprovação e label. Mudança observável torna o resultado divergente. Uma retomada consulta novamente as fontes. A observação vale para as identidades lidas no intervalo informado.

## Evidência do CI

1. **Identidade do PR.** Ler o PR no repositório informado e exigir PR aberto, origem no próprio repo, base `main` e head igual ao SHA esperado. Guardar IDs, refs e SHA corrente da base. Quando houver `--preflight-receipt`, conferir o esquema, o estado `ok` e a consistência de repo, head, branch e baseline com os dados atuais do PR e do GitHub. Usar o recibo só como referência de correlação. As leituras atuais do PR, da base e do Actions são obrigatórias mesmo com recibo anterior. Mudança observada de origem, base ou head invalida a correlação.
2. **Espera.** Reusar `ci-wait.sh` com um modo optativo de retorno estruturado e filtro de workflow. A invocação legada de três argumentos conserva integralmente consultas, temporização, saída textual, códigos de saída e interpretação das conclusões, inclusive `skipped` e `neutral`. O modo novo usa os limites do helper no recorte do workflow esperado e classifica `skipped` e `neutral` como `inconclusive` para CI obrigatório. Limitar a descoberta ao workflow ID resolvido de `.github/workflows/ci.yml`, evento `pull_request`, head exato, repo de origem, branch e criação do run em ou depois de `--since`. Paginação ou resposta incompleta impede afirmar ausência ou selecionar um run como definitivo. Entre runs elegíveis ordenados por criação e número do workflow, usar o mais recente de atribuição comprovada e sua tentativa atual. Se um run mais recente ainda puder ser do PR, preservar a pendência ou a lacuna até resolver a atribuição. Um rerun de run anterior a `--since` fica fora da janela. Quando a API trouxer vínculo com o PR, exigir número, head e base coerentes. Na ausência do vínculo, exigir a ref exata do PR na prova do checkout.
3. **Limites.** Consultar a cada 30 s, em fatias de até 100 s, com teto de 15 s por consulta e até cinco falhas de leitura consecutivas. Uma única invocação do operador tem prazo global ancorado no `--since` original. A coordenação mantém o prazo e o contador de falhas entre fatias. Só uma leitura válida e completa zera o contador. Fim de fatia, mudança de run ou nova tentativa de workflow não zeram a contagem. O início de consulta e seu timeout respeitam o saldo do orçamento global, inclusive na releitura final. Aos 600 s sem run elegível, devolver `absent` se a leitura foi completa. Aos 3600 s com run ou tentativa em andamento, devolver `pending`. Uma leitura com evidência completa concluída até a borda pode ser classificada. A quinta falha consecutiva, inclusive se a sequência atravessar fatias, ou uma falha de leitura impeditiva no prazo final, resulta em `error`. Uma retomada após o prazo permite uma observação imediata e limitada das fontes com o mesmo `--since`, sem abrir uma nova janela de polling.
4. **Execução efetiva.** O perfil inicial é o workflow conhecido da Fabrica em `.github/workflows/ci.yml`, no evento `pull_request`, comparado por blob com o perfil confiável e vinculado ao ID retornado pelo Actions. Provar uma cadeia coerente entre run, tentativa vigente, job único `testes`, versão fixada do checkout, nomes e números dos steps de checkout e de suítes unitárias, ref do PR e commit efetivamente testado. Consultar jobs e logs pela tentativa exata. Ler como dado apenas o arquivo correspondente ao step de checkout. Exigir ali uma única linha de SHA vinculada a `git log -1 --format=%H` emitido pela ação fixada. O perfil inicial exige checkout de merge sintético, com `refs/pull/<pr>/merge` ou a ref local correspondente para o mesmo PR. Consultar o commit observado e exigir os dois pais ordenados `[base_sha, head_esperado]`. Conferir o blob do workflow no commit efetivamente lido contra o perfil confiável. Perfil desconhecido, formato ambíguo ou qualquer lacuna de prova dão `inconclusive`. Identidade observada de outro PR, tentativa, ref ou SHA impede resultado positivo.
5. **Classificação e releitura.** Sucesso exige `success` na tentativa, no job e nos steps obrigatórios, além da cadeia de prova completa do perfil. Uma falha terminal de CI comprovada na tentativa e no job esperados, atribuída ao checkout verificado, sai `failed`. Se uma falha anterior ao checkout impedir provar a identidade testada, registrar a conclusão observada e devolver `inconclusive`. `skipped` e `neutral` também dão `inconclusive`. Se houver fatos incompatíveis, como duas identidades de checkout, a evidência fica inconclusiva, salvo divergência objetiva de identidade já comprovada, que dá `mismatch`. Antes de persistir, reler PR, seleção do run e tentativa corrente. Mudança de identidade dá `mismatch`. Run/attempt mais recente ainda em execução volta à espera se houver orçamento ou termina `pending`. Registrar link da tentativa, metadados do job e SHA testado separado do head do PR. Preencher resumo de suíte e exclusões apenas com evidência e fonte.

No [CI do PR #269](https://github.com/ftenorio99/fabrica/actions/runs/46343631515/attempts/1), a API de runs e jobs reporta o head `a5ab8199…` e a lista de PRs do run vem vazia. O checkout registra `refs/remotes/pull/269/merge` e testa `4481bb19…`, cujo segundo pai é aquele head. O piloto precisa cobrir esse caminho, inclusive a falta do vínculo na API. [Eventos do GitHub Actions](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request) · [API de runs](https://docs.github.com/en/rest/actions/workflow-runs) · [API de jobs](https://docs.github.com/en/rest/actions/workflow-jobs)

## Estados e códigos de saída

| Código | Estado | Condição |
|---|---|---|
| 0 | `ok` | Todas as verificações do modo atendidas. |
| 1 | `failed` | Falha comprovada no CI obrigatório do PR. |
| 2 | `invalid_input` | Uso, caminho ou recibo de entrada inválido, detectados antes da consulta. |
| 3 | `mismatch` | Identidade ou condição obrigatória contradiz a entrada ou a releitura. |
| 4 | `absent` | Nenhum run elegível ao fim da janela de descoberta, com leitura completa. |
| 5 | `pending` | Run/tentativa elegível ainda em execução no limite. |
| 6 | `inconclusive` | Leitura suficiente para encontrar a lacuna, sem prova obrigatória verificável. |
| 7 | `error` | Erro de leitura, dependência, autenticação ou persistência impede a observação. |

Classificar primeiro uso inválido, depois divergência de identidade comprovada e depois erro que impeça a classificação. Em seguida usar a prova do modo. Erro na persistência prevalece e nunca retorna 0. A ausência de um run por identidade e janela é distinta de falha ao ler a API.

## Recibo local e confidencialidade

JSON compacto UTF-8, uma linha com quebra final, com campos obrigatórios `schema_version: 1`, `mode` (`preflight` ou `ci`), `status`, `exit_code`, `repository: {name,id}`, `started_at`, `observed_at`, `identity`, `checks`, `metrics` e `next_action`. `checks` tem ordem fixa e itens `{id,status,reason,evidence}`, com IDs e motivos estáveis documentados no guia. Campos observáveis indisponíveis valem `null` e têm motivo. `next_action` é código de ação para o operador, sem comando executável. Ordem estável de campos e listas, com timestamps, durações e contagem de consultas identificados como observações variáveis.

| Modo | Campos de `identity` |
|---|---|
| `preflight` | `issue`, `baseline_sha`, `candidate_sha`, `head_sha`, `branch`, `remote_branch` (estado e SHA), `checkpoint` (ref, objeto e alvo), `spec` (tipo, blob ou ID/hash, comentário de aprovação), `version` (política, esperada, baseline, Claude, Codex e marcador gerado). |
| `ci` | `pr`, `expected_head_sha`, `head_sha`, `branch`, `base_sha`, `since`, `workflow` (ID e caminho), `event`, `run` (ID, tentativa, estado, conclusão, horários e URL), `job` (ID, nome, estado, conclusão e horários), `tested_sha`, `checkout_source`. |

IDs da API e tentativa são inteiros positivos, SHAs e timestamps usam os formatos da interface e a URL é derivada do run/attempt. `metrics` registra `elapsed_ms`, `api_requests` (inclui chamadas de dados que falharam) e `poll_queries`. Em pré-publicação, `poll_queries` vale zero.

### Raiz de recibos e modelo de confiança

O operador confiável indica uma raiz privada existente, sob seu controle, fora de clones e worktrees. A identidade do operador executa a CLI e grava os recibos diretamente. A raiz e as subpastas usadas para recibos ficam sob essa identidade e com acesso vedado a grupo e outros. O operador mantém a raiz, seus ancestrais e o caminho abaixo dela estáveis durante a operação. A contenção cobre erros acidentais e escritores concorrentes que respeitem esse modelo. Processos com autoridade equivalente para mover a árvore, alterar permissões ou substituir entradas ficam fora da garantia de localização. A detecção de mudança e a tentativa de limpeza são úteis nesse cenário, mas uma entrada removida posteriormente pode ter ficado visível onde a árvore foi movida.

Antes de consultar o GitHub, validar a raiz, o destino novo e o recibo de entrada, se houver. Conferir o caminho completo, recusar travessia, componentes simbólicos, destinos fora da raiz ou em clone/worktree e entradas de saída já existentes. Ancorar a escrita no diretório validado. A entrada de handoff deve ser um recibo válido de preflight sob a raiz. Arquivos brutos do candidato, do GitHub e dos logs continuam sendo dados.

### Persistência e confirmação

Para cada observação classificada, inclusive negativa, escrever o JSON inteiro em temporário privado com modo `0600`. Sincronizar o arquivo antes de publicar o nome final por operação atômica e exclusiva, sem sobrescrita. Verificar a identidade e a localização do diretório antes da publicação do nome e na checagem final. Sincronizar o diretório para confirmar a gravação. A atomicidade garante que o nome final aponta para um arquivo completo quando fica visível. A confirmação depende também da sincronização e da verificação final dentro do modelo de confiança.

O relatório separa a persistência do `status` e do `exit_code` da observação no JSON. Marcar `persistencia=confirmada` só quando a escrita, a publicação exclusiva, as verificações e as sincronizações obrigatórias forem concluídas. Uma observação negativa pode ter persistência confirmada. Entrada inválida retorna `2` antes das consultas e da escrita. Se a persistência ou a limpeza não puder ser confirmada, emitir `persistencia=indeterminada` e sair `7`. A existência de um arquivo ou a leitura de `status: ok` nele não confirma sua persistência.

Uma falha de `fsync` anterior à publicação do nome deixa o destino sem confirmação. Se a falha ou interrupção ocorrer depois da publicação do nome, a entrada final pode ter ficado visível. Limpar somente temporários exclusivos da invocação e, quando houver garantia de continuidade de posse até a remoção, a entrada final publicada por ela. Preservar entradas substituídas por outro escritor. Uma conferência de inode isolada antes de remover não basta se outro processo puder substituir o nome nesse intervalo. Diante de posse incerta ou limpeza impossível de verificar, preservar a entrada e declarar estado indeterminado. Um encerramento abrupto pode impedir a emissão da confirmação. Na ausência dela, o operador trata o arquivo eventualmente presente como observação sem persistência confirmada.

O recibo registra evidência observada e seu intervalo. Seu efeito é informativo. Aprovação, autorização de escrita e identidade atual vêm das fontes vigentes e dos portões humanos. Retomar com saída nova, mesmas entradas quando ainda aplicáveis e releitura de Git e GitHub. Conferir novamente refs, aprovação e evidências atuais conforme o modo. Uma divergência invalida o vínculo com o recibo anterior, ainda que ele tenha `status: ok`. Execution Result v1, Usage Record v1 e Review Result v1 mantêm os contratos e fixtures vigentes.

Ler objetos Git sem atualizar índice, refs ou objetos do clone. No GitHub, usar operações GET e dados estruturados. Usar subprocessos com argumentos fixos/validados, sem shell para entradas, e helpers vindos de cópia confiável. Ler logs dentro de limites explícitos e sem extrair arquivos do ZIP. Para o piloto, até 32 MiB do ZIP recebido e 1 MiB do step selecionado, ambos inclusivos. Excesso, duplicidade de entrada ou formato inesperado deixam a prova inconclusiva. Descartar os dados brutos ao final. Em relatório, recibo e erros, emitir apenas valores tipados, chaves de motivo e links canônicos derivados dos IDs. Excluir ambientes, cabeçalhos, URLs assinadas, caminhos locais absolutos, texto de issues/PRs, logs e mensagens cruas do Git/`gh`. Texto externo é dado inerte.

## Critérios de aceite

| ID | Critério | Verificação |
|---|---|---|
| CA1 | Para candidato limpo com identidades coincidentes, cada forma de spec aprovada sai 0. Um único commit de versão permitido mantém o candidato e o head distintos no recibo. | CLI offline com Git temporário e API simulada. |
| CA2 | Repo, branch, worktree, head remoto, base avançada, checkpoint errado e mudança na releitura não passam. Arquivo rastreado alterado ou não ignorado na worktree bloqueia. Índice, objetos e refs do clone permanecem iguais. | CLI offline com um caso por divergência e comparação de estado do Git. |
| CA3 | Blob ou hash diferente, label revogada, referência de outra issue e spec curta editada bloqueiam. Aprovação sem identidade ou ambígua é inconclusiva. O marcador transitório só é interpretado pela CLI do piloto. | Fixtures de comentários, timeline e objetos Git. |
| CA4 | Manifestos divergentes, política de versão violada, marketplace inválido, inventário incoerente ou marcador distribuído de outro SHA/versão impedem 0. O caso válido demonstra uso dos metadados do head por builder confiável. Um builder divergente fica inconclusivo e scripts do candidato com sentinela não são executados. | Builder confiável em cópia descartável com mutações de fixture e sentinelas de execução. |
| CA5 | Um PR válido com workflow conhecido, tentativa vigente, job e steps corretos, ref e pais do merge sintético verificáveis sai 0. O recibo distingue os SHAs e inclui URL e tentativa. O caso sem vínculo de PR na API usa a ref e os pais do checkout. | Fixtures do Actions modeladas no PR #269 e casos de controle. |
| CA6 | Fork, PR fechado, head movido, base incompatível, checkout de outro SHA, run de outro workflow/evento/head, tentativa obsoleta, `skipped`, `neutral` e prova conflitante não saem 0. Falha terminal com prova suficiente da tentativa e checkout corretos sai 1. Logs indisponíveis sem outra prova, perfil desconhecido ou cadeia incompleta dão 6. | Fixtures com alternância de PR, runs, tentativas e jobs, workflow alterado, ref errada, pais trocados e falha antes do checkout. |
| CA7 | Um run criado no início exato é elegível. Sem run aos 599 s, a fatia pode continuar. Aos 600 s, sem run e com leitura completa, sai 4. Aos 3600 s com execução pendente, sai 5. Cinco falhas consecutivas, inclusive entre fatias, ou falha impeditiva no limite retornam 7. Leitura válida zera a contagem e nova tentativa em curso invalida sucesso anterior sem reiniciar o prazo. A entrada legada preserva saída, limites, códigos e conclusões. | Relógio controlado, API simulada, caso 4+1 entre fatias, releitura no prazo e suíte legada de `ci-wait.sh`. |
| CA8 | Raiz obrigatória ausente ou inválida, saída fora da raiz, clone/worktree, travessia, symlink, destino existente ou recibo de entrada inválido saem `2` antes de qualquer consulta. A raiz não tem fallback. Metadados e logs com texto inesperado permanecem inertes. ZIP acima do limite ou com arquivo do step ambíguo não produz 0. Nenhum dado bruto, segredo ou chamada de escrita aparece nos artefatos. | Fixtures de caminhos, entradas e sentinelas, registro de argumentos e prova de ausência de consultas para entradas inválidas e de escritas remotas. |
| CA9 | Sob raiz estável, dois escritores para o mesmo destino deixam um único JSON completo de esquema 1 e modo `0600`. Entrada existente, symlink ou arquivo substituído por outro escritor é preservado. O relatório confirma persistência separadamente do estado da observação, inclusive para observação negativa gravada. Falha de sincronização ou limpeza sem confirmação resulta em `7` e `persistencia=indeterminada`. A retomada relê as fontes atuais e rejeita identidade divergente. | Fixtures offline de corrida, sincronização, substituição de entrada, retorno negativo confirmado e retomada. Preservar a caracterização da movimentação concorrente por autoridade equivalente, fora da garantia, com observação de visibilidade anterior à limpeza. |
| CA10 | Mediante autorização humana específica para o piloto real, um caso assistido reproduz, em uma invocação por modo, as identidades e referências obrigatórias da conferência manual e permite reconstituí-las em outra sessão pelo recibo. A anotação do piloto registra contagens, tempos e cobertura. | Manual, em PR e ambiente autorizados separadamente. Sem autorização, permanece pendente e as fixtures offline não o substituem. |

## Testes e medição

Na futura adequação, após aprovação normativa e autorização humana excepcional, rodar `bash scripts/test-publication-check.sh`, `bash scripts/test-ci-wait.sh`, `bash scripts/test-base-drift.sh`, `bash scripts/test-check-gh.sh` e `bash scripts/test-codex.sh` em ambiente offline. As suítes novas seguem o laço `scripts/test-*.sh` já executado pelo CI. Usar repositório e refs temporários, stubs de `gh` e de relógio, e fixtures locais do GitHub com ZIP sintético. Bloquear rede nas suítes novas e verificar comandos, limites e ausência de efeitos. Verificar os contratos V1 com as suítes e fixtures existentes. A validação estática cobre a documentação e a paridade de versão.

Cobrir CA8 e CA9 com os seguintes cenários offline:

| Caso | Evidência exigida |
|---|---|
| Raiz e caminhos inválidos | Omitir `--receipts-root` com ambiente configurado e verificar que o resultado continua `2`. Repetir com raiz inexistente ou compartilhada, clone/worktree, travessia, symlinks em componentes ou no destino, arquivo preexistente e handoff inválido ou fora da raiz. O stub registra zero consultas. |
| Escritores sob raiz estável | Disputar o mesmo arquivo com dois escritores. Conferir que apenas um confirma a gravação e que o destino contém um único JSON completo em `0600`. Conferir também uma observação negativa com persistência confirmada. |
| Falhas de persistência | Injetar erro de `fsync` do arquivo antes do link e do diretório depois do link. Em ambos os casos, exigir `7`, estado indeterminado e ausência de confirmação. Simular uma falha de limpeza e verificar que ela mantém o estado indeterminado. |
| Substituição durante a limpeza | Interpor uma entrada de outro escritor antes da limpeza. Verificar que o conteúdo substituto é preservado e que uma situação cuja posse não pode ser confirmada é reportada como indeterminada. |
| Movimentação por autoridade equivalente | Preservar o teste de caracterização que move o diretório entre a checagem e a publicação e observa a entrada antes de qualquer limpeza. Registrar que esse cenário está fora da garantia de localização, sem usar o desaparecimento posterior como prova de ausência de visibilidade. |

No piloto, usar tarefas de escopo comparável às quatro observações da reavaliação. Anotar por publicação e por modo chamadas do agente, consultas GitHub do coletor, tempo ativo do operador/agente, duração da espera automatizada, duração do job e espera humana. Registrar cobertura da coleta, casos incompletos e falhas de retomada, com método e tamanho da amostra. Usar o mesmo escopo de contador na comparação. Se houver tokens comparáveis, anotar entrada, cache e saída separadamente, com fonte e cobertura. Medir a redução observada de trabalho e consultas manuais após obter equivalência das evidências obrigatórias. Um caso isolado valida a utilidade do recibo para a retomada.

## Plano em três partes

| Parte | Entrega após aprovação normativa | Verificação offline e checkpoint interno |
|---|---|---|
| **270.1 · Preflight, aprovação, versão e distribuição** | Validar as identidades Git/GitHub e a regra transitória de aprovação. Conferir versão, manifestos e pacote com ferramentas confiáveis e dados do candidato. | Exercitar CA1–CA4 no nível das verificações e o isolamento de código do CA8. Registrar commit, blob da spec, casos rodados e limites no checkpoint local anotado `checkpoint/270-parte-1-<sha-curto>`. |
| **270.2 · Espera e evidência do CI** | Acrescentar o modo optativo de `ci-wait.sh` com orçamento contínuo. Provar a identidade do checkout, classificar a tentativa corrente e preservar a interface legada. | Exercitar CA5–CA7, os limites de logs do CA8 e a suíte legada com fixtures. Registrar commit, blob da spec e resultados no checkpoint local `checkpoint/270-parte-2-<sha-curto>`. |
| **270.3 · Recibo, confidencialidade, integração e documentação** | Integrar os dois modos, escrita local atômica, relatório sanitizado, retomada e guia. Registrar paridade da versão no momento autorizado para a futura mudança, sobre a base vigente. | Conferir CA1–CA9 de ponta a ponta offline, contratos V1 e escopo. Registrar commit, blob da spec, cobertura e CA10 pendente no checkpoint local `checkpoint/270-parte-3-<sha-curto>`. |

Em cada retomada, começar pelo blob aprovado, checkpoint local anterior, CAs da parte e diff do intervalo. Abrir os helpers e fixtures correspondentes e ampliar a leitura quando houver dependência transitiva. Conferir a identidade atual nas fontes antes de seguir. Os checkpoints registram progresso e evidência interna para a mesma issue. A autorização do piloto real do CA10 é separada da aprovação normativa e dos checkpoints.

## Arquivos previstos e dependências

| Arquivo | Mudança prevista |
|---|---|
| `specs/SPEC-270.md` | Spec canônica e plano das três partes, com identidade registrada para aprovação normativa. |
| `scripts/publication-check.py` | CLI Python 3 com biblioteca padrão, usando Git, Bash, `gh` e helpers existentes. |
| `scripts/ci-wait.sh` e `scripts/test-ci-wait.sh` | Acrescentar o caminho optativo estruturado e comprovar a compatibilidade legada. |
| `scripts/test-publication-check.sh` e `scripts/fixtures/publication-check/` | Exercitar o contrato offline e o comportamento conservador. |
| `docs/guias/publicacao-assistida.md`, `docs/README.md` e `AGENTS.md` | Documentar o comando, recibo, piloto e suíte. |
| `.claude-plugin/plugin.json` e `codex/plugin.json` | Subir em paridade a versão da futura mudança de comportamento, sobre a `main` vigente. |

Consultar o builder e o inventário `codex/resources.json` como entradas de verificação, o workflow do repositório como perfil do CI e `scripts/check-gh.sh` / `scripts/base-drift.sh` como helpers. `gh` deve cumprir o piso do helper. Leitura autorizada de repositório, issues e Actions, inclusive jobs/logs, é necessária para prova completa. O piloto roda de um checkout confiável no ambiente Linux já usado pelas suítes. Nenhuma issue em aberto é pré-requisito. A implementação é independente da #262. Se a trilha paralela publicar antes, atualizar a baseline e reconferir versão e candidato na hora da publicação. Referências técnicas usadas incluem `gh` 2.105.0, a CLI e saídas Git observadas, a documentação REST do GitHub e as SPECs 135/136.

## Riscos e decisões para aprovação

- **Confiabilidade da prova de CI.** Usar o run e a tentativa corretos, confirmar o checkout e falhar de forma conservadora se a fonte sumir ou o workflow mudar. O piloto começa com o workflow atual da Fábrica.
- **Identidade de aprovação.** O registro transitório pode exigir nova confirmação explícita para um caso histórico. A convergência posterior usa o contrato normativo da #262 em mudança própria.
- **Compatibilidade e distribuição.** Introduzir uma CLI operada a partir do clone e uma extensão optativa de `ci-wait.sh`. O contrato local próprio permite evoluir o recibo sem acoplar o piloto a skills, runtime, inventário de distribuição da CLI ou ao gate.
- **Deriva e concorrência.** Comparar a base remota e as identidades novamente antes do recibo, com leitura pontual e confirmação humana antes da publicação. O recorte de versão é escolhido no momento próprio da implementação.

**Telas** nenhuma. **ADR novo** nenhum. **Passos de produção** nenhum.

**Fora do escopo** Push, criação ou edição de PR, incremento automático de versão, merge, publicação de evidências, automação ou gate, alteração de skills/workflows, execução de texto externo e julgamento de CAs, exceções ou aprovação. A decisão segue com o revisor e os portões humanos.

**Histórico e portão atual** Os ciclos automáticos de correção 1 e 2 permanecem consumidos. O candidato local `bb4ab7821053f1f72872b2f5825e8b9f620fae99` continua preservado e I7 segue aberto na implementação. Esta revisão publica somente o contrato de CA8/CA9 e aguarda aprovação humana de seu commit e blob. Depois disso, a adequação do candidato ainda depende de autorização humana excepcional. O CA10 conserva seu portão de autorização próprio. A #262 segue independente da #270.
