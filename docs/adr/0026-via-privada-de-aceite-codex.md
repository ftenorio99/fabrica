# ADR 0026: via privada de aceite Codex sob controle do operador

**Status:** proposto · **Data:** 2026-11-28 · **Origem:** issue #258

## Contexto

O [ADR 0023](0023-observacao-do-executor-codex.md) separa observação factual da interpretação e mantém o executor público bloqueado. O [ADR 0025](0025-uso-codex-em-registro-complementar.md) preserva o consumo como registro derivado. As issues #259 e #260 precisam de autorização para tentativas de alcance diferente e compartilham requisitos de custódia, isolamento e limites.

## Decisão

Propor um controlador privado e efêmero, executado pelo operador fora da fronteira do agente. O controlador recebe um registro de autorização de uso único, com identificador da tentativa, validade, escopo, identidade da imagem, CLI, pacote e Skill, identidade da worktree, perfil de ferramentas e rede, prazo e destino das evidências. Para execução autenticada, o registro fixa também modelo e modalidade de credencial, por referência e sem guardar o segredo.

O controlador verifica as pré-condições no ponto de lançamento, guarda a autorização fora do alcance do agente e a consome de forma exclusiva antes do spawn. Identidade divergente, autorização já consumida, falha de supervisão ou ausência de prova de contenção encerram o procedimento. Uma nova autorização é necessária para nova tentativa. Na #260, a publicação no GitHub será tarefa separada, com escopo próprio e releitura independente.

A identidade da Skill no registro inclui distribuição, catálogo controlado, origem de descoberta, caminho absoluto e digest integral. A proposta usa `codex exec` com menção por caminho construído pelo operador. O snapshot mantém as identidades verificadas disponíveis somente para leitura até o uso pela CLI. Ausência, desabilitação, divergência ou ambiguidade impede o lançamento, sem fallback por nome ou pelo corpo da Skill no prompt. A campanha offline comprova a injeção com um endpoint sintético restrito. Essa campanha não implementa a via privada e não autoriza inferência.

## Alternativas consideradas

| Alternativa | Limitação |
|---|---|
| Flag, variável ou entrada pública alternativa | Transfere a decisão para uma superfície que o agente ou um chamador comum pode acionar. |
| Reutilização da via de fixtures para inferência | Fixtures testam contratos. Não fornecem a fronteira de confiança exigida para credenciais e contenção real. |
| App Server como transporte de execução | Contingência se a CLI não comprovar a seleção e a injeção. Exige nova escolha humana e prova do protocolo e da contenção. |
| Serviço permanente de autorizações | Adiciona infraestrutura e credenciais de longa duração a um aceite de tentativa única. |

## Consequências

- O bloqueio público permanece em vigor. A #258 define e avalia a fronteira offline. A #259 exige nova autorização, prova de contenção e um perfil autenticado específico.
- Configuração solicitada, configuração efetiva, contenção observada e autorização operacional são evidências independentes.
- A região de confiança inclui o operador, o componente externo de supervisão, o ambiente verificado e a custódia de resultados. O registro acompanha os contratos da SPEC-251 e SPEC-256 sem alterá-los.
- Se a contenção ou a resolução da Skill não puder ser comprovada para a configuração proposta, a execução autenticada permanece pendente de decisão humana.
