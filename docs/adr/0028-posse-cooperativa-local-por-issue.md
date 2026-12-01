# ADR 0028: Posse cooperativa local por issue

**Status:** proposto · **Data:** 2026-11-30 · **Origem:** issue #273

## Contexto

O [ADR 0014](0014-uma-worktree-por-issue.md) separa worktrees por issue e permite que as etapas de uma mesma issue reaproveitem o checkout. Quando mais de um participante usa esse checkout, é necessário distinguir autorização cooperativa, conteúdo da worktree e autorização para efeitos remotos. A D1.1 prova o contrato local e divide sua validação em duas entregas. [SPEC-273](../../specs/SPEC-273.md)

## Decisão

Derivar uma única autoridade do diretório comum canônico do Git e consumir a autorização de inicialização sem substituir uma ativação existente. Nessa autoridade, representar a posse por issue, com persistência transacional em SQLite e geração nova a cada aquisição ou transferência. A expiração no mesmo boot retira a autorização de escrita e mantém a reserva para uma eventual transferência após reconciliação. Registro ou referência temporal indeterminados impedem mutações.

## Alternativas consideradas

| Alternativa | Limitação |
|---|---|
| Raiz de estado escolhida a cada chamada | Permite que bases independentes concedam posse para a mesma issue no mesmo diretório comum. |
| Aquisição após expiração ou fim do processo | Permite trocar de escritor antes de reconciliar a geração e o trabalho local. |
| Arquivo de estado com trava exclusiva | Exige um protocolo próprio de gravação, validação e retomada para as mesmas garantias. |
| Coordenador obrigatório para todas as escritas | Altera a arquitetura dos fluxos nativos e excede a prova local. |

## Consequências

- A entrega A prova o protocolo em fixtures descartáveis. A entrega B exercita o mesmo contrato sob falhas de persistência e relógio, além da continuidade experimental.
- A implementação é interna e opt-in. A decisão sobre uso operacional, contenção técnica ou efeitos remotos fica em um portão posterior.
- Quando a confirmação transacional faltar, o helper encerra a operação e permite consulta independente. O chamador cooperativo suspende suas mutações até reconciliar o resultado.
- Os pontos de entrada nativos e a worktree definida pelo ADR 0014 continuam sendo o ponto de operação de cada etapa. O contrato de posse só arbitra participantes que o consultam e o respeitam.
