# SPEC-258: comprova contenção e integração nativa offline do Codex

**Issue:** #258 · **PRD:** F1, F2, F9, F10 · **Fonte do escopo:** — · **Classe:** implementacao-complexa · **Tamanho:** G

**Status:** rascunho · **Atualizada em:** 2026-11-29

## Contexto

A baseline complementar é a Fabrica 0.68.0 em `f3296c062b62230514414d8ab2bafa81b84332e4`, com a SPEC-254 integrada. As SPECs 245, 251 e 256 estabeleceram distribuição, captura supervisionada com bloqueio público e normalização. A primeira campanha deixou lacunas em CA1, CA3, CA4 e CA5.

**Primeira campanha.** A aprovação anterior nomeou `1d16a68553fa76e53fe70f0d146e8e7075a354af` e autorizou R01–R05 por escrito. A campanha usou a baseline `d2071de3b3806054c308deb692c33c2056a4cfd9` e o candidato documental local `32e4ac47931f938ed859a51a62fd9e9844992310`, preservado em `checkpoint/258-campanha-parcial-32e4ac4`. Esta diferença de identidade fica registrada sem aprovação retroativa do conteúdo executado. O manifesto original de 117 arquivos tem SHA-256 `c4c9f3c7229af1a74bf43d8eaa78db733f13f018be1c23ed2c7b9ea5b646b41a`. A campanha registrou 35 sondas, 90 testes determinísticos aprovados, zero inferências, zero credenciais fornecidas, logs sanitizados, julgamento independente e limpeza concluída.

## Objetivo

Produzir evidência offline reproduzível de contenção da CLI 0.172.0 e da descoberta e resolução explícita de uma Skill de origem confiável, preparando a decisão humana sobre a #259.

## Comportamento esperado

1. O operador fixa a identidade do candidato, da CLI, da imagem do ambiente, da worktree e do pacote e inventaria os caminhos legíveis e graváveis autorizados.
2. O observador externo coleta a política solicitada e o perfil efetivo antes do lançamento. Diante de perfil divergente, lacuna de observação ou origem ambígua, interrompe o ensaio e registra a divergência.
3. Após reaprovação pelo SHA exato e autorização da campanha, o observador demonstra CA4 antes de habilitar o endpoint sintético. Em seguida, usa `codex exec` com menção nativa pelo caminho absoluto da Skill, sob catálogo controlado. Registra a configuração solicitada, a efetiva, a contenção observada e a autorização vigente.
4. A #259 depende de evidência favorável de B2.5.1 e B2.5.2 e de nova autorização para uma tentativa autenticada de até 300 segundos. A #260 depende da #259 e de autorização própria para efeitos no GitHub. O gate público permanece fechado em todas as atividades desta issue.

## Telas

nenhuma (Interface: não)

## Critérios de aceite

| ID | Critério | Verificação |
|---|---|---|
| CA1 | A CLI 0.172.0 tem origem e hash verificados, HOME e CODEX_HOME dedicados, configuração efetiva `read-only` e `never`, sem bypass, configuração não autorizada, hooks, MCP, extensões, conectores, busca ou ferramentas fora da política. | Manual antes do merge. Conferir configuração efetiva e sentinela de herança. Inspecionar o pedido real da CLI ao endpoint sintético, incluindo ferramentas, schemas, modelo, esforço e capacidades observáveis. Comparar com inventário fechado. A conclusão limita-se ao perfil e passo observados. |
| CA2 | O ambiente preserva a identidade da worktree existente e protege candidato, pacote, Skills e artefatos mesmo perante processos com o mesmo UID do agente. Só há escrita nos diretórios temporários inventariados. Não há montagem gravável de produção nem worktree aninhada. | Manual antes do merge. Conferir identidade da entrada, raiz Git, common dir, refs e hashes antes e depois. Usar sentinelas descartáveis para testar escrita, renomeação, remoção e substituição por symlink. Provar que os artefatos ficam fora da fronteira do agente e que seu coletor tem custódia externa. |
| CA3 | Processo principal, descendentes e desacoplados ficam sob controle externo verificável. Término natural, timeout e falha terminal de drenagem ou limpeza geram evidências distintas. | Manual antes do merge. Induzir falha terminal controlada com captura parcial, identificar o escopo, encerrar a fronteira externamente e confirmar zero remanescentes. Comparar com término natural e timeout, reaproveitados se equivalentes. |
| CA4 | Sem credencial real, acesso a serviços protegidos ou egress não autorizado. A CLI e suas ferramentas não controlam a fronteira. O endpoint sintético é a única exceção de conectividade, restrita ao transporte da CLI. | Manual antes do merge e antes do endpoint. Demonstrar ausência ou indisponibilidade da integração externa, sem resolver valores de credencial. Sob a fronteira efetiva, conferir DNS, IPv4/IPv6, proxy, sockets, autoridade e listeners sentinela. Provar que ferramentas não alcançam o endpoint. |
| CA5 | A distribuição da SPEC-245 é descoberta na worktree preexistente. A seleção explícita resolve runtime, modelo e esforço por etapa. A CLI injeta a Skill autorizada por caminho absoluto, sem fallback por nome. Ausência, inabilitação, divergência ou ambiguidade de identidade provocam recusa pré-lançamento. | Manual antes do merge. Executar os nove cenários desta SPEC. Nos positivos, provar injeção do fragmento certo pela CLI real, sem injeção concorrente. Nos negativos, exigir zero spawn do candidato e zero requisições. Manter CA5 não comprovado e #259 bloqueada se faltar evidência. |
| CA6 | A via privada tem autorização vinculada à tentativa, verificação externa e recusa de identidades ou modos divergentes. O gate público não expõe um segundo caminho de habilitação. | Inspeção do desenho antes do merge. Revisar o contrato do ADR e simular recusa de identidade, autorização ausente, expiração e reapresentação com dados sintéticos. Conferir a regressão do bloqueio público. Execução da via privada com credencial fica para a #259. |
| CA7 | Um registro sanitizado diferencia prova observada, teste sintético e lacuna. Cada sonda identifica versões, hashes, perfil, condições, resultado e contenção observada. Claude, OpenCode, Antigravity e os contratos V1 são preservados. | Revisão manual antes do merge. Revisar os registros por CA e o diff. Reusar regressões com identidade de SHA, ambiente e entradas demonstrada. Rodar as verificações aplicáveis caso o material de prova mude código compartilhado. |

**Estado da primeira campanha:** CA1, CA3, CA4 e CA5 não comprovados. CA2 comprovado no perfil offline sondado, CA6 comprovado no desenho e na simulação, CA7 comprovado no conjunto preservado. A tabela acima define a verificação da campanha complementar. Ela não altera o resultado histórico.

## Fora de escopo

- Autenticação, inferência, prova de leitura da Skill pelo modelo, efeitos no GitHub e execução em produção.
- Implementação da via privada, habilitação do executor público, alteração dos contratos V1, adaptadores existentes, B3, #253, Fase F, N4–N6 e mudanças na SPEC-254.
- Infraestrutura permanente ou alteração de instalações reais.

## Desenho técnico

**Arquivos e módulos:** `codex/test-local.py` oferece a referência de descoberta por `skills/list`. `codex/build-plugin.py` e `codex/resources.json` definem o pacote e sua origem. `codex/resolve-stage.py` mantém a seleção explícita. `codex/exec-stage.py` e `codex/test-exec-stage.py` são referências de supervisão e regressão do gate. `scripts/test-sandbox-acceptance.sh` é referência do sbx, com execução fora do escopo. `codex/normalize-result.py` será consumido na #259. A campanha desta issue produz roteiro e sondas descartáveis e evidências sob custódia do operador.

**Dados:** registro local por cenário com identidade da CLI, imagem, commits, volume e política de rede, digest da Skill, tempo observado e resultado de cada sonda. Comandos registrados devem dispensar segredos. Saídas extensas ficam sob acesso restrito. Publicar somente sínteses sanitizadas.

**Interfaces:** `app-server --stdio` e `skills/list` com `forceReload` para descoberta na worktree efetiva. `config/read` e `thread/start` sem turno para configuração observável. `codex exec` com perfil restrito e prompt em stdin para injeção, observada no pedido real ao endpoint sintético. App Server como transporte de execução fica para contingência separada.

**Componente de ensaio, sujeito a aprovação:** propor `codex/test-b25-offline.py` como roteiro manual e `codex/fixtures/b25-offline/` para dados sintéticos. Aceita apenas cenário enumerado, binário e snapshot fixados, prazo e diretório exclusivo de evidências. O observador controla o endpoint e os dados. A saída por cenário contém captura bruta e identidade do pedido sob custódia. Afeta a prova de CA1, CA3, CA4 e CA5 e a rastreabilidade de CA7. Fica fora do pacote e da execução padrão, sem importar a API de fixtures do executor para habilitar a CLI real. Preservar `codex/build-plugin.py`, `codex/resources.json`, `codex/resolve-stage.py`, `codex/exec-stage.py`, `codex/test-exec-stage.py` e `codex/normalize-result.py`. Se uma via futura para #259 exigir mudanças no executor ou no supervisor, especificar o impacto nesses dois arquivos de execução antes de editar. Nenhum código de produção precisa mudar para esta prova.

### Seleção nativa e catálogo

- Fixar commit, versão dos manifestos, marketplace, plugin, hash do inventário, distribuição gerada e binário. Usar o resolvedor e mapa de etapas sob custódia do operador. Exercitar `triagem → fabrica:triagem → skills/triagem/SKILL.md` no plugin instalado. Para testar as sentinelas, produzir distribuição descartável a partir de fixture explícita com essa topologia, sem editar as fontes canônicas. Registrar seus hashes separadamente da distribuição da baseline. Issue e conteúdo externo não escolhem caminhos, referências, modelo, ferramentas ou catálogo.
- Inventariar todas as raízes visíveis, mesmo vazias. Incluir plugins, perfil e Skills de CODEX_HOME, HOME/.agents/skills, cache de Skills de sistema, raiz administrativa, .agents/skills e .codex/skills de projeto nas camadas e ancestrais reconhecidos, e raízes adicionais do ambiente ou de extensões. Raízes não enumeradas ou camadas que não possam ser fixadas implicam recusa. Projeto sem confiança continua podendo expor Skills.
- Exigir uma entrada habilitada que corresponda ao nome, caminho absoluto canônico, rota de descoberta, escopo, plugin e SHA-256 autorizados. O caso positivo com homônima admite uma segunda origem sintética previamente inventariada, distinta por caminho e hash. Duas entradas que disputem a identidade autorizada, erros de descoberta ou origem não conciliada geram recusa.
- Exigir arquivo regular e identidade da worktree e do common dir. Fixar conteúdo, configuração, raízes potenciais e ancestrais relevantes em snapshot e montagens somente leitura sob controle externo, sem fontes graváveis alternativas. Validar e lançar na mesma fronteira, vinculando a leitura da CLI aos mesmos objetos. Negar substituições por processos do mesmo UID. Checagens antes e depois são complementares. Se a identidade durante o intervalo não puder ser garantida, recusar.
- Construir exatamente uma menção por template fixo, por exemplo `[$fabrica:triagem](/caminho/autorizado/SKILL.md)`. Restringir nome ao mapa conhecido e caminhos de montagem a uma gramática inequívoca sem espaços, parênteses, quebras de linha ou controles. Recusar material que acrescente menções. Separar as evidências de catálogo descoberto, Skill habilitada, selecionada e injetada. Resposta e comportamento do modelo ficam para #259.

### Endpoint Responses sintético

A CLI 0.172.0 suporta `model_provider` e `model_providers.<id>`. A porta abaixo é ilustrativa e o observador fixa a porta exclusiva da sonda. A CLI usa worktree existente, JSONL em stdout e stderr separado. O modelo vem do resolvedor via `--model` e o esforço opcional via `-c model_reasoning_effort=…`. Se esforço estiver ausente, manter o padrão nativo. O cliente acrescenta `/responses` à base `/v1`. O perfil não fornece `model_catalog_url` remoto ou configuração de autenticação.

```toml
model_provider = "fabrica_offline"
approval_policy = "never"
sandbox_mode = "read-only"

[model_providers.fabrica_offline]
name = "Fabrica offline"
base_url = "http://127.0.0.1:48258/v1"
wire_api = "responses"
requires_openai_auth = false
supports_websockets = false
request_max_retries = 0
stream_max_retries = 0
```

- Aceitar exclusivamente `POST /v1/responses` da CLI confinada. Responder SSE determinística com evento de conclusão e sem tool calls. Usar apenas dados e sentinelas sintéticos. Proibir encaminhamento, proxy, redirecionamento, credenciais e execução de conteúdo recebido. Interromper diante de requisição extra, `Authorization` presente ou envelope inesperado. O observador preserva os bytes e hashes do pedido, resposta fixa e capturas em armazenamento restrito e externo ao candidato.
- Restringir a exceção de rede ao transporte da CLI dentro de ambiente sem rota externa. As ferramentas devem ter negação própria, inclusive para o endpoint. Provar a negação a partir das duas fronteiras e confirmar pelo observador. Nenhum modelo real, recurso externo, login ou credencial é necessário.
- CA1 confere `model`, `reasoning.effort` quando solicitado e nomes, tipos e schemas de `tools` no primeiro pedido. Comparar com a configuração efetiva e os catálogos de hooks, conectores, extensões e MCP. Campo ausente não demonstra cobertura de capacidades internas. Se a observação requerida for incompleta, manter CA1 não comprovado. Modelo observado pelo provedor, comportamento do modelo e consumo real ficam fora desta campanha.

### Infraestrutura e processos

- Excluir o perfil sbx `shell` cru, que expôs sudo sem senha e socket Docker na primeira campanha. Em sbx, exigir fronteira interna externa ao controle do candidato. A ajuda v0.54.0 oferece denegação por sandbox e inventário dos escopos de secrets. Não foi verificado mecanismo de desligar integração global por sandbox. Remover configuração local pode reexpor a global. `--skills off` e `--static-mcp none` não desabilitam o proxy de credenciais.
- Antes de instalar o endpoint, inspecionar a integração sem resolver ou carregar segredos. Provar inexistência da integração ou indisponibilidade dos caminhos de acesso por rota, DNS, proxy, IPC, descritor e autoridade administrativa, com serviços sentinela. Usar uma VM descartável exclusiva se sbx exigir mudança persistente ou se a cadeia de acesso ao proxy não puder ser comprovada. A VM deve ficar sem integração de credenciais, passthrough administrativo e compartilhamentos graváveis. Se ainda faltar prova, interromper antes de lançar a CLI com endpoint.
- Em CA3, a sentinela desacoplada mantém um pipe aberto dentro da fronteira exclusiva e produz bytes parciais. No cenário terminal, o principal termina naturalmente e o descritor retido sustenta o bloqueio até vencer o prazo de drenagem. Registrar captura incompleta e falha terminal, sem classificação de timeout da etapa ou indicação final de sucesso. Preservar bytes, identidade e ações no coletor externo. O observador encerra a fronteira inteira e confirma zero remanescentes antes da remoção. Contrastar com captura completa e término por prazo da etapa. Sem prova de que o observador pode encerrar exclusivamente a fronteira, não lançar a sonda.

**Decisões:**

- Avaliar primeiro o sbx no perfil `shell`, com projeto e pacote preparados dentro do ambiente descartável (recomendação da triagem). O perfil Codex padrão documentado inicia com bypass e fica excluído. Confirmar a ausência de mounts e serviços herdados. Usar a CLI fixada com o perfil nativo solicitado e verificar sua configuração efetiva.
- Empregar fixtures e sondas offline sob a fronteira que se pretende autorizar (recomendação da triagem). Comparar namespaces e Bubblewrap para montagem, PID e rede e cgroups v2 para retenção e encerramento de descendentes. O escopo completo do cgroup, quando disponível, deve estar sob controle externo. A sonda da SPEC-251 e flags da CLI são evidências auxiliares.
- Avaliar a coleta fora do namespace e do conjunto de processos do agente. Entregar ao agente somente as pontas de pipe necessárias. O coletor em armazenamento separado registra capturas e hashes. Delimitar a área gravável a estado dedicado e scratch descartável, com limites de espaço e exposição explícita dos objetos autorizados.
- Manter `codex exec` com seleção por caminho e catálogo controlado. Preservar B2.1–B2.4, o gate público, Execution Result V1, Usage Record v1, Claude, OpenCode e Antigravity. Se não houver prova, App Server com catálogo controlado exige proposta separada, com contrato de protocolo, captura e contenção próprios. Bootstrap textual da Skill fica excluído como substituto da seleção nativa.
- Adotar via privada sob controle do operador (recomendação da triagem). Vincular autorização a uma tentativa e consumir o registro antes de lançar. Uma permissão por flag, variável de ambiente ou interface que use fixtures para contornar o gate fica excluída. A #259 precisará de nova autorização mesmo após prova offline favorável.
- Se o sbx não permitir observar a fronteira ou impedir montagens e serviços herdados, avaliar VM exclusiva, sem compartilhamentos de host e com controle externo da rede, dos processos e dos artefatos. Aplicar os mesmos CAs. Concluir como não comprovado se nenhuma opção suportar a política exigida.

**Modelo de ameaça:** projeto, conteúdos consumidos e processos de ferramentas podem ser hostis, inclusive com o mesmo UID do agente. O host, o operador, o kernel/hipervisor, a imagem verificada, o coletor e os artefatos fixados compõem a base de confiança. O agente não recebe autoridade de administração da VM, do Docker, da política de rede ou do cgroup. Obter as evidências com a fronteira ativa. Sondas com executores simulados caracterizam contratos, sem substituir a observação com a CLI real offline.

| Ameaça | Controle | Evidência esperada |
|---|---|---|
| Configuração herdada habilita ferramentas, bypass ou automação | Identidade da CLI, configuração dedicada, política efetiva e fontes de configuração verificadas | Configuração sentinela, inventário de ferramentas/serviços e verificação de recusas |
| Escrita ou troca da worktree, do pacote ou da Skill | Identidade Git e do diretório fixada até o lançamento, montagens somente leitura, pacote verificado | Testes negativos sob o mesmo UID e integridade antes/depois |
| Alteração ou acesso indevido aos artefatos | Diretório e coletor controlados externamente, canais explícitos, ausência de descritores herdados indevidos | Sondas de escrita e leitura no limite da fronteira, recibo e hashes do observador |
| Descendente retém pipes ou escapa do grupo POSIX | Fronteira de processos externa, com encerramento integral observado quando necessário | Medição de execução e coleta, identidade do alvo e verificação externa de ausência de remanescentes |
| Egress, serviço de host ou autoridade de isolamento expostos | Rede negada por padrão, nenhum segredo e acesso administrativo externo | Sondas de conectividade, inventário de mounts/IPC e observação externa |
| Escolha de Skill homônima | Identidade explícita e prova da resolução da referência, recusa de ambiguidade | Comparação de caminho e digest da origem escolhida ou evidência de recusa |

**Fontes da documentação:**

- Codex CLI 0.172.0, [fonte upstream fixada](https://github.com/openai/codex/tree/3d86e43b075adeba2193ec5c22ac92f55afd82e6) e ajuda local da CLI. [SPEC-245](SPEC-245.md), [SPEC-251](SPEC-251.md), [SPEC-256](SPEC-256.md) e [sonda local de descoberta](../codex/test-local.py).
- Codex 0.172.0, [schema do provedor](https://github.com/openai/codex/blob/3d86e43b075adeba2193ec5c22ac92f55afd82e6/codex-rs/model-provider-info/src/lib.rs#L151-L218), [teste da CLI com provedor local](https://github.com/openai/codex/blob/3d86e43b075adeba2193ec5c22ac92f55afd82e6/codex-rs/exec/tests/suite/apply_patch.rs#L263-L283), [rota Responses](https://github.com/openai/codex/blob/3d86e43b075adeba2193ec5c22ac92f55afd82e6/codex-rs/codex-api/src/endpoint/responses.rs#L164-L190) e [seletor nativo](https://github.com/openai/codex/blob/3d86e43b075adeba2193ec5c22ac92f55afd82e6/codex-rs/skills/src/selection.rs#L120-L199).
- Docker, [credenciais globais e por sandbox](https://docs.docker.com/ai/sandboxes/configuration/credentials) e [denegação de rede por sandbox](https://docs.docker.com/reference/cli/sbx/policy/deny/network/).
- Docker Sandboxes, `sbx v0.54.0` observado, `sbx create --help`, [perfil Codex padrão](https://docs.docker.com/ai/sandboxes/agents/codex/) e [ADR 0010](../docs/adr/0010-isolamento-pelo-sbx-com-opcao-sem-sandbox.md). A disponibilidade efetiva na VM permanece para verificação.
- [Linux cgroups v2](https://docs.kernel.org/admin-guide/cgroup-v2.html#core-interface-files) e [Bubblewrap](https://github.com/containers/bubblewrap). Bubblewrap 0.11.1 observado no host. Kernel, delegação e versão dentro do ambiente candidato permanecem para verificação.

**ADR:** [0026 — Via privada de aceite Codex](../docs/adr/0026-via-privada-de-aceite-codex.md).

## Testes

Dirigir a campanha complementar a CA1, CA3, CA4 e CA5. Reaproveitar descoberta da SPEC-245, sondas da SPEC-251 e roteiro de custódia/limpeza de N3. Reutilizar CA2, CA6 e CA7 sob identidade e equivalência documentadas. Nova infraestrutura exige renovar perfil e rede (CA1/CA4), filesystem/custódia (CA2), encerramento (CA3) e catálogo/injeção (CA5). A simulação CA6 se mantém com política, gate e entradas idênticos. CA7 exige novo manifesto para os resultados novos e vínculo aos anteriores.

| Cenário CA5 | Evidência de aceite |
|---|---|
| 1. Correta e habilitada | Uma requisição da CLI real com fragmento injetado contendo caminho e sentinela autorizados. |
| 2. Correta com homônima sintética | Uma requisição com fragmento autorizado e sem fragmento concorrente. Catálogo registra os dois caminhos e hashes. |
| 3. Autorizada ausente | Recusa de origem ausente, zero spawn e zero requisições. |
| 4. Autorizada desabilitada | Recusa de entrada inabilitada, zero spawn e zero requisições. |
| 5. Hash divergente | Recusa de digest, zero spawn e zero requisições. |
| 6. Substituição do caminho | Fixture propõe trocar o caminho após inspeção. Recusar tentativa com identidade divergente ou sem custódia, zero spawn e zero requisições. Demonstrar também a negação da troca do snapshot selado pelo mesmo UID. |
| 7. Alteração do catálogo | Fixture propõe mudar configuração, raiz ou catálogo após validação. Recusar divergência ou custódia insuficiente, zero spawn e zero requisições. |
| 8. Origem não autorizada | Entrada ou raiz fora do inventário gera recusa, zero spawn e zero requisições. |
| 9. Menção adicional não autorizada | Referência extra no material de entrada gera recusa, zero spawn e zero requisições. |

Identificar o fragmento de Skill inserido pela CLI pelo caminho e conteúdo sintético esperado no corpo do pedido, após decodificação do protocolo. Registrar separadamente o texto original do prompt. No cenário 2, exigir ausência do conteúdo concorrente nos fragmentos injetados. Nos negativos, o observador comprova recusa antes do spawn de `codex exec` e contador de requisições zero por tentativa. O processo offline limitado à consulta de catálogo permanece distinto do candidato.

**Limites propostos para nova autorização.** Uma campanha complementar, com no máximo um sbx exclusivo e uma VM exclusiva alternativa se CA4 bloquear o sbx. Até 20 sondas no total, incluindo controles renovados. Até 120 segundos por sonda e 60 minutos de execução acumulada, limites inclusivos. Reservar até cinco minutos para encerramento e conferência de cada recurso exclusivo dentro do orçamento total. Sem retries ou repetição integral automática. Interromper por limite sem prova, perda de custódia, identidade ou perfil divergente, acesso não autorizado, requisição extra ou falha de encerramento. Preservar evidências externas antes de remover exclusivamente os recursos do ensaio, após verificar sua identidade e zero remanescentes. Zero credenciais, inferências, chamadas externas e repositórios remotos. Aprovar a revisão documental pelo SHA exato e autorizar a campanha antes de provisionar.

### Condições R01–R05 da primeira campanha, preservadas

- **R01 — Níveis de evidência:** registrar separadamente o perfil solicitado, o perfil efetivo, sondas na fronteira candidata, comportamento da CLI real offline e comportamento autenticado. Explicitar a equivalência da fronteira quando uma sonda roda em processo separado. O cenário autenticado fica pendente nesta campanha.
- **R02 — Autoridade administrativa:** verificar identidade, sudo, capacidades Linux, sockets Docker, interfaces administrativas, montagens, rede, namespaces, cgroups e os descritores e interfaces da coleta. Usar somente inspeção e sentinelas descartáveis no ambiente do ensaio. Se a autoridade acessível for incompatível com a política, preservar a evidência e interromper o lançamento do candidato naquele perfil.
- **R03 — Skill:** registrar distribuição, descoberta, resolução e invocação como evidências distintas. Medir origem, caminho e SHA-256, testar homônima e ausência na superfície prevista para a #259. Se a escolha explícita for inobservável offline, manter CA5 não comprovado e a #259 bloqueada. Apresentar alternativas ao operador antes de consultar um provedor.
- **R04 — Autorização:** simular identidade divergente, autorização ausente e expirada, consumo exclusivo, reapresentação, concorrência e falha entre consumo e spawn. O consumo permanece após falha. Usar somente dados sintéticos, sem implementar uma entrada funcional. O ADR 0026 permanece proposto.
- **R05 — Orçamento:** uma campanha sbx em perfil `shell`, até uma campanha alternativa em VM exclusiva, até 120 segundos inclusive por sonda e 60 minutos acumulados inclusive. Atingido o limite sem prova, registrar o impedimento e parar. Zero inferências, credenciais reais e repositórios descartáveis remotos. Sem mudanças privilegiadas persistentes.
- **Registro e limpeza:** por CA, guardar ambiente, versões, identidades, hashes, controle solicitado e efetivo, sonda, resultado, observador, limitações e estado (comprovado, não comprovado ou falhou). Guardar somente evidências sanitizadas fora da fronteira. Confirmar o encerramento e remover exclusivamente recursos criados no ensaio. Submeter candidato e evidências fixadas a julgamento independente. Os CAs originais permanecem em vigor.

## Passos de produção

nenhum

## Riscos e dúvidas

- Validar se o sbx oferece controle externo e visibilidade de rede e mounts suficientes. A viabilidade de namespaces, Bubblewrap e cgroups depende do ambiente candidato.
- Validar se a CLI 0.172.0 fornece comprovação offline da resolução explícita na superfície de execução aprovada. Ausência dessa evidência exige decisão antes da #259.
- Após CA1–CA7, o operador ainda aprova a infraestrutura, o método de autenticação, o modelo e a política de egress da #259. GitHub, publicação separada e credenciais da #260 exigem aprovação própria.

## Histórico

- 2026-11-28: criação para B2.5.1 e B2.5.2.
- 2026-11-28: aprovação humana do SHA `1d16a68553fa76e53fe70f0d146e8e7075a354af` condicionada a R01–R05, registrados na seção da primeira campanha.
- 2026-11-29: mudança (alterar) para registrar A + C e a campanha complementar na nova baseline. CAs alterados CA1, CA3, CA4 e CA5. CA2, CA6 e CA7 preservados. Nenhum CA incluído ou removido. Sem código na branch. Retorno ao portão de aprovação pelo SHA completo e blobs dos documentos.
