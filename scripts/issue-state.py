#!/usr/bin/env python3
"""Leitor do estado de uma issue da fábrica (SPEC-107, ADR 0017).

Reproduz a tabela de estados de skills/status/estados.md, de cima para baixo.
A tabela e este programa mudam no mesmo PR. Código puro, sem rede: a coleta é
do scripts/dispatch.sh, com o gh.

Uso:
    issue-state.py branch <issue.json>
        A entrada é a saída de `gh issue view <nº> --json state,labels,comments`.
        Imprime a branch da issue (regra da "spec da issue" de estados.md) ou
        nada.
    issue-state.py state <pacote.json>
        O pacote é {"issue": <gh issue view>, "acao": <linha do acao-status.py
        ou null>, "prs": <gh pr list --json ... ou null se desconhecido>}. Imprime uma linha:

        linha=<1|1a|1b|2…13|-> etapa=<triagem|spec|implementar|revisar|-> quem=<agente|usuario> inconsistencia=<código|->

        `linha=-` é uma issue que não cai em nenhuma linha da tabela (por
        exemplo, o PR da branch já mergeado com a issue aberta); ela é tratada
        como estado do usuário. Com inconsistência, `quem=usuario` e `etapa=-`.

    issue-state.py spec-identity <nº> <dono/repo>
        Imprime a identidade em Markdown da SPEC publicada na branch atual.
    issue-state.py spec-approved <nº> <issue.json> <timeline.json>
        Confere a aprovação e a identidade da SPEC na worktree da issue.
    issue-state.py pr <lista.json>
        Imprime o número do PR inequívoco ou nada se a lista estiver vazia.
        Sai com 2 quando a associação é ambígua ou a consulta é inconclusiva.

Arquivo ausente ou JSON inválido sai com código 2, como o acao-status.py.
"""
import json
import re
import subprocess
import sys
from datetime import datetime, timezone

AGENT_STAGES = ("triagem", "spec", "implementar", "revisar", "backlog", "lancamento")
# Sem diferenciar maiúsculas, como o startsWith do filtro do GitHub (#205). O re.ASCII
# evita que letras como "ſ" casem com "s".
MARKER_FLAGS = re.I | re.ASCII
AGENT = re.compile(r"^<!-- fabrica:(?:(" + "|".join(AGENT_STAGES) + r")(?:\s|-->)|(acao))", MARKER_FLAGS)
IGNORED = re.compile(r"^<!-- fabrica:(?:licao|dispatcher|backlog par-recusado)", MARKER_FLAGS)
BRANCH = re.compile(r"^\*\*Branch:\*\*\s*`?([A-Za-z0-9._/-]+)`?\s*$", re.M)
SHORTCUT = re.compile(r"^\*\*Atalho:\*\*\s*sim\b", re.M)
READ_UNTIL = re.compile(r"^\*\*Pedidos lidos até:\*\*\s*`?([0-9T:+.Z-]+)`?", re.M)
REVIEWED_HEAD = re.compile(r"^\*\*Head revisado:\*\*[ \t]+`([0-9a-f]{40}|[0-9a-f]{64})`[ \t]*$", re.M)
OID = r"(?:[0-9a-f]{40}|[0-9a-f]{64})"
ACAO = re.compile(r"^estado=(\S+) etapa=(\S+)")
OLDEST = datetime.min.replace(tzinfo=timezone.utc)

CI_CONCLUSIONS = {"FAILURE", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE"}
CI_STATES = {"FAILURE", "ERROR"}
ACAO_INCONSISTENT = {
    "sem-comentario": "acao-sem-comentario",
    "sem-itens": "acao-sem-itens",
    "etapa-invalida": "acao-etapa-invalida",
}
USER_LINES = {"1", "1a", "3", "7", "9", "13", "-"}


def when(value):
    """Instante ISO 8601 em datetime com fuso; None se faltar ou for inválido."""
    if not value or not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def kind(body):
    """Classifica um corpo: ('agente', etapa), ('ignorado', None) ou ('usuario', None)."""
    text = body or ""  # sem lstrip: o filtro do GitHub (startsWith) também não tira espaços (SPEC-107, CA7)
    first = text.splitlines()[0] if text else ""
    if IGNORED.match(first):
        return "ignorado", None
    match = AGENT.match(first)
    if match:
        return "agente", (match.group(1) or match.group(2)).lower()
    return "usuario", None


def classify(comments):
    """Comentários com tipo, etapa e instante, em ordem de criação."""
    items = []
    for c in comments or []:
        if not isinstance(c, dict):
            continue
        k, stage = kind(c.get("body"))
        items.append({"kind": k, "stage": stage, "at": when(c.get("createdAt")), "body": c.get("body") or ""})
    items.sort(key=lambda c: c["at"] or OLDEST)
    return items


def last(items, *stages):
    """Último comentário do agente com uma das etapas."""
    found = [c for c in items if c["kind"] == "agente" and c["stage"] in stages and c["at"]]
    return found[-1] if found else None


def new_reply(items, marker):
    """Há comentário do usuário estritamente posterior ao marcador?"""
    if marker is None:
        return False
    return any(c["kind"] == "usuario" and c["at"] and c["at"] > marker["at"] for c in items)


def spec_source(items):
    """Comentário da spec da issue pela regra de estados.md, ou None."""
    spec = last(items, "spec")
    if spec:
        return spec
    triage = last(items, "triagem")
    if triage and SHORTCUT.search(triage["body"]):
        return triage
    return None


def branch_of(issue):
    source = spec_source(classify(issue.get("comments")))
    if not source:
        return ""
    match = BRANCH.search(source["body"])
    return match.group(1) if match else ""


def git(*args):
    return subprocess.check_output(["git", *args], stderr=subprocess.DEVNULL)


def git_text(*args):
    return git(*args).decode().strip()


def spec_blob(commit, path):
    entry = git_text("ls-tree", commit, "--", path)
    if not entry.startswith(("100644 blob ", "100755 blob ")):
        raise ValueError("a SPEC precisa ser um arquivo regular no commit")
    return entry.split()[2]


def spec_identity(number, repo):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("repositório inválido")
    path = f"specs/SPEC-{number}.md"
    branch = git_text("symbolic-ref", "--short", "HEAD")
    head = git_text("rev-parse", "--verify", "HEAD^{commit}")
    if head != git_text("rev-parse", "--verify", f"refs/remotes/origin/{branch}^{{commit}}"):
        raise ValueError("o commit da SPEC ainda não está em origin")
    if git("status", "--porcelain=v1", "--", path):
        raise ValueError("a SPEC tem mudanças sem commit")
    blob = spec_blob(head, path)
    print(f"**Commit:** `{head}`\n**Blob:** `{blob}`\n"
          f"**Permalink:** https://github.com/{repo}/blob/{head}/{path}")


def marker_field(body, name, pattern):
    values = re.findall(rf"^\*\*{name}:\*\*[ \t]*([^\r\n]*)\r?$", body, re.M)
    if not values:
        return None
    match = re.fullmatch(pattern, values[0].strip())
    if len(values) != 1 or not match:
        raise ValueError(f"campo inválido ou repetido no comentário da SPEC: {name}")
    return match.group(1)


def latest_approval(events):
    latest = None
    for event in events:
        if (event.get("event") in ("labeled", "unlabeled")
                and (event.get("label") or {}).get("name") == "spec-aprovada"):
            stamp = when(event.get("created_at"))
            if stamp is None or (latest and stamp < latest[0]):
                raise ValueError("a ordem dos eventos de aprovação é indeterminada")
            latest = (stamp, event["event"])
    if not latest or latest[1] != "labeled":
        raise ValueError("falta o evento ativo de aprovação da SPEC")
    return latest[0]


def legacy_approval_note(approved, current):
    """Aceita somente a anotação documental que a implementação antiga gravava."""
    marked, count = re.subn(rb"^\*\*Status:\*\* rascunho(?=[ \t]*(?:\xc2\xb7|\r?$))",
                            b"**Status:** aprovada", approved, flags=re.M)
    history = b"\r\n" if b"\r\n" in approved else b"\n"
    if count != 1 or re.findall(rb"^## (.*)$", marked, re.M)[-1:] not in (
            [b"Hist\xc3\xb3rico"], [b"Hist\xc3\xb3rico\r"]):
        return False
    prefix = marked.rstrip(b"\r\n") + history
    return current.startswith(prefix) and bool(re.fullmatch(
        rb"- \d{4}-\d{2}-\d{2}: aprovada\." + history, current[len(prefix):]))


def check_spec_approval(number, issue, pages):
    if issue.get("number") != int(number) or issue.get("state", "").upper() != "OPEN":
        raise ValueError("a resposta não corresponde à issue aberta")
    if not any(label.get("name") == "spec-aprovada" for label in issue.get("labels", [])):
        raise ValueError("falta a label spec-aprovada")
    if any(label.get("name") == "precisa-info" for label in issue["labels"]):
        raise ValueError("a issue ainda tem perguntas em aberto")
    if not isinstance(pages, list) or any(not isinstance(page, list) for page in pages):
        raise ValueError("timeline inválida")
    timeline = [event for page in pages for event in page]
    comments = [
        {"body": event["body"], "createdAt": event["created_at"], "updatedAt": event["updated_at"]}
        for event in timeline if event.get("event") == "commented"
    ]
    source = spec_source(classify(comments))
    if not source:
        raise ValueError("falta o comentário de publicação da SPEC")
    edits = [
        when(c["updatedAt"])
        for c in comments if c.get("body") == source["body"] and when(c.get("createdAt")) == source["at"]
    ]
    if not edits or any(at is None for at in edits):
        raise ValueError("falta a data de edição da publicação da SPEC")
    published = max(source["at"], *edits)
    if latest_approval(timeline) <= published:
        raise ValueError("a SPEC foi publicada ou editada depois da aprovação")
    branch = branch_of({"comments": comments})
    if not branch or git_text("symbolic-ref", "--short", "HEAD") != branch:
        raise ValueError("a worktree está fora da branch indicada na SPEC")
    if source["stage"] == "triagem":
        print("ok spec-curta")
        return

    path = f"specs/SPEC-{number}.md"
    body = source["body"]
    commit = marker_field(body, "Commit", rf"`?({OID})`?")
    permalink = marker_field(body, "Permalink",
                             rf"https://github\.com/[^/\s]+/[^/\s]+/blob/({OID})/{path.replace('.', '[.]')}")
    if commit and permalink and commit != permalink:
        raise ValueError("o commit e o permalink da SPEC divergem")
    commit = commit or permalink
    if not commit:
        raise ValueError("a SPEC precisa de uma referência imutável aprovada")
    git("merge-base", "--is-ancestor", commit, "HEAD")
    approved_blob = spec_blob(commit, path)
    cited_blob = marker_field(body, "Blob", rf"`?({OID})`?")
    if cited_blob and approved_blob != cited_blob:
        raise ValueError("o blob citado diverge do commit da SPEC")
    current_blob = spec_blob("HEAD", path)
    if git("status", "--porcelain=v1", "--", path):
        raise ValueError("a SPEC tem mudanças sem commit")
    if (current_blob != approved_blob
            and not legacy_approval_note(git("cat-file", "blob", approved_blob),
                                         git("cat-file", "blob", current_blob))):
        raise ValueError("o conteúdo da SPEC diverge do aprovado")
    print(f"ok {approved_blob}")


def pick_pr(prs):
    """Prefere um único PR aberto da branch a PRs encerrados."""
    # As consultas nativas pedem até 100 itens. Uma lista no limite pode estar truncada.
    if not isinstance(prs, list) or len(prs) >= 100:
        raise ValueError("pr-consulta-inconclusiva")
    numbers = set()
    candidates = []
    for pr in prs:
        if not isinstance(pr, dict):
            raise ValueError("pr-consulta-inconclusiva")
        number = pr.get("number")
        if (type(number) is not int or number < 1 or number in numbers
                or pr.get("state") not in ("OPEN", "CLOSED", "MERGED")
                or type(pr.get("isCrossRepository", False)) is not bool):
            raise ValueError("pr-consulta-inconclusiva")
        numbers.add(number)
        if not pr.get("isCrossRepository", False):
            candidates.append(pr)
    opened = [pr for pr in candidates if pr["state"] == "OPEN"]
    eligible = opened or candidates
    if len(eligible) > 1:
        raise ValueError("pr-associacao-ambigua")
    return next(iter(eligible), None)


def ci_failing(pr):
    for item in pr.get("statusCheckRollup") or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("conclusion") or "").upper() in CI_CONCLUSIONS:
            return True
        if str(item.get("state") or "").upper() in CI_STATES:
            return True
    return False


def new_request(pr):
    """Pedido novo no PR (linha 11), pelas regras de estados.md."""
    conv = classify(pr.get("comments"))
    anchor = last(conv, "revisar")
    reference = None
    if anchor:
        match = READ_UNTIL.search(anchor["body"])
        reference = (when(match.group(1)) if match else None) or anchor["at"]

    def counts(at):
        return at is not None and (reference is None or at > reference)

    if any(c["kind"] == "usuario" and counts(c["at"]) for c in conv):
        return True
    for r in pr.get("reviews") or []:
        if not isinstance(r, dict):
            continue
        state = str(r.get("state") or "").upper()
        body = (r.get("body") or "").strip()
        if state == "PENDING" or (state == "APPROVED" and not body):
            continue
        if body and kind(body)[0] != "usuario":
            continue
        if counts(when(r.get("submittedAt"))):
            return True
    return False


def evaluate(package):
    """(linha, etapa, quem, inconsistência) do pacote."""
    issue = package.get("issue") or {}
    labels = {l.get("name", "") for l in issue.get("labels") or [] if isinstance(l, dict)}
    items = classify(issue.get("comments"))
    try:
        pr = pick_pr(package.get("prs"))
    except ValueError as problem:
        return "-", "-", "usuario", str(problem)
    pr_open = pr is not None and str(pr.get("state", "")).upper() == "OPEN"

    # Inconsistências que não dependem da linha.
    inconsistency = "-"
    if "spec-aprovada" in labels and spec_source(items) is None:
        inconsistency = "spec-aprovada-sem-spec"
    elif "pronto-revisao" in labels and not pr_open:
        inconsistency = "pronto-revisao-sem-pr"
    elif (pr is not None and not pr_open and not pr.get("mergedAt")
          and str(issue.get("state") or "OPEN").upper() == "OPEN"):
        inconsistency = "pr-fechado-sem-merge"

    def result(lin, stage="-", inc=None):
        inc = inconsistency if inc is None else inc
        if lin in USER_LINES or inc != "-":
            return lin, "-", "usuario", inc
        return lin, stage, "agente", inc

    if "escalonado" in labels:
        return result("1")
    if "acao-externa" in labels:
        match = ACAO.match(package.get("acao") or "")
        state, stage = match.groups() if match else ("sem-comentario", "-")
        if state == "pendente":
            return result("1a")
        if state == "concluida" and stage in ("implementar", "revisar"):
            return result("1b", stage)
        return result("1a", inc=ACAO_INCONSISTENT.get(state, "acao-etapa-invalida"))

    triage = last(items, "triagem")
    spec = last(items, "spec")
    if triage is None:
        return result("2", "triagem")
    if "precisa-info" in labels:
        marker = last(items, "triagem", "spec")
        if not new_reply(items, marker):
            return result("3")
        return result("4", marker["stage"])
    approved = "spec-aprovada" in labels
    ready = "spec-pronta" in labels
    if not ready and not approved and spec is None:
        return result("5", "spec")
    if ready and not approved:
        shortcut = spec is None and SHORTCUT.search(triage["body"]) is not None
        if new_reply(items, spec) or (shortcut and new_reply(items, triage)):
            return result("6", "spec")
        return result("7")
    if approved and pr is None:
        return result("8", "implementar")
    if pr_open:
        if pr.get("isDraft"):
            return result("9")
        if ci_failing(pr):
            return result("10", "revisar")
        if str(pr.get("reviewDecision") or "").upper() == "CHANGES_REQUESTED" or new_request(pr):
            return result("11", "revisar")
        if "pronto-revisao" not in labels:
            return result("12", "revisar")
        head = pr.get("headRefOid")
        if "headRefOid" in pr and (not isinstance(head, str) or re.fullmatch(OID, head) is None):
            return result("-", inc="pr-consulta-inconclusiva")
        anchor = last(classify(pr.get("comments")), "revisar")
        reviewed = REVIEWED_HEAD.search(anchor["body"]) if anchor else None
        if head and (not reviewed or reviewed.group(1) != head):
            return result("12", "revisar")
        return result("13")
    return result("-")


def load(path):
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("a entrada não é um objeto")
    return data


def main(argv):
    if len(argv) >= 2 and argv[1] in ("spec-identity", "spec-approved"):
        try:
            command = argv[1]
            expected = 4 if command == "spec-identity" else 5
            if len(argv) != expected or not re.fullmatch(r"[1-9][0-9]*", argv[2]):
                raise ValueError("use spec-identity <nº> <dono/repo> ou spec-approved <nº> <issue.json> <timeline.json>")
            if command == "spec-identity":
                spec_identity(argv[2], argv[3])
            else:
                with open(argv[4], encoding="utf-8") as timeline:
                    check_spec_approval(argv[2], load(argv[3]), json.load(timeline))
        except (OSError, ValueError, AttributeError, TypeError, KeyError, subprocess.CalledProcessError) as error:
            print(f"issue-state: {error}", file=sys.stderr)
            return 2
        return 0
    if len(argv) != 3 or argv[1] not in ("branch", "state", "pr"):
        print("uso: issue-state.py branch <issue.json> | state <pacote.json> | pr <lista.json>", file=sys.stderr)
        return 2
    try:
        if argv[1] == "pr":
            with open(argv[2], encoding="utf-8") as handle:
                pr = pick_pr(json.load(handle))
            if pr is not None:
                print(pr["number"])
            return 0
        data = load(argv[2])
    except (OSError, ValueError) as error:
        print(f"issue-state: não consegui ler {argv[2]}: {error}", file=sys.stderr)
        return 2
    if argv[1] == "branch":
        branch = branch_of(data)
        if branch:
            print(branch)
        return 0
    print("linha=%s etapa=%s quem=%s inconsistencia=%s" % evaluate(data))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
