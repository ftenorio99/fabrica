# Fixtures do `review-result.py`

Usadas por `scripts/test-review-result.sh` (SPEC-134 e SPEC-262, etapa 262.1).

| Arquivo | O que é |
|---|---|
| `adr-0024-r1.json`, `adr-0024-r2.json` | Os dois exemplos do ADR 0024, copiados dos blocos `json` do ADR. O teste confere que continuam iguais ao ADR. Trazem `validade` e `gate` preenchidos, como depois da coordenação; o teste os anula para obter a saída do julgador. |
| `entrada-r1.json`, `entrada-r2.json` | O `review_input` de referência de cada rodada dos exemplos. Na 262.1 ganharam os campos aditivos que o gate exige (a `version` continua 1): `ciclo` (ciclo inicial, sem abertura), `ponteiros_publicados` (vazio), `aprovacao` (a leitura da timeline de D16: evento `labeled`, permissão `admin`, pedido anterior ao evento e sem edição posterior, blob existente, sem revogação nem substituição) e `labels: ["spec-aprovada"]`. O motivo: sem eles o gate bloqueia por `entrada-incompleta:ciclo` e `spec-indeterminada`/`spec-nao-aprovada`. Quem preenche esses campos de fontes reais é a coordenação (262.2); aqui são só o formato. |
| `gate-catalogo.json` | O golden do `review-result.py gate --catalogo`: o catálogo de bloqueios versão 1 da SPEC-262 (45 códigos fixos, mais `entrada-divergente:<campo>` com 7 campos e `entrada-incompleta:<campo>` com 4) e as implicações fixas. O teste confere que a saída do comando é igual a este arquivo; mudar o catálogo é mudar o contrato e exige um PR com a spec. |
| `conformidade.json` | A matriz de conformidade da SPEC-262 (CA25, etapa 262.4): cada item normativo dos ADRs 0024 (seções 1, 2, 5, 7 e 9 e os cenários C1 a C29) e 0027 (continuidade, D14 da SPEC-134 e confidencialidade), e cada CA de CA1 a CA27, com as verificações que o provam (arquivo de teste e trecho literal da descrição) ou uma marca fechada (`fora: #263`, `fora: B3` ou `condicionado: <autorização>`) com o motivo, mais o suporte de cada harness com a natureza da evidência. Uma `lacuna` registra o que a SPEC não cobre e nenhuma marca descreve, sem substituir teste nem marca. As `execucoes` separam a referência (o teste existe) da execução (rodou e passou num commit registrado): são declaração, e quem reproduz é o CI. O `test-review-result.sh` falha com item sem teste nem marca, com teste citado que não existe, com teste citado sem execução registrada ou cuja última execução não passou e com harness `comprovado` sem evidência nativa. |
| `politica-privada.json` | A política que autoriza a publicação (`publicar: true`, `visibilidade: private`). |
| `injecao.json` | A rodada 2 com texto adversarial na expansão e no local de um achado (HTML, comentário, marcador, menção, referência, link, `|` e quebra de linha). |
| `render-r1.md`, `render-r2.md`, `render-injecao.md` | Os goldens do `render`. O `render-injecao.md` foi regenerado na 262.2-D: o `render` agora é sanitizado por tipo de campo (D17), então a URL externa do texto livre vira `<url-redigida>` e o `local` que não é caminho do repositório vira `<caminho-redigido>`. |

Os SHAs fictícios dos exemplos (`1111…`, `2222…`, `aaaa…`, `bbbb…`) são trocados pelos SHAs reais do repositório que o teste monta. As fixtures de cada código de erro são variantes geradas pelo teste a partir destes arquivos, com `jq`.

Para regenerar um golden depois de mudar a projeção de propósito:

    python3 scripts/review-result.py render scripts/fixtures/review-result/adr-0024-r1.json > scripts/fixtures/review-result/render-r1.md

## Fixtures geradas pelo teste na 262.1

O `scripts/test-review-result.sh` monta, com `jq`, a partir dos arquivos acima:

- a **R2 que aprova em modo completo** (a do ADR sem o achado `A4`, com a `E5` como `evidencias_nao_reutilizadas` de motivo `rodada-completa` e a `E13` no lugar dela): o gate só autoriza rodadas completas (a incremental é da #263), então a R2 incremental do ADR serve só à validação e ao `classify`;
- as séries de G1 e G2, com a R3 ou a R2 t2 em cada estado não válido;
- os **snapshots** do `store snapshot` (manifesto, execução produtora, custódia, tip, marca d'água e SHA-256), a **âncora** e o **arquivo de reserva** (`reservas/<nonce>.json`, formato `review_reserva` v1: `nonce`, `issue`, `serie`, `rodada`, `tentativa`, `estado` e `envelope_sha256`), adulterados de um jeito por teste;
- as variações da aprovação (D16) campo a campo.

As propriedades P1 a P8 estão em `scripts/test-review-gate-properties.py`, que usa envelopes sintéticos derivados de `entrada-r2.json` e `adr-0024-r2.json` e substitui a validade, a classificação e os fatos do git por funções sintéticas (o `.sh` cobre os três com o validador e o git reais).

## Fixtures geradas pelo teste na 262.2-D

O `scripts/test-review-result.sh` (e o `test-review-gate-properties.py`, na P5 integrada) monta, a partir dos arquivos acima:

- a **classificação do `put`** (`classify` da R2 sobre o histórico da R1) e as variantes incompatíveis (regras, IDs ou motivos diferentes, reaproveitamento numa rodada completa, classificação forjada para casar com o resultado, arquivo que não é do `classify`), para o `store put --classificacao` (D22);
- o **resultado com valores neutros** (`qv<n>zk`, sem prefixo reconhecido nem forma de credencial) plantados em todo campo de texto que o esquema aceita, em chaves e em estruturas aninhadas, para provar que a ausência vem da classificação por campo, tipo e política, e não do regex de segredos, e as variantes com valores fora do domínio nos campos tipados, para provar que nenhuma projeção as publica e que os enums, IDs, SHAs e caminhos canônicos são preservados (D17, CA18);
- o **`gh` falso** (`FAKE_GH_JSON`, `FAKE_GH_RC`) e o **transporte simulado** da publicação `https` (todo `https://` vira um remoto bare local; nenhuma rede), com o `origin` do clone variando por cena.

Nenhuma delas guarda dados reais. As sentinelas só existem nos testes; o `review-result.py` as reconhece como padrão de segredo (canário sintético).
