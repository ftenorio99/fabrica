# Saída do atalho, ajuste de spec aprovada e ADR

Leia este arquivo somente quando ocorrer uma destas situações: saída do atalho (`**Atalho:** sim` sem comentário de spec), ajuste de uma spec aprovada anteriormente ou necessidade de criar um ADR.

## Saída do atalho
Se a issue não tem comentário de spec e o comentário de triagem mais recente tem `**Atalho:** sim`, esta etapa tira a issue do atalho ([estados.md](../status/estados.md#atalho)):
- Use o nome do `**Branch:**` da spec curta para criar/garantir a branch.
- Escreva a spec completa como numa issue triada. A spec curta da triagem é o ponto de partida, e os ajustes pedidos são os comentários do usuário depois do comentário de triagem mais recente (e eventual texto do argumento).
- As recomendações do comentário de triagem entram na spec completa como decisões do desenho técnico com a marcação `(recomendação da triagem)` (salvo se contestadas pelo usuário).
- A spec curta não é uma spec aprovada antes: o bloco "Ajuste de uma spec aprovada antes" abaixo não se aplica, e a spec curta não é editada.

## Ajuste de uma spec aprovada antes
Aplica-se quando a timeline registra aprovação anterior da SPEC que será alterada e o usuário já removeu `spec-aprovada` (para SPECs anteriores, o status e o histórico do arquivo também podem registrar a aprovação). Ela é baseline, então registre a mudança:
- classifique o tipo (`incluir`, `excluir` ou `alterar`) e o motivo, tirado dos ajustes pedidos ou do comentário do usuário;
- volte o status para `rascunho` e acrescente ao histórico: `<data>: mudança (<tipo>) — <motivo>. CAs: incluídos <…>; removidos <…>; alterados <…>.`;
- se a branch tiver commits além de `origin/main` fora os `docs:` da spec, há código: liste os arquivos que os CAs alterados ou removidos tocam, pelo `git diff origin/main...HEAD --stat` e pelos testes que citam esses CAs;
- no comentário `<!-- fabrica:spec -->` de publicação, inclua logo abaixo de `**Objetivo:**` o bloco:

```markdown
**Mudança na spec aprovada:** <tipo> — <motivo>
- CAs incluídos: <…> · removidos: <…> · alterados: <…>
- Implementação afetada: <arquivos ou "sem código na branch">
```

## ADR
Se uma decisão afetar mais do que esta issue (escolha de biblioteca central, padrão de autenticação, formato da API, estrutura do banco), crie também `docs/adr/NNNN-<titulo-curto>.md` a partir de [adr-template.md](adr-template.md), com o próximo número livre e status `proposto`. Cite o ADR na spec e inclua o arquivo no commit da spec.
