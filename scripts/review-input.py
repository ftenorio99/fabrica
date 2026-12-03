#!/usr/bin/env python3
"""Monta o `review_input` do Review Result a partir de fontes determinísticas (SPEC-262, 262.2-B).

Subcomando:
  build --issue <n> --wt <worktree> --saida <arquivo> [--pr <n>] [--repo <dono/nome>]
        [--custodia <dir>] [--remoto <url>] [--reserva <nonce>] [--rodada <n>]
        [--motivo-rodada <m>] [--execucao <arquivo>] [--ambiente <arquivo>]
        [--verificacoes <arquivo>] [--arvore-antes <arquivo>] [--temporario <glob>]...
        [--spec-caminho <caminho>] [--dod-caminho <caminho>] [--base <ref>]

Cada campo vem da fonte da tabela "Fontes do review_input" da SPEC-262: `git` na
worktree, `gh` (sempre pelo `FABRICA_GH_BIN`, padrão `gh`), a custódia do
`review-result.py` e o `base-drift.sh`. Uma fonte que falha vira `null` (ou o
estado explícito do contrato): nenhum valor é adivinhado. Nunca se lê um campo
gravado de autoridade (`estado`, `validade`, `gate`, `conta_como_correcao`,
`pronto_revisao`): o orçamento sai dos fatos do histórico. A branch candidata
nunca é fonte da aprovação: a aprovação vem da timeline da issue (D16).

Saídas: 0 montou (mesmo com campos null); 2 uso; 6 erro de git na worktree;
7 fonte sem valor possível no contrato (campo que não aceita null) indisponível.

  decide --put-saida <código> --gate <arquivo> --gate-saida <n> --modo <desligado|sombra|concordancia>
         --regra-atual <pronto|nao> [--entrada <arquivo>] [--put-estado <estado>]
         [--put-registrado sim|nao] [--invalidas-seguidas <n>] [--snapshot-estado <estado>]
         [--continuidade comprovada|incerta] [--politica ok|indeterminada]
         [--sanitizacao ok|falha] [--apos-label convergente|divergente]

Devolve `{acao, efeitos_legado, motivo, ...}` pela matriz por modo e falha de D11 (SPEC-262).
Em `sombra`, `efeitos_legado` é sempre `[]`: o núcleo não tem autoridade. Em `concordancia`
a decisão é de falha fechada (D25): saída do gate diferente de 0 ou ausente, JSON ausente ou
inválido e identidade insuficiente nunca autorizam, e só o gate sem bloqueio com a regra atual
em `pronto`, o snapshot verificado e a continuidade comprovada (D30) chegam a
`permitir-pronto-revisao` (a revalidação da label, D18, é da coordenação). O snapshot
`ok-sem-ancora-previa` nunca autoriza, nem com a continuidade declarada (D39), e a autorização
exige a referência da evidência de execução completa e coerente com o review_input
(`execucao.evidencia`, D40), que o `build` preenche com `--reserva` e `--execucao`. Nenhum caminho
de `decide` pede uma rodada nova, e política ou sanitização indeterminadas nunca publicam.
O gate registra o `entrada_sha256` (SHA-256 canônico da entrada que avaliou), e o `decide`
só aceita o gate cuja identidade é igual à da `--entrada` que recebe: entrada divergente ou
gate sem a identidade valem como gate indisponível, em todos os modos (262.3).
`decide` sai com 0 ao decidir e com 2 por uso incorreto.

  processado --repo <dono/nome> --tipo comentario|review|linha --id <n> [--pr <n>]
             --acao ajuste|nao-procede|mudanca-de-escopo --commit <sha|->
  identidade-spec --wt <worktree> --repo <dono/nome> --caminho specs/SPEC-<n>.md
  ponteiro --put <saída do store put> --custodia <dir> --issue <n> --serie <branch>

  modo [--arquivo <caminho>]
  refresh --entrada <review_input julgado> --wt <worktree> --saida <arquivo>
  janela --modo <m> --entrada <review_input julgado> --wt <worktree> --custodia <dir>
         --resultado <envelope> --dir <pasta> --regra-atual pronto|nao [--remoto <url>]
         [--put-saida <n>] [--put-estado <e>] [--continuidade comprovada|incerta]
         [--politica ok|indeterminada] [--sanitizacao ok|falha]
  base --modo <m> --drift "<linha do base-drift.sh>"

Coordenação da 262.3. `modo` lê `skills/revisar/modo-gate.txt` (só `desligado`, `sombra` ou
`concordancia`; outra coisa sai com 7, e quem chama trata como `desligado`). `refresh` relê só a
observação fresca do review_input julgado, inclusive a `aprovacao`, que pega a revogação depois do
julgamento. `janela` é a janela da label de D18 em `concordancia`: revalidação (refresh, snapshot
novo, gate e decide sobre a mesma entrada), aplicação de `pronto-revisao`, verificação logo depois e
compensação; em `sombra` e `desligado` não faz nada. `base` é a ação da coordenação para a linha do
`base-drift.sh` (CA23).

Produtores das linhas estruturadas (262.3). `processado` imprime a linha `**Pedido processado:**`
(D36) com o SHA-256 do corpo lido agora do GitHub; o registro não autoriza nada sozinho.
`identidade-spec` imprime as linhas `**Commit:**`, `**Blob:**` e `**Permalink:**` do comentário
`fabrica:spec` (D37), do commit já enviado à branch remota. `ponteiro` imprime a linha
`**Review Result:** <caminho> (sha256 <hash>, local|publicado)` do comentário `fabrica:revisar`
(CA22), com o SHA-256 canônico do envelope relido da custódia.
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import shlex
import shutil
import urllib.parse
import subprocess
import sys

sys.dont_write_bytecode = True

EXIT_OK, EXIT_USO, EXIT_GIT, EXIT_FONTE = 0, 2, 6, 7

RE_SHA = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
RE_REPO = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")
RE_TS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
RE_NONCE = re.compile(r"^[0-9a-f]{32}$")
RE_MARCADOR = re.compile(r"\s*<!--\s*fabrica:", re.I)
RE_MARCADOR_REVISAR = re.compile(r"\s*<!--\s*fabrica:revisar\b", re.I)
RE_MARCADOR_SPEC = re.compile(r"\s*<!--\s*fabrica:spec\b", re.I)
RE_LIDOS_ATE = re.compile(r"^\*\*Pedidos lidos até:\*\*\s*(\S+)", re.M)
# Registro "processada" de um pedido humano (proposta desta parte, D14): uma linha por
# pedido, na resposta `fabrica:revisar` que o tratou. <tipo> é comentario, review ou linha.
RE_PROCESSADO = re.compile(
    r"^\*\*Pedido processado:\*\*\s+(comentario|review|linha)#([1-9][0-9]*)\s+sha256\s+([0-9a-f]{64})"
    r"\s+acao\s+(ajuste|nao-procede|mudanca-de-escopo)\s+commit\s+([0-9a-f]{40}|[0-9a-f]{64}|-)\s*$", re.M)
RE_PONTEIRO = re.compile(
    r"^\*\*Review Result:\*\*\s+(\S+)\s+\(sha256\s+([0-9a-f]{64})(?:,\s*(?:local|publicado))?\)\s*$", re.M)
RE_COMMIT_CITADO = re.compile(r"^\*\*Commit:\*\*\s*`?([0-9a-f]{40}|[0-9a-f]{64})`?\s*$", re.M)
RE_BLOB_CITADO = re.compile(r"^\*\*Blob:\*\*\s*`?([0-9a-f]{40}|[0-9a-f]{64})`?\s*$", re.M)
RE_PERMALINK = re.compile(r"/blob/([0-9a-f]{40})/(specs/[A-Za-z0-9._/-]+\.md)")
LABELS_FECHADAS = ("escalonado", "acao-externa", "precisa-info", "spec-aprovada")
PERMISSOES = ("admin", "maintain", "write", "triage", "read", "none")
PERMISSOES_ESCRITA = ("admin", "maintain", "write")
MOTIVOS = ("correcao", "ci-pendente", "base", "repeticao-invalido", "repeticao-teto", "primeira")
MAX_INVALIDAS_SEGUIDAS = 2


class Falha(Exception):
    def __init__(self, codigo, motivo):
        super().__init__(motivo)
        self.codigo = codigo
        self.motivo = motivo


def say(msg):
    print(f"review-input: {msg}", file=sys.stderr)


_RR = None


def carregar_rr():
    global _RR
    if _RR is None:
        import importlib.util
        caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "review-result.py")
        spec = importlib.util.spec_from_file_location("review_result_nucleo", caminho)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _RR = mod
    return _RR


# ---------------------------------------------------------------------------
# git (na worktree) e gh (sempre por FABRICA_GH_BIN)
# ---------------------------------------------------------------------------

def _env_git():
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    env["LC_ALL"] = "C"
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def git(wt, args, ok=(0,)):
    proc = subprocess.run(["git", "-C", wt, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=_env_git())
    if proc.returncode not in ok:
        raise Falha(EXIT_GIT, f"git {' '.join(args[:3])}: {proc.stderr.decode('utf-8', 'replace').strip()[:300]}")
    return proc


def git_texto(wt, args):
    return git(wt, args).stdout.decode("utf-8", "replace").strip()


def git_opcional(wt, args):
    """Saída do git, ou None quando o comando falha (fonte indisponível)."""
    proc = subprocess.run(["git", "-C", wt, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=_env_git())
    if proc.returncode != 0:
        return None
    return proc.stdout


def gh_bruto(args, tempo=60):
    binario = os.environ.get("FABRICA_GH_BIN", "gh")
    try:
        proc = subprocess.run([binario, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=tempo)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.decode("utf-8", "replace")


def _valores_json(texto):
    """Todos os valores JSON concatenados numa saída paginada do `gh api --paginate`."""
    dec, i, saida = json.JSONDecoder(), 0, []
    while i < len(texto):
        while i < len(texto) and texto[i].isspace():
            i += 1
        if i >= len(texto):
            break
        valor, i = dec.raw_decode(texto, i)
        saida.append(valor)
    return saida


def gh_objeto(rota):
    texto = gh_bruto(["api", rota])
    if texto is None:
        return None
    try:
        vals = _valores_json(texto)
    except ValueError:
        return None
    return vals[0] if len(vals) == 1 and isinstance(vals[0], dict) else None


def gh_lista(rota, chave=None):
    """Itens de uma rota paginada. `chave`: os itens vêm num objeto (workflow_runs). None se falhar."""
    texto = gh_bruto(["api", "--paginate", rota])
    if texto is None:
        return None
    try:
        vals = _valores_json(texto)
    except ValueError:
        return None
    itens = []
    for v in vals:
        if chave is not None:
            if not isinstance(v, dict) or not isinstance(v.get(chave), list):
                return None
            itens.extend(v[chave])
        elif isinstance(v, list):
            itens.extend(v)
        else:
            return None
    return itens


def sha256_texto(texto):
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def epoca(ts):
    """Instante UTC em segundos, ou None se o texto não for o formato do GitHub."""
    if not isinstance(ts, str) or not RE_TS.match(ts):
        return None
    return int(datetime.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=datetime.timezone.utc).timestamp())


def _login(obj):
    u = obj.get("user") if isinstance(obj, dict) else None
    return u.get("login") if isinstance(u, dict) and isinstance(u.get("login"), str) else None


# ---------------------------------------------------------------------------
# Permissão de escrita (cache por login)
# ---------------------------------------------------------------------------

class Permissoes:
    def __init__(self, repo):
        self.repo, self.cache = repo, {}

    def de(self, login):
        """admin, maintain, write, triage, read, none, ou None quando a leitura falha."""
        if not isinstance(login, str) or not re.match(r"^[A-Za-z0-9][A-Za-z0-9-]*(?:\[bot\])?$", login):
            return None
        if login not in self.cache:
            obj = gh_objeto(f"repos/{self.repo}/collaborators/{login}/permission")
            valor = None
            if obj is not None:
                for k in ("role_name", "permission"):
                    if obj.get(k) in PERMISSOES:
                        valor = obj[k]
                        break
            self.cache[login] = valor
        return self.cache[login]


# ---------------------------------------------------------------------------
# Aprovação normativa (D16): evidências da timeline, nunca da branch
# ---------------------------------------------------------------------------

def _pedido_do_comentario(wt, c, caminho_spec):
    corpo = c.get("body") or ""
    commit = (RE_COMMIT_CITADO.search(corpo) or [None, None])[1]
    blob = (RE_BLOB_CITADO.search(corpo) or [None, None])[1]
    perm = RE_PERMALINK.search(corpo)
    if commit is None and perm:
        commit = perm.group(1)
    elif commit is not None and perm and perm.group(1) != commit:
        # D37: identidades explícitas incompatíveis entre si bloqueiam; nada é escolhido
        return {"comentario_id": c["id"], "criado_em": c["created_at"], "atualizado_em": c["updated_at"],
                "commit": None, "blob": None}
    if commit is not None:
        # o blob também sai do commit citado, quando o pedido só cita o commit e o caminho da spec
        derivado = git_opcional(wt, ["rev-parse", "--verify", "-q", f"{commit}:{perm.group(2) if perm else caminho_spec}"])
        derivado = derivado.decode().strip() if derivado else None
        if blob is None:
            blob = derivado
        elif derivado is not None and derivado != blob:
            blob = None   # o pedido se contradiz: registro insuficiente
    return {"comentario_id": c["id"], "criado_em": c["created_at"], "atualizado_em": c["updated_at"],
            "commit": commit, "blob": blob}


def montar_aprovacao(wt, repo, issue, caminho_spec, permissoes):
    """`aprovacao` do review_input (D16/D20). null quando a timeline não pode ser lida."""
    timeline = gh_lista(f"repos/{repo}/issues/{issue}/timeline")
    if timeline is None:
        return None
    eventos = []
    for i, e in enumerate(timeline):
        if not isinstance(e, dict) or e.get("event") not in ("labeled", "unlabeled"):
            continue
        lb = e.get("label")
        if not isinstance(lb, dict) or lb.get("name") != "spec-aprovada":
            continue
        t = epoca(e.get("created_at"))
        if t is None:
            return None
        eventos.append((t, i, e))
    eventos.sort(key=lambda x: (x[0], x[1]))
    labeled = [x for x in eventos if x[2]["event"] == "labeled"]
    if not labeled:
        return {"evento": None, "aprovador_permissao": None, "pedido": None, "blob_existe": None,
                "revogada": None, "substituida": None}
    t_ev, pos_ev, ev = labeled[-1]
    ator = (ev.get("actor") or {}).get("login") if isinstance(ev.get("actor"), dict) else None
    evento = {"id": ev["id"] if isinstance(ev.get("id"), int) and ev["id"] > 0 else None,
              "ator": ator if isinstance(ator, str) and ator else "", "criado_em": ev["created_at"]}
    if not evento["ator"]:
        evento = None   # evento sem ator legível não prova quem aprovou
    revogada = any(x[2]["event"] == "unlabeled" and (x[0], x[1]) > (t_ev, pos_ev) for x in eventos)
    permissao = permissoes.de(ator) if evento else None
    comentarios = gh_lista(f"repos/{repo}/issues/{issue}/comments")
    pedido, substituida = None, None
    if comentarios is not None:
        specs = []
        for c in comentarios:
            if not isinstance(c, dict) or not RE_MARCADOR_SPEC.match(c.get("body") or ""):
                continue
            tc, ta = epoca(c.get("created_at")), epoca(c.get("updated_at"))
            if tc is None or ta is None or not isinstance(c.get("id"), int):
                specs = None
                break
            specs.append((tc, c["id"], ta, c))
        if specs is not None:
            specs.sort(key=lambda x: (x[0], x[1]))
            antes = [x for x in specs if x[0] < t_ev]
            substituida = any(x[0] >= t_ev for x in specs)
            if antes:
                pedido = _pedido_do_comentario(wt, antes[-1][3], caminho_spec)
    blob_existe = None
    if pedido is not None and pedido["blob"] is not None:
        proc = subprocess.run(["git", "-C", wt, "cat-file", "-e", f"{pedido['blob']}^{{blob}}"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=_env_git())
        blob_existe = proc.returncode == 0
    return {"evento": evento, "aprovador_permissao": permissao, "pedido": pedido,
            "blob_existe": blob_existe, "revogada": revogada if evento else None,
            "substituida": substituida}


def montar_spec_aprovada(aprovacao):
    """Identidade normativa histórica (D20), derivada do pedido ligado ao evento."""
    if not aprovacao or not aprovacao.get("evento") or not aprovacao.get("pedido") \
            or not aprovacao["pedido"].get("blob"):
        return None   # sem evento, pedido ou blob citado não há identidade aprovada: registro insuficiente
    ev, ped = aprovacao["evento"], aprovacao["pedido"]
    return {"blob": ped["blob"], "comentario_id": None, "hash_conteudo": None,
            "fonte": f"timeline: labeled spec-aprovada por {ev['ator']} em {ev['criado_em']} (pedido {ped['comentario_id']})"}


def tabela_de_cas(texto):
    """IDs de CA da tabela da seção "Critérios de aceite", na ordem e sem repetição."""
    achou, ids = False, []
    for linha in texto.splitlines():
        if linha.startswith("## "):
            if achou:
                break
            achou = linha.strip().lower().startswith("## critérios de aceite") or \
                linha.strip().lower().startswith("## criterios de aceite")
            continue
        if achou:
            m = re.match(r"^\|\s*(CA[1-9][0-9]{0,3})\s*\|", linha)
            if m and m.group(1) not in ids:
                ids.append(m.group(1))
    return ids


# ---------------------------------------------------------------------------
# Pedidos humanos e ciclos (D14)
# ---------------------------------------------------------------------------

def coletar_pr(repo, pr):
    """Itens do PR com o tipo, o id, o autor, o instante e o corpo. None se qualquer leitura falhar."""
    conversa = gh_lista(f"repos/{repo}/issues/{pr}/comments")
    reviews = gh_lista(f"repos/{repo}/pulls/{pr}/reviews")
    linhas = gh_lista(f"repos/{repo}/pulls/{pr}/comments")
    if conversa is None or reviews is None or linhas is None:
        return None
    itens = []
    for tipo, lista, campo in (("comentario", conversa, "created_at"), ("review", reviews, "submitted_at"),
                               ("linha", linhas, "created_at")):
        for c in lista:
            if not isinstance(c, dict) or not isinstance(c.get("id"), int):
                return None
            if tipo == "review" and not c.get(campo):
                continue   # review pendente (rascunho): ainda não foi enviada
            t = epoca(c.get(campo))
            if t is None:
                return None
            itens.append({"tipo": tipo, "id": c["id"], "autor": _login(c) or "", "t": t, "criado_em": c[campo],
                          "corpo": c.get("body") or ""})
    itens.sort(key=lambda x: (x["t"], x["tipo"], x["id"]))
    return itens


def ancoras_do_pr(itens):
    """Comentários `fabrica:revisar` da conversa, em ordem, com a referência de cada um."""
    ancoras = []
    for it in itens:
        if it["tipo"] == "comentario" and RE_MARCADOR_REVISAR.match(it["corpo"]):
            m = RE_LIDOS_ATE.search(it["corpo"])
            ref = epoca(m.group(1)) if m else None
            registros = [(g[0], int(g[1]), g[2], g[3], g[4]) for g in RE_PROCESSADO.findall(it["corpo"])]
            ancoras.append({"t": it["t"], "id": it["id"], "ref": ref if ref is not None else it["t"],
                            "registros": registros})
    return ancoras


def _usuario(it):
    """Comentário do usuário no PR (estados.md): sem marcador `fabrica:`, e review só com corpo."""
    if RE_MARCADOR.match(it["corpo"]):
        return False
    return bool(it["corpo"].strip())


def contar_pedidos_pendentes(itens, ancoras):
    ref = ancoras[-1]["ref"] if ancoras else None
    return sum(1 for it in itens if _usuario(it) and (ref is None or it["t"] > ref))


def calcular_ciclo(envs, itens, ancoras, permissoes, mod):
    """`ciclo` (D14). Só uma solicitação válida abre o ciclo seguinte; sem ela o ciclo é o do
    histórico, e abrir de novo o mesmo ciclo é idempotente. None se uma leitura necessária falhou."""
    if not envs:
        return {"id": 1, "abertura": None, "fonte": "inicial"}
    envs = sorted(envs, key=mod._chave)
    atual = dict(mod._ciclo_de(envs[-1]))
    if itens is None:
        return None
    usados = [mod._ciclo_de(e)["abertura"] for e in envs if mod._ciclo_de(e)["abertura"]]
    ids_usados = {u["comentario_id"] for u in usados}
    shas_vistos = {u["sha256_corpo"] for u in usados}
    por_chave = {(it["tipo"], it["id"]): it for it in itens}
    # só as respostas depois da que registrou a abertura do ciclo atual são candidatas
    corte = None
    if atual["abertura"]:
        for a in ancoras:
            if any(r[1] == atual["abertura"]["comentario_id"] for r in a["registros"]):
                corte = a["t"]
                break
        if corte is None:
            corte = epoca(atual["abertura"]["criado_em"])
    candidatos, vistos_antes = [], set(shas_vistos)
    for k, a in enumerate(ancoras):
        anterior = ancoras[k - 1] if k > 0 else None
        for tipo, rid, sha, acao, commit in a["registros"]:
            novo_lote = corte is None or a["t"] > corte
            repetido = sha in vistos_antes
            vistos_antes.add(sha)
            if not novo_lote or repetido or acao != "ajuste" or commit == "-":
                continue
            it = por_chave.get((tipo, rid))
            if it is None or not _usuario(it) or rid in ids_usados:
                continue   # apagado antes da abertura, ou com marcador, ou já usado
            if sha256_texto(it["corpo"]) != sha:
                continue   # D36: editado depois do registro, ou registro de outro corpo
            if it["t"] >= a["t"] or (anterior is not None and it["t"] <= anterior["ref"]):
                continue   # anterior à referência da âncora anterior (inclui o editado depois)
            candidatos.append((it["t"], tipo, rid, sha, it))
    candidatos.sort(key=lambda c: (c[0], c[1], c[2]))
    for t, tipo, rid, sha, it in candidatos:
        perm = permissoes.de(it["autor"])
        if perm is None:
            return None   # a leitura da permissão falhou: nada decide
        if perm not in PERMISSOES_ESCRITA:
            continue
        return {"id": atual["id"] + 1, "fonte": "solicitacao-humana",
                "abertura": {"comentario_id": rid, "autor": it["autor"], "criado_em": it["criado_em"],
                             "sha256_corpo": sha}}
    return atual


# ---------------------------------------------------------------------------
# Ponteiros publicados (D12/D21)
# ---------------------------------------------------------------------------

def ler_ponteiros(repo, issue, pr):
    """Linhas `**Review Result:**` dos comentários `fabrica:revisar` da issue e do PR.
    null se qualquer leitura falhar: uma leitura parcial nunca vira lista."""
    fontes = [issue] + ([pr] if pr is not None and pr != issue else [])
    achados = set()
    for n in fontes:
        comentarios = gh_lista(f"repos/{repo}/issues/{n}/comments")
        if comentarios is None:
            return None
        for c in comentarios:
            if not isinstance(c, dict):
                return None
            if RE_MARCADOR_REVISAR.match(c.get("body") or ""):
                achados.update(RE_PONTEIRO.findall(c["body"]))
    return [{"caminho": c, "sha256": s} for c, s in sorted(achados)]


# ---------------------------------------------------------------------------
# CI, política e histórico
# ---------------------------------------------------------------------------

STATUS_CI = {"queued": "queued", "in_progress": "in_progress", "completed": "completed",
             "waiting": "queued", "pending": "queued", "requested": "queued"}


def montar_ci(wt, repo, head):
    lista = git_opcional(wt, ["ls-tree", "-r", "--name-only", head, "--", ".github/workflows"])
    if lista is None:
        return {"situacao": "indeterminado", "runs": []}
    obrigatorio = False
    for nome in lista.decode("utf-8", "replace").splitlines():
        if not nome.endswith((".yml", ".yaml")):
            continue
        conteudo = git_opcional(wt, ["show", f"{head}:{nome}"])
        if conteudo is None:
            return {"situacao": "indeterminado", "runs": []}
        if re.search(r"(?<![A-Za-z0-9_])pull_request(?![A-Za-z0-9_])", conteudo.decode("utf-8", "replace")):
            obrigatorio = True
    if not obrigatorio:
        return {"situacao": "sem-ci", "runs": []}
    runs = gh_lista(f"repos/{repo}/actions/runs?head_sha={head}&per_page=100", chave="workflow_runs")
    if runs is None:
        return None
    saida = []
    for r in runs:
        if not isinstance(r, dict) or STATUS_CI.get(r.get("status")) is None or not RE_SHA.match(r.get("head_sha") or "") \
                or not isinstance(r.get("html_url"), str):
            return None
        concl = r.get("conclusion")
        saida.append({"run_url": r["html_url"], "head_sha": r["head_sha"], "status": STATUS_CI[r["status"]],
                      "conclusao": concl if isinstance(concl, str) else None})
    saida.sort(key=lambda x: (x["run_url"], x["head_sha"]))
    return {"situacao": "obrigatorio", "runs": saida}


def montar_politica(wt, visibilidade):
    """`.fabrica/revisoes.json` de `origin/main`; a política da branch do PR é ignorada."""
    existe = subprocess.run(["git", "-C", wt, "cat-file", "-e", "origin/main:.fabrica/revisoes.json"],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=_env_git()).returncode == 0
    if not existe:
        return None
    bruto = git_opcional(wt, ["show", "origin/main:.fabrica/revisoes.json"])
    try:
        pol = json.loads(bruto.decode("utf-8")) if bruto is not None else None
    except ValueError:
        return None
    if not isinstance(pol, dict) or not isinstance(pol.get("publicar"), bool):
        return None
    nao = pol.get("entradas_nao_sensiveis", [])
    if not isinstance(nao, list) or not all(isinstance(x, str) and x for x in nao):
        return None
    return {"publicar": pol["publicar"], "visibilidade": visibilidade, "entradas_nao_sensiveis": nao}


def ler_historico(mod, raiz, issue, serie, remoto):
    try:
        if remoto:
            _, _, _, arquivos = mod.abrir_remoto(raiz, remoto)
            envs = mod.envelopes_da_serie(arquivos, issue, serie)
        else:
            envs = mod.ler_locais(raiz, issue, serie)
        mod._conferir_serie(envs)
        return sorted(envs, key=mod._chave)
    except mod.Falha as f:
        raise Falha(EXIT_FONTE, f"histórico da série inacessível: {f.motivo}")


def ler_base(wt, base_ref):
    """`base` observada agora: fetch, SHA da base, merge-base e a linha do `base-drift.sh`."""
    git(wt, ["fetch", "-q", "origin"])
    base_sha = git_texto(wt, ["rev-parse", "--verify", f"{base_ref}^{{commit}}"])
    merge_base = git_texto(wt, ["merge-base", "HEAD", base_ref])
    drift = "indisponivel"
    bin_drift = os.environ.get("FABRICA_BASE_DRIFT_BIN") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "base-drift.sh")
    try:
        proc = subprocess.run(["bash", bin_drift, "local", base_ref], cwd=wt, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=120)
        linhas = proc.stdout.decode("utf-8", "replace").strip().splitlines()
        if proc.returncode == 0 and len(linhas) == 1 and linhas[0].split() and \
                linhas[0].split()[0] in ("em-dia", "atras-sem-sobreposicao", "sobreposicao", "conflito"):
            drift = linhas[0].strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return {"ref": base_ref, "sha": base_sha, "merge_base": merge_base, "drift": drift}


def ler_projeto(repo):
    info = gh_objeto(f"repos/{repo}")
    if info is None or not isinstance(info.get("id"), int) or not RE_REPO.match(info.get("full_name") or ""):
        raise Falha(EXIT_FONTE, "gh api repos/{dono}/{repo} não devolveu full_name e id: `projeto` não aceita null")
    visib = info.get("visibility")
    if visib not in ("private", "public", "internal"):
        visib = ("private" if info.get("private") is True else "public" if info.get("private") is False
                 else "desconhecida")
    return {"repo": info["full_name"], "repo_id": info["id"]}, visib


def ler_labels(repo, issue, todas=False):
    """Labels da issue: o conjunto fechado do review_input, ou todas (`todas`). None se falhar."""
    obj_issue = gh_objeto(f"repos/{repo}/issues/{issue}")
    if obj_issue is None or not isinstance(obj_issue.get("labels"), list):
        return None
    nomes = [lb.get("name") if isinstance(lb, dict) else lb for lb in obj_issue["labels"]]
    if not all(isinstance(n, str) for n in nomes):
        return None
    return sorted(set(nomes)) if todas else sorted(n for n in set(nomes) if n in LABELS_FECHADAS)


def ler_json_arquivo(caminho):
    try:
        with open(caminho, "rb") as f:
            return json.loads(f.read(4 * 1024 * 1024).decode("utf-8"))
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------------------
# build
# ---------------------------------------------------------------------------

def cmd_build(a):
    mod = carregar_rr()
    wt = os.path.abspath(a.wt)
    if not os.path.isdir(wt):
        raise Falha(EXIT_USO, f"--wt não é um diretório: {a.wt}")
    if a.issue < 1:
        raise Falha(EXIT_USO, "--issue deve ser positiva")
    if a.reserva and not RE_NONCE.match(a.reserva):
        raise Falha(EXIT_USO, "--reserva deve ter 32 hexadecimais minúsculos")
    nulos = []

    # --- git: identidade do candidato -------------------------------------------
    head = git_texto(wt, ["rev-parse", "HEAD"])
    serie = git_texto(wt, ["rev-parse", "--abbrev-ref", "HEAD"])
    if not RE_SHA.match(head) or serie == "HEAD":
        raise Falha(EXIT_GIT, "a worktree não está numa branch com commit")
    repo = a.repo
    if not repo:
        origem = git_opcional(wt, ["remote", "get-url", "origin"])
        m = re.search(r"github\.com[:/]([A-Za-z0-9._-]+/[A-Za-z0-9._-]+?)(?:\.git)?/?$",
                      origem.decode().strip()) if origem else None
        if not m:
            raise Falha(EXIT_USO, "informe --repo <dono/nome>: o origin não é um remoto do GitHub")
        repo = m.group(1)
    if not RE_REPO.match(repo):
        raise Falha(EXIT_USO, "--repo inválido")
    base_ref = a.base
    base_obs = ler_base(wt, base_ref)
    base_sha, merge_base, drift = base_obs["sha"], base_obs["merge_base"], base_obs["drift"]
    status_depois = git_texto(wt, ["status", "--porcelain=v1", "--untracked-files=all"])
    head_antes, status_antes = head, status_depois
    if a.arvore_antes:
        ant = ler_json_arquivo(a.arvore_antes)
        arv = ant.get("arvore") if isinstance(ant, dict) else None
        if isinstance(arv, dict) and RE_SHA.match(arv.get("head_antes") or "") and isinstance(arv.get("status_antes"), str):
            head_antes, status_antes = arv["head_antes"], arv["status_antes"]
        else:
            raise Falha(EXIT_USO, "--arvore-antes não é um review_input com `arvore`")
    arvore = {"head_antes": head_antes, "head_depois": head, "status_antes": status_antes,
              "status_depois": status_depois, "temporarios_permitidos": sorted(set(a.temporario or []))}

    # --- gh: projeto e visibilidade ---------------------------------------------
    projeto, visib = ler_projeto(repo)
    repo = projeto["repo"]

    # --- PR ---------------------------------------------------------------------
    pr = a.pr
    if pr is None:
        bruto = gh_bruto(["pr", "view", serie, "--json", "number,headRefOid", "-R", repo])
        try:
            dados = json.loads(bruto) if bruto else None
        except ValueError:
            dados = None
        if isinstance(dados, dict) and isinstance(dados.get("number"), int) and dados["number"] > 0:
            pr = dados["number"]
    if pr is None:
        nulos.append("pr")

    # --- spec e CAs (git) -------------------------------------------------------
    caminho_spec = a.spec_caminho or f"specs/SPEC-{a.issue}.md"
    blob_atual = git_opcional(wt, ["rev-parse", "--verify", "-q", f"{head}:{caminho_spec}"])
    blob_atual = blob_atual.decode().strip() if blob_atual else None
    spec = {"tipo": "completa", "caminho": caminho_spec, "blob": blob_atual, "comentario_id": None,
            "hash_conteudo": None}
    permissoes = Permissoes(repo)
    aprovacao = montar_aprovacao(wt, repo, a.issue, caminho_spec, permissoes)
    spec_aprovada = montar_spec_aprovada(aprovacao)
    alvo_cas = spec_aprovada["blob"] if spec_aprovada and spec_aprovada["blob"] and \
        aprovacao.get("blob_existe") else blob_atual
    cas, texto_spec = [], git_opcional(wt, ["cat-file", "blob", alvo_cas]) if alvo_cas else None
    if texto_spec is not None:
        cas = tabela_de_cas(texto_spec.decode("utf-8", "replace"))
    dod_blob = None
    if a.dod_caminho:
        b = git_opcional(wt, ["rev-parse", "--verify", "-q", f"{head}:{a.dod_caminho}"])
        dod_blob = b.decode().strip() if b else None

    # --- custódia: rodada, tentativa, série e anterior --------------------------
    custodia = a.custodia
    if not custodia:
        custodia = git_texto(wt, ["rev-parse", "--path-format=absolute", "--git-common-dir"])
    try:
        raiz = mod.raiz_custodia(custodia)
    except mod.Falha as f:
        raise Falha(EXIT_FONTE, f.motivo)
    envs = ler_historico(mod, raiz, a.issue, serie, a.remoto)
    saida_rev, validos = mod.revalidar_serie(envs)
    nonce, tentativa, reserva = None, None, None
    if a.reserva:
        try:
            res = mod.reserva_por_nonce(raiz, a.issue, serie, a.reserva)
        except mod.Falha as f:
            raise Falha(EXIT_FONTE, f"reserva indisponível: {f.motivo}")
        rodada, tentativa, nonce, reserva = res["rodada"], res["tentativa"], res["nonce"], res
    elif a.rodada:
        rodada = a.rodada
    elif not envs:
        rodada = 1
    else:
        maior = max(e["rodada"] for e in envs)
        rodada = maior + 1 if any(e["rodada"] == maior and est == "valido" for e, est, _ in saida_rev) else maior
    if not 1 <= rodada <= 999:
        raise Falha(EXIT_FONTE, "rodada fora de 1 a 999")
    anterior = mod.selecionar_anterior(saida_rev, mod.validos_antes(validos, rodada))
    head_anterior = anterior["head"] if anterior else None
    if a.motivo_rodada:
        motivo = a.motivo_rodada
    elif not envs:
        motivo = "primeira"
    else:
        raise Falha(EXIT_USO, "com histórico, o --motivo-rodada é da coordenação: informe-o")

    # --- pedidos, ciclo e labels ------------------------------------------------
    itens = coletar_pr(repo, pr) if pr is not None else None
    ancoras = ancoras_do_pr(itens) if itens is not None else []
    pedidos = contar_pedidos_pendentes(itens, ancoras) if itens is not None else None
    ciclo = calcular_ciclo(envs, itens, ancoras, permissoes, mod)
    labels = ler_labels(repo, a.issue)
    ponteiros = ler_ponteiros(repo, a.issue, pr)

    # --- execução, ambiente, verificações, política -----------------------------
    execucao = None
    if a.execucao:
        ex = ler_json_arquivo(a.execucao)
        ee = ex.get("entrada_execucao") if isinstance(ex, dict) else None
        if isinstance(ee, dict) and set(ee) == {"fonte", "id", "status"} and \
                all(v is None or isinstance(v, str) for v in ee.values()) and \
                (nonce is None or ex.get("nonce") in (None, nonce)):
            execucao = {"fonte": ee["fonte"], "id": ee["id"], "status": ee["status"]}
            # D40: referência compacta à evidência custodiada, só com a reserva e o mesmo nonce
            ref = mod.referencia_evidencia(ex, reserva) if reserva is not None else None
            if ref is not None:
                execucao["evidencia"] = ref
    ambiente = None
    if a.ambiente:
        ambiente = ler_json_arquivo(a.ambiente)
    else:
        iso = subprocess.run(["bash", os.path.join(os.path.dirname(os.path.abspath(__file__)), "setup-isolation.sh"),
                              "--check", "--project", wt], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        modo = iso.stdout.decode().strip()
        if iso.returncode == 0 and modo in ("sbx", "sem-sandbox"):
            ambiente = {"executor": "etapa", "isolamento": modo, "ferramentas": {}, "entradas_ignoradas": [],
                        "dependencias_externas": []}
    if not isinstance(ambiente, dict):
        raise Falha(EXIT_FONTE, "ambiente_atual indisponível (sem --ambiente nem setup-isolation.sh --check): o campo não aceita null")
    verificacoes = []
    if a.verificacoes:
        verificacoes = ler_json_arquivo(a.verificacoes)
        if not isinstance(verificacoes, list):
            raise Falha(EXIT_USO, "--verificacoes deve ser uma lista JSON de evidências")
    ci = montar_ci(wt, repo, head)
    politica = montar_politica(wt, visib)

    entrada = {
        "kind": "review_input", "version": 1, "projeto": projeto, "issue": a.issue, "pr": pr, "serie": serie,
        "rodada": rodada, "tentativa": tentativa, "head": head, "head_anterior": head_anterior,
        "base": {"ref": base_ref, "sha": base_sha, "merge_base": merge_base, "drift": drift},
        "spec": spec, "spec_aprovada": spec_aprovada, "cas_esperados": cas, "execucao": execucao,
        "arvore": arvore, "ambiente_atual": ambiente, "dod_blob": dod_blob, "ci": ci,
        "verificacoes_usuario": verificacoes, "pedidos_pendentes": pedidos, "labels": labels,
        "motivo_rodada": motivo, "politica_publicacao": politica, "ciclo": ciclo,
        "ponteiros_publicados": ponteiros, "aprovacao": aprovacao, "nonce": nonce,
    }
    erros = mod.Erros()
    mod.checar_esquema_entrada(entrada, erros)
    if erros:
        for c, d in erros.itens:
            say(f"fora do esquema: {c} {d}")
        raise Falha(EXIT_FONTE, "o review_input montado não passa no esquema")

    # --- orçamento: só os fatos do histórico (D23, D24) -------------------------
    total, por_ciclo, _, nao_dem = mod.contar_correcoes_ciclos(wt, saida_rev, entrada)
    cid = ciclo["id"] if ciclo is not None else (mod._ciclo_de(envs[-1])["id"] if envs else 1)
    invalidas = 0
    for env, est, _ in reversed(saida_rev):
        if env["rodada"] != rodada or est == "valido":
            break
        invalidas += 1
    orcamento = {"correcoes_total_issue": total, "correcoes_ciclo": por_ciclo.get(cid, 0),
                 "transicoes_nao_demonstradas": nao_dem,
                 "tentativas_invalidas_seguidas": invalidas,
                 "escalonar_por_invalidez": invalidas >= MAX_INVALIDAS_SEGUIDAS}
    nulos = sorted(nulos + [k for k in ("tentativa", "head_anterior", "spec_aprovada", "execucao", "dod_blob", "ci",
                                        "pedidos_pendentes", "labels", "politica_publicacao", "ciclo",
                                        "ponteiros_publicados", "aprovacao", "nonce", "pr") if entrada[k] is None])
    nulos = sorted(set(nulos))
    texto = json.dumps(entrada, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    try:
        with open(a.saida, "x", encoding="utf-8") as f:
            f.write(texto)
    except FileExistsError:
        raise Falha(EXIT_USO, f"a saída já existe: {a.saida}")
    except OSError as e:
        raise Falha(EXIT_USO, f"não consegui gravar {a.saida}: {e.strerror}")
    print(json.dumps({"saida": a.saida, "rodada": rodada, "tentativa": tentativa, "nulos": nulos,
                      "orcamento": orcamento}, ensure_ascii=False, sort_keys=True, indent=2))
    return EXIT_OK


def pr_corresponde(entrada):
    projeto = entrada["projeto"]
    repo, pr = projeto["repo"], entrada["pr"]
    if pr is None:
        consulta = urllib.parse.urlencode({"state": "open", "head": repo.split("/")[0] + ":" + entrada["serie"]})
        return gh_lista(f"repos/{repo}/pulls?{consulta}") == []
    dados = gh_objeto(f"repos/{repo}/pulls/{pr}") or {}
    head, base = dados.get("head") or {}, dados.get("base") or {}
    return (dados.get("number") == pr and dados.get("state") == "open"
            and head.get("sha") == entrada["head"] and head.get("ref") == entrada["serie"]
            and (head.get("repo") or {}).get("id") == projeto["repo_id"]
            and base.get("ref") == entrada["base"]["ref"].removeprefix("origin/")
            and (base.get("repo") or {}).get("id") == projeto["repo_id"])


def arquivo_versionado(wt, head, caminho):
    if not isinstance(caminho, str) or not re.fullmatch(r"[A-Za-z0-9._/-]+", caminho):
        return False
    if any(s in ("", ".", "..") for s in caminho.split("/")):
        return False
    linha = git_opcional(wt, ["ls-tree", head, "--", caminho]) or b""
    partes = linha.decode().rstrip("\n").split("\t")
    return len(partes) == 2 and partes[1] == caminho and partes[0].startswith(("100644 blob ", "100755 blob "))


def fonte_verificavel(rr, entrada, wt, ca, modo, fonte):
    if not isinstance(fonte, dict):
        return None
    tipo = fonte.get("tipo")
    if tipo == "adiada" and modo == "depois-do-merge" and set(fonte) == {"tipo"}:
        return {"tipo": tipo, "sha256": rr.sha_objeto(fonte)}
    if tipo == "leitura" and modo == "leitura" and set(fonte) == {"tipo", "caminho"}:
        caminho = fonte["caminho"]
        if arquivo_versionado(wt, entrada["head"], caminho):
            return {"tipo": tipo, "sha256": rr.sha_objeto(caminho)}
    if tipo == "observacao" and set(fonte) == {"tipo", "evidencia"}:
        ev, erros = fonte["evidencia"], rr.Erros()
        rr.checar_evidencia(ev, "observacao", erros)
        ca_normativo = {"id": ca, "verificacao": modo}
        if not erros and rr.evidencia_do_ca(ev, ca_normativo, entrada):
            return {"tipo": tipo, "sha256": rr.sha_objeto(ev)}
    if tipo == "executar" and modo in ("automatizada", "manual") and set(fonte) == {"tipo", "argv", "caminhos"}:
        argv, caminhos = fonte["argv"], fonte["caminhos"]
        if (isinstance(argv, list) and argv and all(isinstance(arg, str) and 0 < len(arg) <= 2000
                                                    and not rr.RE_CONTROLE_ESTRITO.search(arg) for arg in argv)
                and isinstance(caminhos, list) and caminhos
                and all(arquivo_versionado(wt, entrada["head"], caminho) for caminho in caminhos)):
            executavel = (os.access(os.path.join(wt, argv[0]), os.X_OK) and
                          arquivo_versionado(wt, entrada["head"], argv[0].removeprefix("./"))
                          if "/" in argv[0] else shutil.which(argv[0]))
            if executavel:
                return {"tipo": tipo, "sha256": rr.comando_sha256(shlex.join(argv))}
    return None


def ler_fontes(rr, caminho):
    try:
        with open(caminho, "rb") as f:
            brutas = f.read(rr.MAX_OBJETO + 1)
        fontes = rr.carregar_bytes(brutas, rr.MAX_OBJETO)
    except (OSError, rr.ErroJson):
        return {}, None
    return (fontes, rr.sha256_hex(brutas)) if isinstance(fontes, dict) else ({}, None)


def cmd_preflight(a):
    rr = carregar_rr()
    entrada = rr._ler_entrada(a.entrada)
    fontes, digest = ler_fontes(rr, a.fontes)
    falhas = []
    arvore = rr.identidade_arvore(a.wt)
    if arvore != {"head": entrada["head"], "serie": entrada["serie"], "limpa": True}:
        falhas.append({"codigo": "arvore-divergente"})
    if os.path.realpath(a.wt) != git_texto(a.wt, ["rev-parse", "--show-toplevel"]):
        falhas.append({"codigo": "worktree-divergente"})
    if any(entrada.get(k) is not None for k in ("execucao", "nonce", "tentativa", "entrada_sha256")):
        falhas.append({"codigo": "entrada-ja-vinculada"})
    if not pr_corresponde(entrada):
        falhas.append({"codigo": "pr-identidade-indeterminada"})
    for codigo in sorted(rr._codigos_spec(None, entrada, None, entrada["labels"])):
        falhas.append({"codigo": codigo})
    if "spec-aprovada" not in (entrada["labels"] or []):
        falhas.append({"codigo": "aprovacao-ilegivel-ou-ausente"})
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", os.environ.get("CLAUDE_CODE_SESSION_ID", "")) or a.harness != "claude-code":
        falhas.append({"codigo": "leitor-nativo-indisponivel"})
    modos = rr.modalidades_normativas(entrada, a.wt)
    plano = {}
    if not entrada["cas_esperados"] or set(modos) != set(entrada["cas_esperados"]):
        falhas.append({"codigo": "cas-normativos-incompletos"})
    if set(fontes) - set(modos):
        falhas.append({"codigo": "manifesto-ca-desconhecido"})
    for ca in entrada["cas_esperados"]:
        modo = modos.get(ca)
        if modo is None:
            falhas.append({"ca": ca, "codigo": "modalidade-indeterminada"})
            continue
        itens = fontes.get(ca, [])
        provas = [fonte_verificavel(rr, entrada, a.wt, ca, modo, f)
                  for f in itens] if isinstance(itens, list) else []
        if not provas or None in provas:
            falhas.append({"ca": ca, "codigo": "fonte-indisponivel-ou-incompativel"})
        else:
            plano[ca] = {"verificacao": modo, "fontes": provas}
    if not digest:
        falhas.append({"codigo": "manifesto-ilegivel"})
    if rr.procurar_segredo(fontes) or rr.procurar_segredo(entrada):
        falhas.append({"codigo": "prova-confidencialidade"})
    if not falhas:
        entrada["preparo"] = {"harness": a.harness, "fontes_sha256": digest, "cas": plano}
        _gravar_json(a.saida, entrada)
    print(json.dumps({"etapa": "preflight", "pronto": not falhas, "falhas": falhas,
                      "acao": "reservar" if not falhas else "preparar-novamente"}, sort_keys=True))
    return EXIT_FONTE if falhas else EXIT_OK


def entrada_formal(a, rr):
    entrada = rr._ler_entrada(a.entrada)
    if not entrada.get("preparo"):
        raise Falha(EXIT_USO, "entrada sem o preparo formal")
    raiz = rr.raiz_custodia(a.custodia or git_texto(a.wt, ["rev-parse", "--path-format=absolute", "--git-common-dir"]))
    reserva = rr.reserva_por_nonce(raiz, entrada["issue"], entrada["serie"], a.reserva)
    return entrada, reserva


def cmd_vincular(a):
    rr = carregar_rr()
    entrada, reserva = entrada_formal(a, rr)
    if reserva["estado"] != "reservada":
        raise Falha(EXIT_FONTE, "a reserva precisa estar reservada antes do lançamento")
    _, digest = ler_fontes(rr, a.fontes)
    if digest != entrada["preparo"]["fontes_sha256"]:
        raise Falha(EXIT_FONTE, "fontes-divergentes depois do preflight")
    vinculada = rr.vincular_entrada(reserva, entrada)
    if not pr_corresponde(entrada):
        raise Falha(EXIT_FONTE, "pr-identidade-indeterminada depois do preflight")
    aprovacao = montar_aprovacao(a.wt, entrada["projeto"]["repo"], entrada["issue"], entrada["spec"]["caminho"],
                                 Permissoes(entrada["projeto"]["repo"]))
    labels = ler_labels(entrada["projeto"]["repo"], entrada["issue"])
    if (aprovacao != entrada["aprovacao"] or not labels or "spec-aprovada" not in labels):
        raise Falha(EXIT_FONTE, "aprovacao-divergente depois do preflight")
    if rr.identidade_arvore(a.wt) != {"head": entrada["head"], "serie": entrada["serie"], "limpa": True}:
        raise Falha(EXIT_GIT, "arvore-divergente: worktree mudou depois da preparação")
    fd = os.open(a.saida, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
    with os.fdopen(fd, "wb") as f:
        f.write(rr.canonico(vinculada))
    print(json.dumps({"entrada_sha256": rr.sha_objeto(vinculada)}, sort_keys=True))
    return EXIT_OK


def cmd_finalizar(a):
    rr = carregar_rr()
    previa, reserva = entrada_formal(a, rr)
    if reserva["estado"] != "lancada" or rr.sha_objeto(previa) != reserva.get("entrada_sha256"):
        raise Falha(EXIT_FONTE, "entrada-divergente: lançamento de outra entrada")
    ext = ler_json_arquivo(a.execucao)
    execucao = rr.projecao_execucao(ext, reserva)
    if ext["harness"] != previa["preparo"]["harness"]:
        raise Falha(EXIT_FONTE, "execucao-inconsistente: harness divergente")
    arvore = rr.identidade_arvore(a.wt)
    obs = rr.fatos_execucao(ext, arvore, previa["politica_publicacao"], pr_corresponde(previa))
    # A política é uma observação fresca. Em falha de leitura fica local e
    # o hash da entrada julgada permanece recuperável pelo valor anterior.
    politica = None
    try:
        projeto, visibilidade = ler_projeto(previa["projeto"]["repo"])
        if projeto == previa["projeto"]:
            git(a.wt, ["fetch", "-q", "origin"])
            politica = montar_politica(a.wt, visibilidade)
    except Falha:
        pass
    final = dict(previa, execucao=execucao, entrada_sha256=reserva["entrada_sha256"],
                 observacao_execucao=obs, politica_publicacao=politica)
    erros = rr.Erros()
    rr.checar_esquema_entrada(final, erros)
    if erros:
        raise Falha(EXIT_FONTE, f"execucao-inconsistente: {', '.join(erros.codigos())}")
    _gravar_json(a.saida, final)
    return EXIT_OK


# ---------------------------------------------------------------------------
# decide (D11, D25, D30): decisão da coordenação por modo e tipo de falha
# ---------------------------------------------------------------------------

MODOS = ("desligado", "sombra", "concordancia")
ESTADOS_PUT = ("valido", "julgamento-invalido", "malformado", "versao-desconhecida", "parcial")
ESTADOS_SNAPSHOT_OK = ("ok", "ausente-comprovado", "ok-sem-ancora-previa")
# D39: `ok-sem-ancora-previa` é lido (projeção e registro), mas nunca autoriza a concordância
ESTADOS_SNAPSHOT_AUTORIZAVEIS = ("ok", "ausente-comprovado")
ESTADOS_SNAPSHOT_FALHA = ("inacessivel", "corrompido", "reescrito", "ambiguo", "lacuna", "pendente",
                          "desatualizado", "sem-ancora")
# Bloqueios que a regra atual também trata e que seguem o fluxo legado de espera (D11).
BLOQUEIOS_DO_FLUXO_LEGADO = frozenset({"ci-pendente"})
SAIDAS_RESERVA_ABERTA = (3, 6, 7, 8, 10, 11)
MAX_JSON_GATE = 4 * 1024 * 1024
ESCALONAR = ["aplicar-label:escalonado", "comentar"]


def _ler_gate(caminho, saida_gate, entrada, rr):
    """(gate, motivo): o JSON do gate só vale com a saída 0, o formato fechado e a identidade
    coerente com o review_input (D25). Qualquer outra coisa devolve (None, motivo)."""
    if saida_gate is None:
        return None, "gate-saida-desconhecida"
    if saida_gate != 0:
        return None, "gate-saida-diferente-de-0"
    try:
        with open(caminho, "rb") as f:
            dados = f.read(MAX_JSON_GATE + 1)
        gate = rr.carregar_bytes(dados, MAX_JSON_GATE)
    except (OSError, rr.ErroJson):
        return None, "gate-json-ausente-ou-invalido"
    if not isinstance(gate, dict):
        return None, "gate-json-invalido"
    b = gate.get("bloqueios")
    ok = (isinstance(gate.get("pronto_revisao"), bool) and isinstance(b, list)
          and all(isinstance(x, str) for x in b) and isinstance(gate.get("escalonar"), bool))
    if not ok or gate["pronto_revisao"] != (len(b) == 0):
        return None, "gate-json-invalido"
    inteiro = lambda v: isinstance(v, int) and not isinstance(v, bool)
    head, rod, tent, cat = (gate.get(k) for k in ("avaliado_em_head", "rodada", "tentativa", "catalogo_versao"))
    if not (isinstance(head, str) and RE_SHA.match(head) and inteiro(rod) and inteiro(tent) and inteiro(cat)):
        return None, "identidade-insuficiente"
    if not isinstance(entrada, dict):
        return None, "identidade-insuficiente"
    if cat != rr.CATALOGO_VERSAO or (head, rod, tent) != (entrada.get("head"), entrada.get("rodada"),
                                                           entrada.get("tentativa")):
        return None, "identidade-incoerente"
    # vinculação (262.3): o gate e o decide usam a mesma entrada, provada pelo SHA-256 canônico
    # que o gate registra; entrada divergente, ou gate sem a identidade, nunca vale
    esh = gate.get("entrada_sha256")
    if not (isinstance(esh, str) and re.fullmatch(r"[0-9a-f]{64}", esh)):
        return None, "entrada-do-gate-sem-identidade"
    if esh != rr.sha256_hex(rr.canonico(entrada)):
        return None, "entrada-divergente-do-gate"
    return gate, None


def decidir(modo, put_saida, gate_arq, gate_saida, regra_atual, entrada, put_estado, registrado,
            invalidas, snapshot, continuidade, politica_ok, sanitizacao_ok, apos_label):
    rr = carregar_rr()
    gate, motivo_gate = _ler_gate(gate_arq, gate_saida, entrada, rr)
    codigos = sorted(gate["bloqueios"]) if gate else []
    saida = {"acao": None, "efeitos_legado": [], "motivo": None, "publicar": False,
             "escalonar": False, "rodada_nova": False, "autoriza": False, "registro": [],
             "divergencia": None, "licao": None}

    def fim(acao, motivo, efeitos=(), escalonar=False, registro=(), licao=None, autoriza=False):
        saida.update({"acao": acao, "motivo": motivo, "escalonar": escalonar, "licao": licao,
                      "registro": list(registro)})
        # só a concordância tem efeitos no legado; `sombra` e `desligado` nunca (D11)
        saida["efeitos_legado"] = list(efeitos) if modo == "concordancia" else []
        saida["autoriza"] = bool(autoriza and modo == "concordancia")
        return saida

    if modo == "desligado":
        return fim("nao-chamar-o-nucleo", "modo-desligado")

    # --- política e sanitização: nunca publicam (D17), em nenhum modo ---------------------
    if not politica_ok or not sanitizacao_ok:
        causa = "politica-indeterminada" if not politica_ok else "sanitizacao-indeterminada"
        if modo == "sombra":
            return fim("registrar-indisponivel", causa, registro=[f"**Núcleo (sombra):** indisponível — {causa}"])
        return fim("sem-pronto-revisao", causa, efeitos=["comentar"])
    # a projeção só pode sair com o put concluído, o histórico verificado e a política em ordem
    saida["publicar"] = put_saida == 0 and snapshot in ESTADOS_SNAPSHOT_OK

    # --- sombra: observa e registra, sem autoridade --------------------------------------
    if modo == "sombra":
        if snapshot not in ESTADOS_SNAPSHOT_OK:
            saida["publicar"] = False
            return fim("registrar-indisponivel", f"snapshot-{snapshot}",
                       registro=[f"**Núcleo (sombra):** indisponível — {snapshot}"])
        if put_saida != 0:
            aberta = put_saida in SAIDAS_RESERVA_ABERTA or (put_saida == 5 and not registrado)
            return fim("registrar-codigo", f"put-{put_saida}" + ("-registro-minimo" if put_saida == 5 and registrado else ""),
                       registro=[f"**Núcleo (sombra):** store put saiu com {put_saida}"
                                 + ("; a reserva fica aberta" if aberta else "")])
        if put_estado != "valido":
            return fim("registrar-tentativa-invalida", f"put-{put_estado}",
                       registro=[f"**Núcleo (sombra):** tentativa {put_estado} registrada; "
                                 "o legado segue sem repetir o julgador"])
        if gate is None:
            return fim("registrar-indisponivel", motivo_gate,
                       registro=[f"**Núcleo (sombra):** indisponível — {motivo_gate}"])
        saida["divergencia"] = gate["pronto_revisao"] != (regra_atual == "pronto")
        reg = "pronto" if gate["pronto_revisao"] else ", ".join(codigos)
        return fim("registrar-gate", "gate-bloqueado" if codigos else "gate-pronto",
                   registro=[f"**Gate (sombra):** {reg}"]
                   + (["divergência com a regra atual"] if saida["divergencia"] else [])
                   + (["continuidade inicial sem prova histórica (D39)"] if snapshot == "ok-sem-ancora-previa" else []))

    # --- concordância: falha fechada -----------------------------------------------------
    if snapshot not in ESTADOS_SNAPSHOT_OK:
        saida["publicar"] = False
        return fim("escalonar", f"snapshot-{snapshot}", ESCALONAR, True)
    if snapshot not in ESTADOS_SNAPSHOT_AUTORIZAVEIS:
        # D39: a âncora começou sem prova histórica; nem a continuidade declarada a supre
        saida["publicar"] = False
        return fim("escalonar", "continuidade-inicial-sem-prova", ESCALONAR, True)
    if continuidade != "comprovada":
        # D30: sem continuidade comprovável nenhum runner opera em concordância
        saida["publicar"] = False
        return fim("escalonar", "continuidade-incerta", ESCALONAR, True)
    if put_saida == 5 and registrado:
        saida["publicar"] = False
        return fim("escalonar", "put-5-registro-minimo", ESCALONAR + ["contar-nas-transicoes"], True)
    if put_saida != 0:
        base = "reserva-aberta" if (put_saida in SAIDAS_RESERVA_ABERTA or put_saida == 5) else "put-nao-autorizado"
        return fim("escalonar", f"{base}-{put_saida}", ESCALONAR, True)
    if put_estado != "valido":
        if invalidas >= 2:
            return fim("escalonar", f"{put_estado}-pela-2a-vez", ESCALONAR, True)
        return fim("repetir-na-mesma-rodada", f"{put_estado}-1a-vez", ["repetir-julgador-mesma-rodada"])
    if gate is None:
        return fim("escalonar", motivo_gate, ESCALONAR, True)
    if apos_label == "divergente":
        return fim("compensar-remover-pronto-revisao", "divergencia-depois-da-label",
                   ["remover-label:pronto-revisao", "comentar"])
    if gate["bloqueios"]:
        if gate["escalonar"] or "limite-correcoes" in codigos:
            return fim("escalonar", "limite-correcoes", ESCALONAR, True, licao="achado-pendente")
        if set(codigos) <= BLOQUEIOS_DO_FLUXO_LEGADO:
            return fim("aguardar-fluxo-legado", "bloqueio-tratado-pela-regra-atual:" + ",".join(codigos))
        return fim("escalonar", "gate-bloqueado:" + ",".join(codigos), ESCALONAR, True)
    if regra_atual != "pronto":
        return fim("sem-pronto-revisao", "regra-atual-nao-concorda", ["comentar"])
    if not rr.evidencia_completa(((entrada or {}).get("execucao") or {}).get("evidencia"), entrada):
        # D40: fonte, id e status não bastam; sem a referência vinculada, não autoriza
        return fim("escalonar", "execucao-sem-evidencia-vinculada", ESCALONAR, True)
    if not entrada.get("preparo") or not entrada.get("entrada_sha256"):
        return fim("escalonar", "entrada-sem-vinculo-formal", ESCALONAR, True)
    if (entrada.get("observacao_execucao") or {}).get("sintetica") is not False:
        return fim("escalonar", "execucao-sintetica-ou-indeterminada", ESCALONAR, True)
    return fim("permitir-pronto-revisao", "gate-e-regra-atual-concordam", ["aplicar-label:pronto-revisao"],
               registro=["revalidar o head imediatamente antes e depois da aplicação (D18)"], autoriza=True)


def cmd_decide(a):
    entrada = None
    if a.entrada:
        try:
            with open(a.entrada, "rb") as f:
                entrada = json.loads(f.read(MAX_JSON_GATE))
        except (OSError, ValueError):
            entrada = None
    res = decidir(a.modo, a.put_saida, a.gate, a.gate_saida, a.regra_atual, entrada, a.put_estado,
                  a.put_registrado == "sim", a.invalidas_seguidas, a.snapshot_estado, a.continuidade,
                  a.politica == "ok", a.sanitizacao == "ok", a.apos_label)
    print(json.dumps(res, ensure_ascii=False, sort_keys=True, indent=2))
    return EXIT_OK


# ---------------------------------------------------------------------------
# Coordenação da 262.3: modo, observação fresca, janela da label (D18) e base (CA23)
# ---------------------------------------------------------------------------

ARQUIVO_MODO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "skills", "revisar", "modo-gate.txt")
LABELS_IMPEDITIVAS = ("escalonado", "acao-externa", "precisa-info")


def ler_modo(caminho=None):
    """O modo do gate (`skills/revisar/modo-gate.txt`): só `desligado`, `sombra` ou `concordancia`,
    numa linha. Qualquer outra coisa é None: quem chama trata como `desligado` (o legado decide)."""
    try:
        with open(caminho or ARQUIVO_MODO, "rb") as f:
            dados = f.read(65)
    except OSError:
        return None
    m = re.fullmatch(rb"(desligado|sombra|concordancia)\n?", dados)
    return m.group(1).decode() if m else None


def cmd_modo(a):
    modo = ler_modo(a.arquivo)
    if modo is None:
        say("modo-gate.txt ausente ou inválido: só desligado, sombra ou concordancia; trate como desligado")
        return EXIT_FONTE
    print(modo)
    return EXIT_OK


def ler_head_pr(repo, pr):
    bruto = gh_bruto(["pr", "view", str(pr), "--json", "headRefOid", "-R", repo])
    try:
        dados = json.loads(bruto) if bruto else None
    except ValueError:
        return None
    h = dados.get("headRefOid") if isinstance(dados, dict) else None
    return h if isinstance(h, str) and RE_SHA.match(h) else None


def observar_de_novo(wt, entrada):
    """O review_input revalidado (D18, passo 7 do fluxo): a entrada julgada, com só a observação
    fresca relida agora (base, CI, pedidos, labels, ponteiros, política e a `aprovacao`, que pega
    a revogação). Os campos do julgamento, inclusive o `spec_aprovada` (D20), não mudam."""
    mod = carregar_rr()
    repo, issue, pr = entrada["projeto"]["repo"], entrada["issue"], entrada["pr"]
    if git_texto(wt, ["rev-parse", "HEAD"]) != entrada["head"]:
        raise Falha(EXIT_GIT, "a worktree não está no head julgado")
    projeto, visib = ler_projeto(repo)
    if projeto["repo_id"] != entrada["projeto"]["repo_id"]:
        raise Falha(EXIT_FONTE, "o repositório mudou de identidade desde o julgamento")
    nova = json.loads(json.dumps(entrada))
    if entrada.get("preparo") and not pr_corresponde(entrada):
        raise Falha(EXIT_FONTE, "pr-identidade-indeterminada na releitura")
    nova["base"] = ler_base(wt, entrada["base"]["ref"])
    nova["ci"] = montar_ci(wt, repo, entrada["head"])
    itens = coletar_pr(repo, pr) if pr is not None else None
    ancoras = ancoras_do_pr(itens) if itens is not None else []
    nova["pedidos_pendentes"] = contar_pedidos_pendentes(itens, ancoras) if itens is not None else None
    nova["labels"] = ler_labels(repo, issue)
    nova["ponteiros_publicados"] = ler_ponteiros(repo, issue, pr)
    nova["aprovacao"] = montar_aprovacao(wt, repo, issue, entrada["spec"]["caminho"], Permissoes(repo))
    nova["politica_publicacao"] = montar_politica(wt, visib)
    erros = mod.Erros()
    mod.checar_esquema_entrada(nova, erros)
    if erros:
        raise Falha(EXIT_FONTE, "o review_input revalidado não passa no esquema")
    return nova


def _gravar_json(caminho, obj):
    with open(caminho, "x", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def cmd_refresh(a):
    entrada = ler_json_arquivo(a.entrada)
    if not isinstance(entrada, dict) or entrada.get("kind") != "review_input":
        raise Falha(EXIT_USO, "--entrada não é um review_input")
    _gravar_json(a.saida, observar_de_novo(os.path.abspath(a.wt), entrada))
    print(json.dumps({"saida": a.saida}, ensure_ascii=False))
    return EXIT_OK


def _rodar_rr(mod, argv):
    """Roda um subcomando do review-result.py em processo: (código, stdout)."""
    import contextlib
    import io
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            rc = mod.main(argv)
        except SystemExit as e:
            rc = e.code if isinstance(e.code, int) else EXIT_USO
    return rc, out.getvalue()


def verificar_depois(wt, repo, issue, pr, head_autorizado, caminho_spec):
    """Passo 3 de D18: relê o head, as labels, os pedidos e a aprovação. Devolve os motivos de
    divergência (lista vazia: convergente). Uma leitura que falha é divergência."""
    motivos = []
    head = ler_head_pr(repo, pr)
    if head != head_autorizado:
        motivos.append("head-mudou" if head else "head-ilegivel")
    labels = ler_labels(repo, issue, todas=True)
    if labels is None:
        motivos.append("labels-ilegiveis")
    else:
        motivos += [f"label-{x}" for x in LABELS_IMPEDITIVAS if x in labels]
        if "spec-aprovada" not in labels:
            motivos.append("sem-spec-aprovada")
    itens = coletar_pr(repo, pr)
    if itens is None:
        motivos.append("pedidos-ilegiveis")
    elif contar_pedidos_pendentes(itens, ancoras_do_pr(itens)):
        motivos.append("pedido-novo")
    aprov = montar_aprovacao(wt, repo, issue, caminho_spec, Permissoes(repo))
    if not aprov or not aprov.get("evento") or aprov.get("revogada") is not False or aprov.get("substituida"):
        motivos.append("aprovacao-revogada-ou-substituida")
    return motivos


def janela_da_label(a):
    """D18 em `concordancia`: revalidação imediatamente anterior (observação fresca, snapshot
    novo, gate e decide sobre a mesma entrada), aplicação, verificação imediatamente posterior e
    compensação. Em `sombra` e `desligado` não há janela: o núcleo nunca aplica nem remove label."""
    registro = {"modo": a.modo, "acao": None, "motivo": None, "head_autorizado": None, "instante": None,
                "decisao": None, "verificacao": [], "compensacao": None}
    if a.modo != "concordancia":
        registro.update(acao="sem-janela", motivo=f"modo-{a.modo}")
        return registro
    mod = carregar_rr()
    wt = os.path.abspath(a.wt)
    entrada = ler_json_arquivo(a.entrada)
    if not isinstance(entrada, dict) or entrada.get("kind") != "review_input":
        raise Falha(EXIT_USO, "--entrada não é um review_input")
    os.makedirs(a.dir, mode=0o700, exist_ok=True)
    repo, issue, pr = entrada["projeto"]["repo"], entrada["issue"], entrada["pr"]
    # 1. revalidação: observação fresca, snapshot novo, gate e decide sobre a mesma entrada
    try:
        nova = observar_de_novo(wt, entrada)
    except Falha as f:
        registro.update(acao="bloqueado", motivo=f"revalidacao-indisponivel: {f.motivo}")
        return registro
    arq_ent = os.path.join(a.dir, "entrada-revalidada.json")
    _gravar_json(arq_ent, nova)
    snap = os.path.join(a.dir, "snapshot-revalidado")
    argv = ["store", "snapshot", "--custodia", a.custodia, "--issue", str(issue), "--serie", entrada["serie"],
            "--saida", snap] + (["--remoto", a.remoto] if a.remoto else [])
    rc_snap, out_snap = _rodar_rr(mod, argv)
    try:
        estado_snap = json.loads(out_snap).get("estado")
    except ValueError:
        estado_snap = None
    if estado_snap not in ESTADOS_SNAPSHOT_OK + ESTADOS_SNAPSHOT_FALHA:
        estado_snap = "inacessivel"
    arq_gate = os.path.join(a.dir, "gate-revalidado.json")
    rc_gate = None
    if estado_snap in ESTADOS_SNAPSHOT_OK:
        rc_gate, out_gate = _rodar_rr(mod, ["gate", "--snapshot", snap, "--custodia", a.custodia, "--repo", wt,
                                            "--resultado", a.resultado, "--entrada", arq_ent])
        with open(arq_gate, "w", encoding="utf-8") as f:
            f.write(out_gate)
    dec = decidir(a.modo, a.put_saida, arq_gate, rc_gate, a.regra_atual, nova, a.put_estado, False, 1,
                  estado_snap, a.continuidade, a.politica == "ok", a.sanitizacao == "ok", "convergente")
    registro["decisao"] = dec
    if dec["acao"] != "permitir-pronto-revisao":
        registro.update(acao="bloqueado", motivo=dec["motivo"])
        return registro
    with open(arq_gate, "rb") as f:
        gate = json.loads(f.read())
    head_pr = ler_head_pr(repo, pr)
    if head_pr is None or head_pr != gate["avaliado_em_head"]:
        registro.update(acao="bloqueado", motivo="head-relido-diferente-do-avaliado")
        return registro
    # 2. aplicação
    if gh_bruto(["api", f"repos/{repo}/issues/{issue}/labels", "--method", "POST",
                 "-f", "labels[]=pronto-revisao"]) is None:
        registro.update(acao="bloqueado", motivo="aplicacao-falhou")
        return registro
    registro["head_autorizado"] = head_pr
    registro["instante"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # 3. verificação imediatamente posterior
    motivos = verificar_depois(wt, repo, issue, pr, head_pr, entrada["spec"]["caminho"])
    registro["verificacao"] = motivos
    if not motivos:
        registro.update(acao="aplicado", motivo="gate-e-regra-atual-concordam")
        return registro
    # 4. compensação: remove a label; o comentário com o motivo é da skill (corpo por arquivo)
    comp = decidir(a.modo, a.put_saida, arq_gate, rc_gate, a.regra_atual, nova, a.put_estado, False, 1,
                   estado_snap, a.continuidade, a.politica == "ok", a.sanitizacao == "ok", "divergente")
    removida = gh_bruto(["api", f"repos/{repo}/issues/{issue}/labels/pronto-revisao", "--method", "DELETE"]) is not None
    registro["compensacao"] = {"efeitos": comp["efeitos_legado"], "label_removida": removida}
    registro.update(acao="compensado" if removida else "compensacao-falhou",
                    motivo="divergencia-depois-da-label: " + ",".join(motivos))
    return registro


def cmd_janela(a):
    print(json.dumps(janela_da_label(a), ensure_ascii=False, sort_keys=True, indent=2))
    return EXIT_OK


ACAO_LEGADA_BASE = {"em-dia": "liberar", "atras-sem-sobreposicao": "liberar",
                    "sobreposicao": "merge-sem-nova-rodada-do-revisor",
                    "conflito": "merge-com-nova-rodada-do-revisor"}


def decidir_base(modo, drift):
    """CA23: a ação da coordenação para a linha do `base-drift.sh`. Em `concordancia`, depois do
    merge da base, nova rodada completa sobre o head do merge, com `motivo_rodada: base`, que não
    conta como correção pelos fatos (CA9 da SPEC-134; o merge com resolução de conflito conta pelos
    fatos do diff). Em `sombra`, vale a regra atual, e a divergência fica registrada."""
    tipo = drift.split()[0] if isinstance(drift, str) and drift.split() else None
    saida = {"modo": modo, "drift": tipo, "acao": None, "motivo_rodada": None, "conta_como_correcao": None,
             "registro": []}
    if modo == "desligado":
        saida["acao"] = "fluxo-legado"
        return saida
    if tipo not in ACAO_LEGADA_BASE:
        saida["acao"] = "nao-liberar"
        saida["registro"] = ["base indeterminada: sem pronto-revisao"]
        return saida
    nova = tipo in ("sobreposicao", "conflito")
    if modo == "sombra":
        saida["acao"] = ACAO_LEGADA_BASE[tipo]
        if nova:
            saida["registro"] = ["**Gate (sombra):** a concordância faria uma rodada completa nova sobre o head "
                                 "do merge (motivo base); divergência com a regra atual"]
        return saida
    saida["acao"] = "merge-e-nova-rodada-completa" if nova else "liberar"
    if nova:
        saida["motivo_rodada"] = "base"
        saida["conta_como_correcao"] = False if tipo == "sobreposicao" else None
    return saida


def cmd_base(a):
    print(json.dumps(decidir_base(a.modo, a.drift), ensure_ascii=False, sort_keys=True, indent=2))
    return EXIT_OK


# ---------------------------------------------------------------------------
# Produtores das linhas estruturadas (262.3): D36 e D37
# ---------------------------------------------------------------------------

ROTAS_PEDIDO = {"comentario": "repos/{repo}/issues/comments/{id}",
                "linha": "repos/{repo}/pulls/comments/{id}",
                "review": "repos/{repo}/pulls/{pr}/reviews/{id}"}


def linha_processado(repo, pr, tipo, rid, acao, commit):
    """A linha `**Pedido processado:**` (D36), com o SHA-256 do corpo lido agora do GitHub.
    O registro não autoriza nada sozinho: quem abre ciclo é o `build`, pela D14."""
    if not RE_REPO.match(repo or "") or tipo not in ROTAS_PEDIDO or not isinstance(rid, int) or rid < 1:
        raise Falha(EXIT_USO, "processado: repo, tipo ou id inválido")
    if tipo == "review" and not (isinstance(pr, int) and pr > 0):
        raise Falha(EXIT_USO, "processado: review exige --pr")
    if acao == "ajuste" and not (isinstance(commit, str) and RE_SHA.match(commit)):
        raise Falha(EXIT_USO, "processado: ajuste exige o commit da correção")
    if acao != "ajuste" and commit != "-":
        raise Falha(EXIT_USO, f"processado: {acao} vai com commit -")
    obj = gh_objeto(ROTAS_PEDIDO[tipo].format(repo=repo, pr=pr, id=rid))
    if obj is None or obj.get("id") != rid or not isinstance(obj.get("body"), str):
        raise Falha(EXIT_FONTE, f"processado: {tipo}#{rid} indisponível")
    linha = f"**Pedido processado:** {tipo}#{rid} sha256 {sha256_texto(obj['body'])} acao {acao} commit {commit}"
    assert RE_PROCESSADO.match(linha)
    return linha


def linha_ponteiro(custodia, put, issue, serie):
    """A linha `**Review Result:** <caminho> (sha256 <hash>, local|publicado)` (CA22, D12), do
    envelope que o `store put` gravou: o hash é o SHA-256 canônico do envelope relido da custódia,
    nunca o declarado. O caminho é o publicado na `fabrica-revisoes` ou, sem publicação, o local."""
    mod = carregar_rr()
    local = put.get("local") if isinstance(put, dict) else None
    m = re.fullmatch(r"(local|origem-[0-9a-f]{16})/(r[0-9]{3}-t[0-9]{3}-(?:[0-9a-f]{40}|[0-9a-f]{64})\.json)", local or "")
    if not m or not isinstance(put.get("tentativa"), int):
        raise Falha(EXIT_USO, "ponteiro: --put não é a saída de um store put concluído")
    try:
        envs = mod.ler_locais(mod.raiz_custodia(custodia), issue, serie, m.group(1))
    except mod.Falha as f:
        raise Falha(EXIT_FONTE, f"ponteiro: custódia ilegível: {f.motivo}")
    alvo = [e for e in envs if mod._nome_local(e) == m.group(2)]
    if len(alvo) != 1:
        raise Falha(EXIT_FONTE, "ponteiro: o envelope do put não está na custódia")
    sha = mod.sha256_hex(mod.canonico(alvo[0]))
    publicado = put.get("publicado") is True
    caminho = put.get("caminho") if publicado else local
    if not isinstance(caminho, str) or not caminho:
        raise Falha(EXIT_USO, "ponteiro: publicado sem caminho")
    linha = f"**Review Result:** {caminho} (sha256 {sha}, {'publicado' if publicado else 'local'})"
    assert RE_PONTEIRO.match(linha)
    return linha


def cmd_ponteiro(a):
    put = ler_json_arquivo(a.put)
    print(linha_ponteiro(a.custodia, put, a.issue, a.serie))
    return EXIT_OK


def cmd_processado(a):
    print(linha_processado(a.repo, a.pr, a.tipo, a.id, a.acao, a.commit))
    return EXIT_OK


def linhas_identidade_spec(wt, repo, caminho):
    """As linhas `**Commit:**`, `**Blob:**` e `**Permalink:**` do comentário `fabrica:spec`
    (D37), do commit publicado da branch. Recusa a árvore suja na spec e o commit não publicado:
    a identidade citada é sempre a que está no remoto."""
    if not RE_REPO.match(repo or "") or not re.match(r"^specs/[A-Za-z0-9._/-]+\.md$", caminho or ""):
        raise Falha(EXIT_USO, "identidade-spec: repo ou caminho da spec inválido")
    commit = git_texto(wt, ["rev-parse", "--verify", "HEAD^{commit}"])
    if git_texto(wt, ["status", "--porcelain=v1", "--", caminho]):
        raise Falha(EXIT_GIT, "identidade-spec: a spec tem mudança sem commit")
    remoto = git_opcional(wt, ["rev-parse", "--verify", "-q", "@{upstream}^{commit}"])
    if remoto is None or remoto.decode().strip() != commit:
        raise Falha(EXIT_GIT, "identidade-spec: o commit da spec ainda não foi enviado (push) para a branch remota")
    blob = git_opcional(wt, ["rev-parse", "--verify", "-q", f"{commit}:{caminho}"])
    if blob is None:
        raise Falha(EXIT_GIT, "identidade-spec: a spec não existe no commit")
    blob = blob.decode().strip()
    linhas = [f"**Commit:** `{commit}`", f"**Blob:** `{blob}`",
              f"**Permalink:** https://github.com/{repo}/blob/{commit}/{caminho}"]
    corpo = "\n".join(linhas)
    assert (RE_COMMIT_CITADO.search(corpo).group(1), RE_BLOB_CITADO.search(corpo).group(1),
            RE_PERMALINK.search(corpo).group(1)) == (commit, blob, commit)
    return linhas


def cmd_identidade_spec(a):
    print("\n".join(linhas_identidade_spec(a.wt, a.repo, a.caminho)))
    return EXIT_OK


def main(argv=None):
    p = argparse.ArgumentParser(prog="review-input.py", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--issue", type=int, required=True)
    b.add_argument("--wt", required=True)
    b.add_argument("--saida", required=True)
    b.add_argument("--pr", type=int)
    b.add_argument("--repo")
    b.add_argument("--custodia")
    b.add_argument("--remoto")
    b.add_argument("--reserva")
    b.add_argument("--rodada", type=int)
    b.add_argument("--motivo-rodada", choices=MOTIVOS)
    b.add_argument("--execucao")
    b.add_argument("--ambiente")
    b.add_argument("--verificacoes")
    b.add_argument("--arvore-antes")
    b.add_argument("--temporario", action="append")
    b.add_argument("--spec-caminho")
    b.add_argument("--dod-caminho")
    b.add_argument("--base", default="origin/main")
    pf = sub.add_parser("preflight")
    pf.add_argument("--entrada", required=True)
    pf.add_argument("--fontes", required=True)
    pf.add_argument("--harness", required=True, choices=("claude-code", "opencode", "antigravity", "binario", "codex"))
    pf.add_argument("--wt", required=True)
    pf.add_argument("--saida", required=True)
    for nome in ("vincular", "finalizar"):
        etapa = sub.add_parser(nome)
        etapa.add_argument("--entrada", required=True)
        etapa.add_argument("--wt", required=True)
        etapa.add_argument("--saida", required=True)
        etapa.add_argument("--reserva", required=True)
        etapa.add_argument("--custodia")
        if nome == "finalizar":
            etapa.add_argument("--execucao", required=True)
        else:
            etapa.add_argument("--fontes", required=True)
    d = sub.add_parser("decide")
    d.add_argument("--put-saida", type=int, required=True)
    d.add_argument("--gate", required=True)
    d.add_argument("--gate-saida", type=int)
    d.add_argument("--modo", choices=MODOS, required=True)
    d.add_argument("--regra-atual", choices=("pronto", "nao"), required=True)
    d.add_argument("--entrada")
    d.add_argument("--put-estado", choices=ESTADOS_PUT, default="valido")
    d.add_argument("--put-registrado", choices=("sim", "nao"), default="nao")
    d.add_argument("--invalidas-seguidas", type=int, default=1)
    d.add_argument("--snapshot-estado", choices=ESTADOS_SNAPSHOT_OK + ESTADOS_SNAPSHOT_FALHA, default="ok")
    d.add_argument("--continuidade", choices=("comprovada", "incerta"), default="incerta")
    d.add_argument("--politica", choices=("ok", "indeterminada"), default="ok")
    d.add_argument("--sanitizacao", choices=("ok", "falha"), default="ok")
    d.add_argument("--apos-label", choices=("convergente", "divergente"), default="convergente")
    pp = sub.add_parser("processado")
    pp.add_argument("--repo", required=True)
    pp.add_argument("--pr", type=int)
    pp.add_argument("--tipo", choices=tuple(ROTAS_PEDIDO), required=True)
    pp.add_argument("--id", type=int, required=True)
    pp.add_argument("--acao", choices=("ajuste", "nao-procede", "mudanca-de-escopo"), required=True)
    pp.add_argument("--commit", required=True)
    mo = sub.add_parser("modo")
    mo.add_argument("--arquivo")
    rf = sub.add_parser("refresh")
    rf.add_argument("--entrada", required=True)
    rf.add_argument("--wt", required=True)
    rf.add_argument("--saida", required=True)
    jn = sub.add_parser("janela")
    jn.add_argument("--modo", choices=MODOS, required=True)
    jn.add_argument("--entrada", required=True)
    jn.add_argument("--wt", required=True)
    jn.add_argument("--custodia", required=True)
    jn.add_argument("--resultado", required=True)
    jn.add_argument("--dir", required=True)
    jn.add_argument("--remoto")
    jn.add_argument("--regra-atual", choices=("pronto", "nao"), required=True)
    jn.add_argument("--put-saida", type=int, default=0)
    jn.add_argument("--put-estado", choices=ESTADOS_PUT, default="valido")
    jn.add_argument("--continuidade", choices=("comprovada", "incerta"), default="incerta")
    jn.add_argument("--politica", choices=("ok", "indeterminada"), default="ok")
    jn.add_argument("--sanitizacao", choices=("ok", "falha"), default="ok")
    ba = sub.add_parser("base")
    ba.add_argument("--modo", choices=MODOS, required=True)
    ba.add_argument("--drift", required=True)
    po = sub.add_parser("ponteiro")
    po.add_argument("--put", required=True)
    po.add_argument("--custodia", required=True)
    po.add_argument("--issue", type=int, required=True)
    po.add_argument("--serie", required=True)
    isp = sub.add_parser("identidade-spec")
    isp.add_argument("--wt", required=True)
    isp.add_argument("--repo", required=True)
    isp.add_argument("--caminho", required=True)
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return EXIT_USO if e.code else EXIT_OK
    try:
        return {"build": cmd_build, "preflight": cmd_preflight, "vincular": cmd_vincular, "finalizar": cmd_finalizar,
                "decide": cmd_decide, "processado": cmd_processado,
                "identidade-spec": cmd_identidade_spec, "modo": cmd_modo, "refresh": cmd_refresh,
                "janela": cmd_janela, "base": cmd_base, "ponteiro": cmd_ponteiro}[a.cmd](a)
    except Falha as f:
        say(f.motivo)
        return f.codigo
    except carregar_rr().Falha as f:
        say(f.motivo)
        return f.codigo
    except OSError:
        say("arquivo local indisponível ou destino já existente")
        return EXIT_FONTE


if __name__ == "__main__":
    sys.exit(main())
