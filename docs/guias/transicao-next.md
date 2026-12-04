# Transição da Fábrica Next · NEXT-005.2

A candidata dos pilotos é `0.75.1`, commit `3b1e414faa6065d3fa2a3f8684fc01b9056730b9`. A revisão `2072908262daafdaa8a609c4d7b4b3b66dd09e58` (`0.74.0`) fica como referência legada de leitura. A simplificação preserva as fontes e a custódia histórica e usa os [pacotes filtrados](distribuicao-next.md) para a Next.

## Reversão e histórico

Use a revisão correspondente ao registro, quando conhecida. Na prova sintética, `store get` e `render` em `2072908` recuperaram o mesmo envelope gravado pela `0.73.0`, com SHA-256 idêntico. Preserve o Git comum e a custódia original. Consulte uma cópia autorizada e confira o hash antes de usar a evidência. A recuperação de uma fixture não certifica uma série operacional.

Para reverter uma instalação Next, restaure a origem anterior no perfil correspondente. Uma reversão **operacional** para `2072908` exige um ambiente separado, sem worktrees ou trabalho local a preservar. As etapas legadas de Avançar, SPEC e Implementar chamam `clean`, que naquela revisão pode remover a worktree e a branch de um PR fechado sem merge. Na Next, `ensure` e `list` preservam o trabalho, e Status e Revisar param diante de associação de PR ambígua ou consulta inconclusiva. A #273 segue como experimento isolado. [Leitura do Review Result](review-result.md).

## Disposição do laboratório

`fabrica-teste` é um consumidor descontinuado, usado exclusivamente como laboratório da arquitetura anterior. A decisão do mantenedor no prompt 94248 preserva o repositório e seu histórico e dispensa migração, certificação do dispatcher e certificação do runner remoto para esse laboratório.

A consulta à API do GitHub retornou estado `active` para `.github/workflows/agente.yml` e `.github/workflows/isolamento-aceite.yml`. Recomenda-se autorizar e executar a desativação dos dois antes de trocar a origem flutuante, para evitar execuções acidentais. Os workflows não foram alterados. O canal isolado da Next pode ser desenvolvido e testado enquanto essa ação humana está pendente.

Os clones conhecidos da Fábrica, Skopia, Ankyra, Kairo e Mnemo não tinham dispatcher ativo na consulta pública da NEXT-005.2. A auditoria não cobriu outros perfis, VMs, repositórios ou runners. Se aparecer outro consumidor flutuante, resolva seu uso antes de substituir esse canal.

## Consolidação dos pilotos

| Harness e projeto | Evidência consolidada |
|---|---|
| Claude Code · Skopia #41 | Reportado pelo mantenedor. Pesquisa real com recorte do Vault, implementação, revisão independente e entrega integrada. |
| Antigravity · Skopia #39 | Reportado pelo mantenedor. Recuperação da implementação, integração com mudanças concorrentes, revisão independente, correções e entrega. A aceitação do ciclo completo de distribuição permanece pendente. |
| Codex · Skopia #40 | Piloto reportado com instalação pelo marketplace, 14 skills descobertas, seis etapas invocadas e homologação dos critérios. Foram reportados 974 testes unitários e de integração, 161 E2E e 90 cenários de screenshots. O PR #47 e o CI pós-merge do head publicado foram conferidos na NEXT-005.2. |
| OpenCode · Ankyra #82 | Reportado pelo mantenedor no prompt 94247. PR #100 integrado com OpenCode 2.4.4, DeepSeek V4 Pro via opencode-go e Fábrica Next 0.75.1. Revisão independente e correção de achados, 19 critérios de aceite, 937 testes Web, 429 Core, 92 Market Data e 40 E2E. O desvio inicial de escrita fora da worktree entra no aceite de proteção. A integração real com Pluggy e o ciclo de distribuição, atualização, isolamento e desinstalação ficam sem homologação por esse relato. |

[PR Skopia #47](https://github.com/ftenorio99/skopia/pull/47) · [CI pós-merge do Skopia](https://github.com/ftenorio99/skopia/actions/runs/47360361778) · [PR Ankyra #100](https://github.com/ftenorio99/ankyra/pull/100)
