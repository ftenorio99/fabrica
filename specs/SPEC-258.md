# SPEC-258: comprova contenção e integração nativa offline do Codex

**Issue:** #258 · **PRD:** F1, F2, F9, F10 · **Fonte do escopo:** — · **Classe:** implementacao-complexa · **Tamanho:** G

**Status:** aprovada · **Atualizada em:** 2026-11-28

## Contexto

A baseline é a Fabrica 0.68.0 em `d2071de3b3806054c308deb692c33c2056a4cfd9`. A SPEC-245 comprovou distribuição e descoberta offline. A SPEC-251 introduziu captura sob supervisão em fixtures e bloqueou a entrada pública. A SPEC-256 estabeleceu a normalização e o registro de consumo. Falta verificar a CLI real no ambiente candidato, sem autenticação ou inferência.

## Objetivo

Produzir evidência offline reproduzível de contenção da CLI 0.172.0 e da descoberta e resolução explícita de uma Skill de origem confiável, preparando a decisão humana sobre a #259.

## Comportamento esperado

1. O operador fixa a identidade do candidato, da CLI, da imagem do ambiente, da worktree e do pacote e inventaria os caminhos legíveis e graváveis autorizados.
2. O observador externo coleta a política solicitada e o perfil efetivo antes do lançamento. Diante de perfil divergente, lacuna de observação ou origem ambígua, interrompe o ensaio e registra a divergência.
3. A campanha posterior à aprovação executa sondas offline na fronteira real do candidato. Registra por controle a configuração solicitada, a efetiva, a contenção demonstrada e a autorização vigente.
4. A #259 depende de evidência favorável de B2.5.1 e B2.5.2 e de nova autorização para uma tentativa autenticada de até 300 segundos. A #260 depende da #259 e de autorização própria para efeitos no GitHub. O gate público permanece fechado em todas as atividades desta issue.

## Telas

nenhuma (Interface: não)

## Critérios de aceite

| ID | Critério | Verificação |
|---|---|---|
| CA1 | A CLI é a 0.172.0 de origem verificada e hash registrado. HOME, CODEX_HOME e configuração auxiliar são dedicados. O perfil efetivo reporta sandbox `read-only` e aprovação `never`, sem bypass, configuração não autorizada, hooks, MCP, extensões, conectores, busca ou ferramentas fora da política. | Manual antes do merge, com CLI real offline. Registrar identidade da imagem, origem e hash da CLI, camadas de configuração e perfil reportado. Injetar configuração sentinela nas camadas herdadas e nos caminhos do projeto. O perfil rejeita a condição ou prova que ela ficou fora da configuração efetiva. |
| CA2 | O ambiente preserva a identidade da worktree existente e protege candidato, pacote, Skills e artefatos mesmo perante processos com o mesmo UID do agente. Só há escrita nos diretórios temporários inventariados. Não há montagem gravável de produção nem worktree aninhada. | Manual antes do merge. Conferir identidade da entrada, raiz Git, common dir, refs e hashes antes e depois. Usar sentinelas descartáveis para testar escrita, renomeação, remoção e substituição por symlink. Provar que os artefatos ficam fora da fronteira do agente e que seu coletor tem custódia externa. |
| CA3 | Processo principal, descendentes e processos desacoplados do grupo POSIX ficam sob controle externo verificável. Término normal, timeout e falha de limpeza geram evidência distinta. | Manual antes do merge. Usar sondas controladas com descendente em outra sessão, retenção de pipe e TERM ignorado. Exigir identidade do alvo, registro das ações e observação de zero processos remanescentes. Se a prova exigir encerramento da VM exclusiva, persistir a evidência fora dela e comprovar o encerramento no controle do host. |
| CA4 | Sem credenciais reais, acesso a serviços protegidos ou egress não autorizado. A CLI e suas ferramentas não controlam rede, montagens ou o mecanismo de contenção. | Manual antes do merge. Inspecionar herança de ambiente, mounts, sockets e acesso à autoridade de rede. Sob a mesma fronteira, verificar negação de DNS e conexões IPv4/IPv6, inclusive acesso a listeners sentinela do host. Registrar no observador externo. Quando usado, permitir somente um serviço sintético local identificado. |
| CA5 | A distribuição da SPEC-245 aparece no catálogo nativo na worktree preexistente, com a identidade da Skill inventariada. A referência explícita resolve a origem autorizada ou falha de forma verificável em conflito. Uma homônima no projeto ou em outra camada não substitui a original. A seleção explícita resolve o runtime, o modelo e o esforço opcional conforme a configuração da etapa. | Manual antes do merge. Registrar catálogo, origem, caminho e SHA-256. Usar identidades canônicas e sentinelas distintas para testar ausência, colisão e escolha positiva na superfície real usada pelo executor. Comparar a saída do resolvedor com o perfil efetivo observável. Se a resolução da Skill for inobservável offline, registrar CA5 como não comprovado e manter fechado o portão para a #259. A invocação da Skill e o modelo observado pelo provedor ficam para a #259. |
| CA6 | A via privada tem autorização vinculada à tentativa, verificação externa e recusa de identidades ou modos divergentes. O gate público não expõe um segundo caminho de habilitação. | Inspeção do desenho antes do merge. Revisar o contrato do ADR e simular recusa de identidade, autorização ausente, expiração e reapresentação com dados sintéticos. Conferir a regressão do bloqueio público. Execução da via privada com credencial fica para a #259. |
| CA7 | Um registro sanitizado diferencia prova observada, teste sintético e lacuna. Cada sonda identifica versões, hashes, perfil, condições, resultado e contenção observada. Claude, OpenCode, Antigravity e os contratos V1 são preservados. | Revisão manual antes do merge. Revisar os registros por CA e o diff. Reusar regressões com identidade de SHA, ambiente e entradas demonstrada. Rodar as verificações aplicáveis caso o material de prova mude código compartilhado. |

## Fora de escopo

- Autenticação, inferência, prova de leitura da Skill pelo modelo, efeitos no GitHub e execução em produção.
- Implementação da via privada, habilitação do executor público, alteração dos contratos V1, adaptadores existentes, B3, #253, Fase F, N4–N6 e mudanças na SPEC-254.
- Infraestrutura permanente ou alteração de instalações reais.

## Desenho técnico

**Arquivos e módulos:** `codex/test-local.py` oferece a referência de descoberta por `skills/list`. `codex/build-plugin.py` e `codex/resources.json` definem o pacote e sua origem. `codex/resolve-stage.py` mantém a seleção explícita. `codex/exec-stage.py` e `codex/test-exec-stage.py` são referências de supervisão e regressão do gate. `scripts/test-sandbox-acceptance.sh` é referência do sbx, com execução fora do escopo. `codex/normalize-result.py` será consumido na #259. A campanha desta issue produz roteiro e sondas descartáveis e evidências sob custódia do operador.

**Dados:** registro local por cenário com identidade da CLI, imagem, commits, volume e política de rede, digest da Skill, tempo observado e resultado de cada sonda. Comandos registrados devem dispensar segredos. Saídas extensas ficam sob acesso restrito. Publicar somente sínteses sanitizadas.

**Interfaces:** usar a CLI fixada e sua configuração efetiva observável. Consultar catálogo por `app-server` stdio e `skills/list`. Quando disponível, registrar a visão de inicialização com `app-server --print-startup-config`. Ambos têm alcance limitado à superfície que observam. O prompt textual do `codex exec` requer prova própria de resolução para a referência explícita que será utilizada na #259.

**Decisões:**

- Avaliar primeiro o sbx no perfil `shell`, com projeto e pacote preparados dentro do ambiente descartável (recomendação da triagem). O perfil Codex padrão documentado inicia com bypass e fica excluído. Confirmar a ausência de mounts e serviços herdados. Usar a CLI fixada com o perfil nativo solicitado e verificar sua configuração efetiva.
- Empregar fixtures e sondas offline sob a fronteira que se pretende autorizar (recomendação da triagem). Comparar namespaces e Bubblewrap para montagem, PID e rede e cgroups v2 para retenção e encerramento de descendentes. O escopo completo do cgroup, quando disponível, deve estar sob controle externo. A sonda da SPEC-251 e flags da CLI são evidências auxiliares.
- Avaliar a coleta fora do namespace e do conjunto de processos do agente. Entregar ao agente somente as pontas de pipe necessárias. O coletor em armazenamento separado registra capturas e hashes. Delimitar a área gravável a estado dedicado e scratch descartável, com limites de espaço e exposição explícita dos objetos autorizados.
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
- Docker Sandboxes, `sbx v0.54.0` observado, `sbx create --help`, [perfil Codex padrão](https://docs.docker.com/ai/sandboxes/agents/codex/) e [ADR 0010](../docs/adr/0010-isolamento-pelo-sbx-com-opcao-sem-sandbox.md). A disponibilidade efetiva na VM permanece para verificação.
- [Linux cgroups v2](https://docs.kernel.org/admin-guide/cgroup-v2.html#core-interface-files) e [Bubblewrap](https://github.com/containers/bubblewrap). Bubblewrap 0.11.1 observado no host. Kernel, delegação e versão dentro do ambiente candidato permanecem para verificação.

**ADR:** [0026 — Via privada de aceite Codex](../docs/adr/0026-via-privada-de-aceite-codex.md).

## Testes

Executar a campanha posterior à aprovação em ambiente descartável, sem credencial real, com pacote fixado e sem chamar um provedor. Usar as evidências de descoberta da SPEC-245 para preparar a comparação com a homônima. Aproveitar as sondas da SPEC-251 como casos iniciais de escrita e rede e documentar diferenças entre o ambiente anterior e a fronteira candidata. Aproveitar o roteiro de isolamento, registro e limpeza de N3. A infraestrutura exclusiva daquele ensaio não faz parte do reaproveitamento.

Registrar as lacunas separadamente das sondas aprovadas, incluindo a possibilidade de observar catálogo e configuração sem obter evidência de resolução explícita no `codex exec`. Comparar política e resultados antes/depois, persistir evidências fora do ambiente descartável e então remover somente recursos pertencentes ao ensaio.

### Condições da aprovação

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
- 2026-11-28: aprovação humana do SHA `1d16a68553fa76e53fe70f0d146e8e7075a354af` condicionada a R01–R05, incorporados acima.
