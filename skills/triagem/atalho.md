# Atalho da triagem (Spec curta)

Leia este arquivo somente quando a issue atender às condições iniciais do atalho ([ADR 0004](../../docs/adr/0004-atalho-da-triagem-com-spec-curta.md)).

## Critérios de elegibilidade
A issue cabe no atalho somente quando atende a **todas** estas condições (reavalie em cada rodada de triagem):
- tamanho `P`;
- classe `implementacao-simples` ou `documentacao`;
- nenhuma lacuna (passo 3). As recomendações levadas para a spec não contam como lacuna;
- nenhum arquivo sensível entre os arquivos prováveis (autenticação, pagamentos, migrações de banco, `.github/`);
- não é `Interface: sim`, mesmo num projeto com `docs/design.md`: a descrição das telas é parte da spec completa, e a spec curta não tem lugar para ela ([ADR 0020](../../docs/adr/0020-screenshots-das-telas-numa-branch-orfa.md)). Nesse caso, escreva `**Atalho:** não — issue com interface precisa da descrição das telas na spec completa`.

## Modelo de `### Spec curta`
Com `**Atalho:** sim`, acrescente ao fim do comentário de triagem a spec curta, que é a spec da issue até ela ganhar um comentário de spec ([estados.md](../status/estados.md#atalho)):

```markdown
### Spec curta
**Objetivo:** <uma frase: o que passa a ser verdade quando a issue terminar>

| ID | Critério | Verificação |
|---|---|---|
| CA1 | <comportamento observável> | unitário / e2e / manual / depois do merge — <motivo> |

**Fora do escopo:** <o que não faz parte da issue>

**Branch:** `<tipo>/<nº>-<descricao-curta>`

Para aprovar, aplique a label `spec-aprovada`, que confirma também as recomendações acima. Para pedir a spec completa, comente na issue.
```

## Regras da spec curta
- Os CAs da spec curta seguem as mesmas regras da [spec](../spec/SKILL.md#4-escrever): numerados, observáveis e cada um com a forma de verificação; quando houver recomendações, os CAs já seguem as recomendações.
- Na frase final da spec curta, omita "que confirma também as recomendações acima" quando não houver recomendações.
- A linha `**Fora do escopo:**` traz os limites da issue por escrito: vem da seção "Fora do escopo" do corpo da issue quando ela existe e, quando não existe, dos limites que a triagem leu na issue. Se a triagem não consegue escrever nenhum limite a partir da issue, falta responder "quais limites ela tem" (passo 3): é uma lacuna, e então não há atalho.
- A branch usa o tipo da triagem e um resumo curto do título, mas **não a crie**: ela nasce no `/fabrica:implementar`.
- **Labels no atalho:** `gh issue edit <nº> --add-label spec-pronta --remove-label precisa-info`. Diga no chat que a spec curta está no comentário de triagem e que o usuário aplica `spec-aprovada` para aprovar ou comenta na issue para pedir a spec completa.
