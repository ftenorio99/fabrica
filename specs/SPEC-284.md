# SPEC-284 — Corrigir o processo formal de revisão da Fábrica

**Issue** #284 · **PRD** F5, F6, F9 · **Classe** implementacao-complexa · **Interface** não
**Tamanho** quatro checkpoints integrados, 6–9 dias úteis estimados · **Status** rascunho
**Atualizada em** 2026-12-03 · **Baseline de formalização** `9aef6d81ae538a2eed80b216429d7431eb6817e8` (0.73.0)

## Contexto

O fluxo da SPEC-262 consegue registrar e revalidar tentativas de revisão, mas a entrada entregue ao julgador antecede o vínculo com a reserva, e a validação de evidências deixa de confrontar a modalidade de cada CA com a fonte normativa. Uma regressão sintética mostrou que um CA de comportamento, declarado como leitura sem evidência, chegou ao cálculo de `pronto_revisao: true` em sombra. A ENG-001 também reproduziu divergências de instrução e exemplo, insuficiência do pacote antes da inferência e dificuldade de distinguir falha de julgamento de falha de extração.

## Objetivo

Executar a revisão formal de modo que a prontidão seja verificada antes da reserva, cada tentativa seja atribuída à entrada efetivamente entregue e a decisão calculada exija um julgamento independente, evidências suficientes e persistência verificável.

## Comportamento esperado

```text
preparo → prontidão → reserva → entrada vinculada → lançamento → execução
   → extract → julgamento → complementação → validação → store → refresh → gate
```

### A — Contrato e responsabilidades das fases

Distribuir um exemplo canônico de saída bruta com `validade` e `gate` presentes e nulos. `conta_como_correcao` e `medicao` são nulos ou ausentes no bruto. Usar o esquema estrito de V1 e indicar a origem de `spec.aprovada`, dos campos de proveniência e da observação de árvore. A validação do bruto exige os campos sob responsabilidade do julgador e as sentinelas do contrato. O exemplo preenchido pela coordenação documenta outro ponto do fluxo.

Recusar aprovação com veredito incompatível. Achado aberto bloqueante ou importante, CA parcial ou não atendido e DoD não atendida sem exceção têm precedência de `corrigir`. Exigir o achado correspondente quando o CA for adiado injustificadamente. Usar `incompleta` para as pendências compatíveis com o contrato, quando inexiste motivo prioritário de correção. Registrar truncamento e término incerto pela evidência de execução. Uma falta de prontidão conhecida antes da chamada é diagnosticada antes da tentativa formal.

A coordenação valida os bytes extraídos e acrescenta validade, proveniência observada e medição ou contagem demonstrada, dentro de sua responsabilidade. A validação final confronta o bruto com o registro antes de persistir, incluindo CAs, evidências, achados, histórico, DoD e veredito. Preservar o bruto byte a byte sob a política vigente de custódia e confidencialidade. A projeção sanitizada do store só deriva de dados validados, conserva o hash do bruto e continua sujeita à política de publicação. O gate operacional é calculado depois da persistência e de um snapshot atual.

### B — Identidade e ciclo de vida

Fixar repo e ID, issue, série, worktree, PR quando existente, head, base de julgamento, árvore, spec aprovada, CAs, DoD, ambiente, contexto histórico e manifesto de evidências. Conferir o repo de origem, a branch e o head efetivo do PR quando ele existir. Ausência comprovada de PR pode constar da entrada de uma observação. Uma decisão operacional exige a identidade atual do PR. A aprovação da spec usa a fonte normativa da SPEC-262. Para spec completa, vincular blob, pedido e timeline. Para spec curta, usar ID e hash normativos comprováveis pelo contrato e diagnosticar fonte insuficiente. Recibos da SPEC-270 podem fornecer fatos com procedência comprovada e escopo explícito.

Depois da prontidão, a reserva dá a identidade à entrada prévia, com nonce, rodada, tentativa e hash canônico. Custodiar a referência da entrada e do manifesto sob a trava da série. Registrar a atribuição na chamada ou nos metadados nativos equivalentes e confrontá-la no leitor, junto da sessão, do momento do lançamento, da unicidade, da conclusão e da integridade. `execucao: null` é permitido na entrada pré-execução. Conferir novamente a identidade imediatamente antes do lançamento, observar a árvore após a chamada e recusar divergência.

Construir a entrada pós-execução a partir da entrada vinculada e da extração do leitor oficial. Confrontar o estado superior do extrato e a projeção de estado para a entrada, a sessão, o nonce, a tentativa e os hashes da entrada e do bruto. O refresh relê somente os fatos operacionais permitidos por D18 e D20, como CI, labels, pedidos, base observada e vigência da aprovação. Um fato relido fica rastreável como observação atual e não altera o contexto julgado.

Usar o diário e as travas existentes do store. A prova de vínculo, a integridade dos bytes e a autenticidade da fonte são propriedades distintas. Hashes locais detectam divergências dentro do modelo de custódia. Um processo com o mesmo UID e controle de todos os artefatos permanece fora da garantia de autenticidade.

### C — Prontidão e suficiência de evidências

O preflight confere identidade, modalidade normativa, disponibilidade, procedência e acesso permitido por runtime. O manifesto associa cada CA a uma observação já produzida ou a uma verificação específica que o julgador pode executar. Para uma verificação futura, confirmar acesso às entradas, ferramentas e ambiente, bem como a possibilidade de obter o resultado no escopo autorizado. O preparo verifica o caminho para a evidência. O julgador decide se as observações finais demonstram o critério. Uma lacuna essencial bloqueia a tentativa formal antes da reserva e indica o CA e a fonte que faltam.

Uma evidência de leitura precisa de referência concreta e de modalidade normativa compatível. A aprovação de CA de comportamento exige prova de comportamento ligada à asserção e ao head, com procedência confirmada. `comando`, `ci` e `usuario` usam seus próprios campos e regras de ambiente. Uma referência de CI só prova os casos que ela permite verificar, com o head e a execução correspondentes. Um único recibo pode cobrir vários CAs se demonstrar a asserção de cada um. A anotação de implementação pertence à prova do bug e é insuficiente como prova única de atendimento.

Manter o head de origem das evidências e aplicar I1–I11. Na rodada completa, usar o resultado anterior para continuidade dos achados e classificação histórica. Uma observação primária no mesmo head pode ser preparada com a procedência original se ainda verificável. Para prova de comportamento em outro head, exigir nova verificação no head final, inclusive em commit exclusivo de versão. A transferência com impacto verificável é possibilidade de evolução futura, sujeita a contrato próprio. A compatibilidade com registros antigos preserva sua leitura e decisão histórica. Autoridade de nova decisão exige o vínculo e a suficiência do fluxo vigente.

### D — Diagnóstico, recuperação e regressão

Emitir diagnósticos estáveis e sanitizados com etapa, campo ou CA, motivo, estado da reserva e próxima ação permitida. Indicar checagens dependentes de estrutura inválida como não realizadas. Preservar códigos de saída dos consumidores atuais e a redação aprovada para as projeções externas.

Retomar `reservada` com a mesma identidade. Para uma `lancada` com extração atribuída, guardar e fechar a tentativa mesmo se o julgamento for inválido. A conclusão sem bruto exige todas as condições de D43. Com fonte ausente, ambígua, ainda ativa ou sem custódia comprovada, preservar a pendência e indicar a recuperação aplicável ou a reconciliação humana. Estados `concluida`, `persistindo` e `persistida` retomam pelos artefatos custodiados. `fechada` é idempotente. `abandonada` conserva a numeração, o histórico e a ausência de autoridade. Os modos e a matriz de efeitos do núcleo seguem a SPEC-262.

Registrar entrada sem cache, criação de cache, leitura de cache, saída, total derivado, fonte, cobertura e custo informado. Registrar separadamente limites técnicos e cota do plano quando observável. Manter valor desconhecido como nulo e evitar dupla contagem entre contadores com semânticas diferentes. Cada teto declara a métrica, o escopo de medição e a capacidade do runtime de impô-lo ou apenas observá-lo. Uma medição incompleta mantém a cobertura explícita. A contagem de correções continua baseada no histórico e nos fatos Git.

## Telas

nenhuma (Interface: não)

## Critérios de aceite

| ID | Critério | Verificação |
|---|---|---|
| CA1 | O exemplo canônico passa em `julgador`. Omissão ou preenchimento indevido de campo da coordenação são recusados. A validação final recusa complementação que altere CA, evidência, achado, histórico, DoD ou veredito, ou apresente metadado de coordenação incompatível. O bruto custodiado conserva o hash dos bytes extraídos. | unitário e integração offline por fase, com uma mutação por campo |
| CA2 | O veredito segue a precedência normativa em casos de achado grave, CA parcial ou não atendido, CI pendente, DoD e adiamento injustificado. Chaves desconhecidas, duplicadas e versões inválidas são recusadas. | unitário com matriz de vereditos e casos de esquema |
| CA3 | A cadeia usa a mesma entrada vinculada em preparo, lançamento, extração e validação. A CLI recusa mudanças de repo, issue, série, PR, head, spec, modalidade normativa, pacote, arquivo efetivamente entregue, sessão, nonce, tentativa e hashes, além de estado de execução inconsistente. A entrada prévia admite `execucao: null` e a validação pós-execução exige a prova técnica aplicável. | integração offline com Git, cronologia, transcrições e API de fixture, incluindo mudança de head antes e depois do julgamento |
| CA4 | Tentativa inválida atribuída fecha uma vez e preserva continuidade. Interrupção em cada transição é retomável conforme o estado. D43 exige prova positiva. Artefato ausente ou ambíguo, journal adulterado, colisão concorrente e erro de persistência não promovem outro resultado. Reconciliação humana consome a tentativa e não restaura aprovação anterior. | integração offline com falhas injetadas, duplo envio e arquivo concorrente |
| CA5 | O preflight localiza lacunas por CA e bloqueia antes da reserva e da chamada formal. Uma verificação futura específica e permitida atende à prontidão quando o runtime pode realizá-la. Um pacote completo por disponibilidade não predetermina o julgamento. | integração offline com contadores de reservas e chamadas, verificações autorizadas e sem acesso, e modos do núcleo |
| CA6 | A regressão crítica percorre as interfaces do fluxo formal e impede que um CA manual declarado como leitura e sem evidência produza prontidão no gate. Também bloqueia leitura sem referência, comportamento ausente, prova do bug como prova única, CI de outro head e recibo agregado sem asserção por CA. O controle positivo usa evidência manual estruturada no head final. | integração offline com um caso negativo por variante, envelope histórico e controle positivo |
| CA7 | Leitores históricos preservam a decisão e as identidades registradas. Uma nova decisão exige a prova atual. I1–I11 continuam operantes e o head original é preservado. Evidência antiga de comportamento com delta exclusivo de versão não atende à rodada atual. | unitário e integração offline, com ambiente, DoD, sanitização, base, rebase e versão |
| CA8 | A regressão atravessa preparo, prontidão, reserva, execução sintética, extração, validações, store, refresh e gate. Cobre caminho válido, entrada inválida, alteração depois de preparar, revogação, extração incompleta e erro de persistência. Em sombra, o núcleo tem zero efeitos sobre labels e orçamento. Claude Code, OpenCode e Antigravity exercitam o mesmo padrão de prova nas fixtures, com diagnóstico de capacidade de cada leitor. Prova sintética nunca é certificação nativa ou permissão de ativar concordância. | integração offline, propriedades do gate e adaptadores com chamadas simuladas |
| CA9 | Os diagnósticos apontam etapa, campo ou CA, preservam o código de saída e excluem conteúdo bruto sensível. A medição distingue cada contador, fonte e cobertura, custo informado, limites e cota. O caso com total 72.173 e subtotal sem cache 10.112 demonstra a diferença quando um teto de 40.000 usa cada métrica. Um limite somente observável é descrito assim. | unitário com contadores ausentes, parciais e completos, zeros observáveis, cobertura e fontes divergentes |

Os testes de integração exercitam CLIs e custódia em fixtures locais. IDs estranhos, entrada inválida e duplo envio estão cobertos em CA3, CA4, CA5 e CA8. Login real e serviços externos não integram esses testes. Limites de artefato e consumo usam casos na fronteira e acima dela, sem acesso a serviço de inferência.

## Fora de escopo

- Revisão incremental, transferência de prova entre heads, mudança de modos, certificação nativa, Codex como revisor formal e nova infraestrutura de inferência, cobrança ou cota.
- Alterações na SPEC-275, no PR #283, na reserva de #275 e em outros artefatos históricos, pilotos e pareceres.
- Reformulação de Supervisor, isolamento, publicação assistida da SPEC-270 ou distribuição de OpenCode. A implementação só ajusta a integração e o inventário de recursos conforme necessário.
- Sessões reais de certificação, instalação global, merge, deploy ou publicação remota sem a autorização correspondente.

## Desenho técnico

| Checkpoint | Arquivos e responsabilidades |
|---|---|
| A | `scripts/review-result.py`, contrato e exemplo em `skills/revisar/review-result-v1*`, prompts `agents/revisor.md` e `agy-agents/revisor.md` e ADR 0024. Usar esquema estrito, regra comum de veredito e conferência do conteúdo julgado antes da persistência. |
| B | `scripts/review-input.py`, `scripts/review-execution.py`, store em `scripts/review-result.py` e `skills/revisar/coordenacao.md`. Reusar trava, custódia, histórico, D38/D40/D43 e refresh. Guardar vínculo como extensão aditiva para novas tentativas. |
| C | `skills/revisar/SKILL.md`, preflight em `review-input.py`, classificação e validação em `review-result.py`, e `skills/spec/template.md` caso a modalidade precise de representação explícita nas novas specs. Reusar os tipos de evidência e aproveitar fatos de CI verificados pelas interfaces existentes. |
| D | Diagnósticos de `review-input.py`, `review-execution.py` e `review-result.py`, suítes e fixtures de revisão, `docs/guias/review-result.md` e `docs/guias/revisar-pr.md`. Conferir `hooks/protect-main.sh`, consumidores de uso, adaptadores e `codex/resources.json`. Incrementar a versão em paridade nos manifestos Claude e Codex. |

**Interfaces** Review Input V1, Review Result V1, Review Execution, Review Store, Review Gate, classificação, projeção e diagnóstico de consumo. Preservar interfaces legadas e códigos de saída. A entrada vinculada e o registro de coordenação são extensões aditivas e verificadas no fluxo novo. A versão do plugin sobe em paridade na preparação final.

**Dados** Arquivos locais de manifesto e custódia, sob o modelo já usado pelo store. Preservar hashes, numeração, estados e registros históricos. Não migrar conteúdo antigo para criar prova nova.

**Decisões** Manter uma issue com quatro checkpoints internos, conforme o escopo integrado aprovado. Usar vínculo de conteúdo e as fronteiras existentes de custódia. Conservar prova de comportamento no head final. Usar leitores e dependências existentes. Conservar `sombra` e o bloqueio do executor Codex.

**Fontes** ADR 0024, ADR 0027, SPEC-134, SPEC-262, SPEC-270, contratos e fixtures do repositório. Nenhuma biblioteca nova.

**ADR** ajustar ADR 0024 no mesmo PR. Atualizar o manual e a tabela de estados se for alterado algum estado publicado ao usuário.

## Testes

1. **A / CA1–CA2.** Rodar `test-review-result.sh` e `test-revisor-agent.sh`, mais fixtures de fase e veredito.
2. **B / CA3–CA4.** Rodar `test-review-input.sh` e `test-review-execution.sh`. Conferir concorrência, retomadas e adulterações independentes.
3. **C / CA5–CA7.** Exercitar a prontidão por CA e o falso positivo até o gate em ambiente descartável. Rodar a classificação histórica com Git local.
4. **D / CA8–CA9.** Rodar `test-revisar-coordenacao.sh`, propriedades do gate, suites de hook, medição, distribuição e o conjunto unitário do CI. Registrar os checkpoints, preparar o candidato e encaminhá-lo para revisão independente posterior.

Usar fixtures determinísticas e serviços simulados. As suites de aceite e a avaliação que exigem inferência ficam fora desta execução. Capturar duração, alcance e consumo observável sem extrapolar para outros runtimes ou quotas.

## Passos de produção

nenhum

## Riscos e dúvidas

- A entrada julgada e a observação corrente podem divergir. O vínculo preserva o contexto e a validação recusa mudanças de identidade.
- A compatibilidade histórica pode mascarar uma lacuna do fluxo novo. Leitura, decisão histórica e autoridade da tentativa nova têm critérios próprios.
- Formatos nativos mudam fora do controle da Fábrica. Fixtures comprovam o comportamento dos leitores, e a capacidade indisponível gera pendência antes da reserva.
- Specs históricas com modalidade ambígua podem precisar de fonte normativa adicional para a revisão formal. O preflight aponta o CA.

## Histórico

- 2026-12-03. Consolida o escopo da ENG-001 e os ajustes de prontidão, cadeia de confiança, compatibilidade, métricas e paridade. Aguarda a aprovação normativa da versão publicada.
