#!/usr/bin/env python3
"""Confere fatos da publicação assistida da Fabrica em modo de leitura."""

import contextlib
import hashlib
import json
import os
import re
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = "ftenorio99/fabrica"
REPO_ID = 1437073280
ROOT = Path(__file__).resolve().parent.parent
SHA = re.compile(r"[a-f0-9]{40}")
SHA256 = re.compile(r"[a-f0-9]{64}")
BRANCH = re.compile(r"(?:feat|fix|chore|docs|style|refactor|test|build|ci|perf)/([1-9][0-9]*)-[a-z0-9]+(?:-[a-z0-9]+)*")
CHECKPOINT = re.compile(r"refs/tags/checkpoint/([1-9][0-9]*)-[a-z0-9]+(?:-[a-z0-9]+)*")
VERSION = re.compile(r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}")
UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
RESOURCE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_][A-Za-z0-9_.-]*)*")
APPROVE = "fabrica:aprovo-spec"
MANIFESTS = (".claude-plugin/plugin.json", "codex/plugin.json")
BUILDER = "codex/build-plugin.py"
BUILDER_SHA256 = "be2e22facdec8da0c50c0f8d6c833ee5c1e6d6ab2d4e1d76fac15f00ba886797"
MAX_DATA = 16 * 1024 * 1024
REGULAR_MODES = {"100644", "100755"}


class ObservationError(Exception):
    """Motivo estável que pode sair no recibo."""

    def __init__(self, status, reason):
        super().__init__(reason)
        self.status = status
        self.reason = reason


class CommandError(Exception):
    pass


class OutputLimit(CommandError):
    pass


def require(condition, reason, status="mismatch"):
    if not condition:
        raise ObservationError(status, reason)


def matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def positive(value):
    return type(value) is int and 0 < value <= 2**63 - 1


def utc_timestamp(text):
    if not matches(UTC, text):
        raise ValueError("invalid UTC")
    return datetime.fromisoformat(text[:-1] + "+00:00").timestamp()


def utc_or_none(value):
    try:
        utc_timestamp(value)
    except ValueError:
        return None
    return value


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate field")
    return fields


def decode(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields)


def sha_of_blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def ascii_value(data):
    return data.decode("ascii").strip()


def isolated_env():
    return {
        "PATH": "/usr/local/bin:/usr/bin:/bin", "LC_ALL": "C",
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_OPTIONAL_LOCKS": "0", "GIT_NO_REPLACE_OBJECTS": "1",
        "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0",
    }


def command(argv, *, cwd, env, timeout=15, limit=MAX_DATA, accepted=(0,), data=None):
    if timeout <= 0:
        raise CommandError()
    deadline = time.monotonic() + timeout
    with subprocess.Popen(
        argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL if data is None else subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True,
    ) as process:
        try:
            if data is not None:
                # As entradas do cat-file são listas limitadas de OIDs ou caminhos de árvore.
                process.stdin.write(data)
                process.stdin.close()
            output = bytearray()
            with selectors.DefaultSelector() as ready:
                ready.register(process.stdout, selectors.EVENT_READ)
                while ready.select(max(0, deadline - time.monotonic())):
                    chunk = os.read(process.stdout.fileno(), min(65536, limit + 1 - len(output)))
                    if not chunk:
                        break
                    output.extend(chunk)
                    if len(output) > limit:
                        raise OutputLimit()
                    if time.monotonic() >= deadline:
                        raise CommandError()
                else:
                    raise CommandError()
            code = process.wait(timeout=max(0, deadline - time.monotonic()))
            if code not in accepted:
                raise CommandError(code)
            return code, bytes(output)
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise CommandError() from exc
        finally:
            if process.poll() is None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)


class Tools:
    """Usa programas instalados, com cwd privado e ambiente deliberado."""

    def __init__(self, scratch, root=ROOT, binary_dir=("/usr/local/bin", "/usr/bin", "/bin")):
        self.scratch = scratch
        self.root = root
        self.env = isolated_env()
        self.env["PATH"] = os.pathsep.join(binary_dir)
        self.api_env = {**self.env, "GH_HOST": "github.com", "GH_PROMPT_DISABLED": "1",
                        "GH_NO_UPDATE_NOTIFIER": "1", "GH_NO_EXTENSION_UPDATE_NOTIFIER": "1"}
        self.api_env.update({key: os.environ[key] for key in (
            "HOME", "XDG_CONFIG_HOME", "GH_CONFIG_DIR", "GH_TOKEN", "GITHUB_TOKEN",
        ) if key in os.environ})
        self.api_requests = 0
        self.poll_queries = 0

    def run(self, executable, *args, env=None, cwd=None, **limits):
        path = shutil.which(executable, path=self.env["PATH"])
        if path is None:
            raise CommandError()
        return command([path, *args], cwd=cwd or self.scratch,
                       env=self.env if env is None else env, **limits)

    def check_gh(self):
        try:
            self.run("bash", self.root / "scripts/check-gh.sh", env=self.api_env, limit=4096)
        except CommandError:
            raise ObservationError("error", "gh_indisponivel") from None

    def api(self, endpoint, *, pages=False, missing=False, binary=False, timeout=15, limit=MAX_DATA):
        self.api_requests += 1
        args = ["api", "--hostname", "github.com", "--method", "GET", endpoint]
        if pages:
            args.extend(("--paginate", "--slurp"))
        try:
            _, output = self.run("gh", *args, env=self.api_env, timeout=timeout, limit=limit)
        except OutputLimit:
            raise ObservationError("inconclusive", "resposta_acima_do_limite") from None
        except CommandError:
            raise ObservationError("inconclusive" if missing else "error",
                                   "fonte_indisponivel" if missing else "consulta_falhou") from None
        if binary:
            return output
        try:
            return decode(output)
        except (ValueError, RecursionError):
            raise ObservationError("error", "resposta_invalida") from None


class Observation:
    def __init__(self, mode, tools, identity):
        self.mode = mode
        self.tools = tools
        self.identity = identity
        self.repo_id = None
        self.checks = []
        self.phase = "repository"

    def stage(self, check):
        self.phase = check

    def record(self, reason, evidence=None, status="ok"):
        self.checks.append({"id": self.phase, "status": status, "reason": reason, "evidence": evidence})

    def repository(self, timeout=15):
        data = self.tools.api(f"repos/{REPO}", timeout=timeout)
        require(data.get("id") == REPO_ID and data.get("full_name") == REPO,
                "repositorio_divergente")
        owner = data.get("owner")
        require(isinstance(owner, dict) and positive(owner.get("id")), "proprietario_indeterminado",
                "inconclusive")
        self.repo_id = REPO_ID
        self.record("repositorio_conferido", {"id": REPO_ID})
        return owner["id"]


def regular_file(path, limit=MAX_DATA):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise OSError("not a regular file")
        data = stream.read(limit + 1)
        if len(data) > limit:
            raise OSError("input limit")
        return data


def unlinked(path):
    return path.resolve(strict=True) == path


def optional_file(path):
    # lstat diferencia a ausência de um link para um destino ausente.
    try:
        path.lstat()
    except FileNotFoundError:
        return None
    return regular_file(path)


def config_values(tools, path):
    if optional_file(path) is None:
        return []
    _, data = tools.run("git", "config", "--file", path, "--no-includes", "-z", "--list")
    fields = [item.partition(b"\n") for item in data.split(b"\0") if item]
    return [(name.decode("utf-8"), val.decode("utf-8")) for name, _, val in fields]


def verify_origin(tools, common):
    values = config_values(tools, common / "config")
    external = [Path("/etc/gitconfig"), Path.home() / ".gitconfig",
                Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "git/config"]
    external_values = [field for path in external for field in config_values(tools, path)]
    require(not any(
        key.startswith(("include.", "includeif.")) or
        (key.startswith("url.") and key.endswith((".insteadof", ".pushinsteadof")))
        for key, _ in values + external_values
    ), "configuracao_remota_indeterminada", "inconclusive")
    require(not any(
        key.startswith(("remote.origin.", "extensions.")) for key, _ in external_values
    ), "configuracao_remota_indeterminada", "inconclusive")
    require(not any(
        key.startswith("extensions.") and key != "extensions.relativeworktrees"
        for key, _ in values
    ), "formato_git_fora_do_perfil", "inconclusive")
    require(not any(key in {"core.sparsecheckout", "index.sparse"} and value != "false"
                    for key, value in values + external_values),
            "formato_git_fora_do_perfil", "inconclusive")
    fetch = [value for key, value in values if key == "remote.origin.url"]
    push = [value for key, value in values if key == "remote.origin.pushurl"] or fetch
    urls = {base + REPO + suffix for base in (
        "https://github.com/", "git@github.com:", "ssh://git@github.com/",
    ) for suffix in ("", ".git")}
    require(len(fetch) == len(push) == 1 and fetch[0] in urls and push[0] in urls,
            "origem_divergente")


def linked_path(text, parent):
    if not text or "\n" in text or "\x00" in text:
        raise ValueError("invalid worktree link")
    return (parent / text).resolve(strict=True)


class GitView:
    """Usa refs e índice copiados e objetos emprestados, sempre em diretório privado."""

    def __init__(self, tools, directory, worktree, issue, branch, checkpoint):
        self.tools = tools
        self.directory = directory
        self.worktree = worktree
        self.branch = branch
        self.checkpoint = checkpoint
        try:
            self._setup(issue)
        except (OSError, ValueError, CommandError) as exc:
            raise ObservationError("inconclusive", "metadados_git_indisponiveis") from exc

    def _setup(self, issue):
        require(self.worktree.name == str(issue) and self.worktree.parent.name == ".worktrees"
                and unlinked(self.worktree), "worktree_divergente")
        self.clone = self.worktree.parent.parent
        common = self.clone / ".git"
        require(unlinked(common) and common.is_dir(), "clone_divergente")
        text = regular_file(self.worktree / ".git", 4096).decode("utf-8").rstrip("\n")
        require(text.startswith("gitdir: "), "worktree_sem_registro")
        registered = linked_path(text[8:], self.worktree)
        require(registered.parent == common / "worktrees", "diretorio_comum_divergente")
        require(linked_path(regular_file(registered / "commondir", 4096).decode().strip(), registered)
                == common, "diretorio_comum_divergente")
        backlink = linked_path(regular_file(registered / "gitdir", 4096).decode().strip(), registered)
        require(backlink == self.worktree / ".git", "registro_worktree_divergente")
        require(optional_file(registered / "config.worktree") is None,
                "configuracao_worktree_fora_do_perfil", "inconclusive")
        verify_origin(self.tools, common)
        objects = common / "objects"
        require(unlinked(objects) and unlinked(objects / "info") and unlinked(objects / "pack")
                and os.pathsep not in str(objects)
                and not any(optional_file(objects / "info" / name) is not None
                            for name in ("alternates", "http-alternates")),
                "objetos_git_fora_do_perfil", "inconclusive")
        self.gitdir = self.directory / "git"
        self.tools.run("git", "init", "--bare", "--template=", self.gitdir)
        self.registration = self.gitdir / "worktrees" / "publication"
        self.registration.mkdir(parents=True)
        (self.registration / "commondir").write_text("../..\n")
        (self.registration / "gitdir").write_text(f"{backlink}\n")
        head = regular_file(registered / "HEAD", 4096)
        require(head == f"ref: refs/heads/{self.branch}\n".encode("ascii"), "branch_local_divergente")
        (self.registration / "HEAD").write_bytes(head)
        (self.registration / "index").write_bytes(regular_file(registered / "index"))
        for name in ("packed-refs", "info/exclude", f"refs/heads/{self.branch}", self.checkpoint):
            source = common / name
            if source.parent.resolve() != source.parent:
                raise OSError("symbolic git metadata")
            contents = optional_file(source)
            if contents is not None:
                destination = self.gitdir / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(contents)
        self.env = {**self.tools.env, "GIT_DIR": str(self.registration),
                    "GIT_WORK_TREE": str(self.worktree), "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(objects)}
        registered_pairs = [dict(item.partition(b" ")[::2] for item in group.split(b"\0") if item)
                            for group in self.git("worktree", "list", "--porcelain", "-z").split(b"\0\0")]
        self.head = self.oid("HEAD", "commit")
        self.tag = self.oid(self.checkpoint, "tag")
        self.tag_contents = self.git("cat-file", "tag", self.tag)
        require(any(
            record.get(b"worktree") == os.fsencode(self.worktree)
            and record.get(b"branch") == f"refs/heads/{self.branch}".encode()
            and record.get(b"HEAD") == self.head.encode() and b"prunable" not in record
            for record in registered_pairs
        ), "registro_worktree_divergente")

    def git(self, *args, accepted=(0,), **kw):
        _, output = self.tools.run("git", *args, env=self.env, accepted=accepted, **kw)
        return output

    def oid(self, ref, kind):
        try:
            oid = ascii_value(self.git("rev-parse", "--verify", f"{ref}^{{{kind}}}"))
        except CommandError:
            raise ObservationError("inconclusive", "objeto_git_indisponivel") from None
        require(matches(SHA, oid), "objeto_git_invalido", "inconclusive")
        return oid

    def assert_clean(self):
        require(not self.git("diff-index", "--cached", "--name-only", "-z", self.head, "--"),
                "worktree_suja")
        # Índice reconstruído em scratch, sem flags ou timestamps fornecidos pelo candidato.
        require(not any(entry.startswith(b"160000 ") for entry in
                        self.git("ls-tree", "-r", "-z", self.head).split(b"\0")),
                "submodulo_fora_do_perfil", "inconclusive")
        (self.registration / "index").unlink()
        self.git("read-tree", self.head)
        require(not self.git("status", "--porcelain=v1", "-z", "--untracked-files=all",
                             "--ignore-submodules=all"), "worktree_suja")

    def ancestor(self, earlier, later):
        code, _ = self.tools.run("git", "merge-base", "--is-ancestor", earlier, later,
                                 env=self.env, accepted=(0, 1))
        return code == 0

    def tree(self, commit, *paths):
        entries = {}
        for row in self.git("ls-tree", "-r", "-z", commit, "--", *paths).split(b"\0"):
            if row:
                metadata, _, path = row.partition(b"\t")
                mode, _, oid = metadata.decode("ascii").split(" ")
                entries[os.fsdecode(path)] = (mode, oid)
        return entries

    def blob(self, entry):
        mode, oid = entry
        require(mode in REGULAR_MODES, "tipo_de_blob_invalido")
        data = self.git("cat-file", "blob", oid)
        require(sha_of_blob(data) == oid, "blob_divergente")
        return data

    def blobs(self, entries):
        # lote de OIDs pequenos para o pipe de entrada e uma saída limitada.
        unique = dict((oid, mode) for mode, oid in entries)
        require(all(mode in REGULAR_MODES for mode in unique.values()), "tipo_de_blob_invalido")
        result = {}
        oids = list(unique)
        for cursor in range(0, len(oids), 64):
            batch = oids[cursor:cursor + 64]
            raw = self.git("cat-file", "--batch", data=("\n".join(batch) + "\n").encode("ascii"))
            index = 0
            for oid in batch:
                end = raw.index(b"\n", index)
                actual, kind, length = raw[index:end].decode("ascii").split()
                size = int(length)
                content = raw[end + 1:end + 1 + size]
                require(actual == oid and kind == "blob" and len(content) == size
                        and sha_of_blob(content) == oid, "blob_divergente")
                result[oid] = content
                index = end + 2 + size
        return result

    def drift(self, baseline):
        try:
            _, output = self.tools.run("bash", self.tools.root / "scripts/base-drift.sh", "local",
                                       baseline, env=self.env, limit=65536)
            state = output.split(None, 1)[0].decode("ascii")
        except (CommandError, IndexError, ValueError):
            return None
        return state if state in {"em-dia", "atras-sem-sobreposicao", "sobreposicao", "conflito"} else None


def remote_ref(tools, branch, optional=False):
    endpoint = f"repos/{REPO}/git/ref/heads/{branch}"
    if optional:
        # Listagem exata evita interpretar erro de API como 404 da branch.
        rows = tools.api(f"repos/{REPO}/git/matching-refs/heads/{branch}?per_page=100", pages=True)
        require(isinstance(rows, list) and all(isinstance(page, list) for page in rows),
                "refs_remotas_indeterminadas", "inconclusive")
        matching = [row for page in rows for row in page if row.get("ref") == f"refs/heads/{branch}"]
        require(len(matching) <= 1, "refs_remotas_indeterminadas", "inconclusive")
        if not matching:
            return None
        value = matching[0]
    else:
        value = tools.api(endpoint)
    obj = value.get("object") or {}
    require(value.get("ref") == f"refs/heads/{branch}" and obj.get("type") == "commit"
            and matches(SHA, obj.get("sha")), "ref_remota_invalida", "inconclusive")
    return obj["sha"]


def manifest(data):
    try:
        value = decode(data)
    except (ValueError, RecursionError):
        return {}
    return value if isinstance(value, dict) else {}


def git_preflight(obs, args, view):
    identity = obs.identity
    obs.stage("git")
    require(view.head == args.head, "head_local_divergente")
    try:
        view.assert_clean()
        candidate = view.oid(args.candidate, "commit")
        base_sha = remote_ref(obs.tools, "main")
        if base_sha != args.baseline:
            obs.record("baseline_observada", {"sha": base_sha, "drift": view.drift(base_sha)}, "mismatch")
            raise ObservationError("mismatch", "baseline_divergente")
        require(view.ancestor(view.oid(args.baseline, "commit"), candidate), "baseline_nao_ancestral")
        header = view.tag_contents.split(b"\n", 2)[:2]
        identity["checkpoint"] = {"ref": args.checkpoint, "object": view.tag,
                                  "target": args.candidate if header == [
                                      f"object {candidate}".encode(), b"type commit"] else None}
        require(identity["checkpoint"]["target"] is not None, "checkpoint_divergente")
        remote = remote_ref(obs.tools, args.branch, optional=True)
        identity["remote_branch"] = {"state": "present" if remote else "absent", "sha": remote}
        require(remote == (None if args.remote_head == "absent" else args.remote_head),
                "branch_remota_divergente")
        if remote:
            require(view.ancestor(view.oid(remote, "commit"), args.head), "branch_remota_nao_ancestral")
        if candidate != args.head:
            parents = ascii_value(view.git("show", "-s", "--format=%P", args.head))
            changed = view.git("diff-tree", "--no-commit-id", "-r", "--name-only", "-z",
                               candidate, args.head)
            require(parents == candidate and set(changed.rstrip(b"\0").split(b"\0"))
                    == {name.encode() for name in MANIFESTS}, "delta_publicacao_divergente")
            before, after = view.tree(candidate, *MANIFESTS), view.tree(args.head, *MANIFESTS)
            for name in MANIFESTS:
                old, new = manifest(view.blob(before[name])), manifest(view.blob(after[name]))
                old_version, new_version = old.pop("version", None), new.pop("version", None)
                require(old == new and before[name][0] == after[name][0]
                        and matches(VERSION, old_version) and matches(VERSION, new_version)
                        and old_version != new_version, "delta_publicacao_divergente")
    except CommandError as exc:
        raise ObservationError("inconclusive", "estado_git_indisponivel") from exc
    obs.record("git_conferido", {"baseline_sha": base_sha, "remote_head_sha": remote})
    return view.tag, remote


def pages(tools, endpoint):
    data = tools.api(endpoint, pages=True)
    require(isinstance(data, list) and all(isinstance(page, list) for page in data),
            "historico_incompleto", "inconclusive")
    rows = [row for page in data for row in page]
    require(all(isinstance(row, dict) for row in rows), "historico_invalido", "inconclusive")
    return rows


def body_of(row):
    body = row.get("body")
    return body if isinstance(body, str) else ""


def owner_id(row, key="user"):
    actor = row.get(key)
    return actor.get("id") if isinstance(actor, dict) else None


def order(row):
    date, ident = row.get("created_at"), row.get("id")
    require(positive(ident) and utc_or_none(date), "historico_invalido", "inconclusive")
    return date, ident


def approval_lines(row):
    body = body_of(row)
    if body.lstrip().lower().startswith("<!-- fabrica:"):
        return []
    lines, fence = [], None
    for line in body.splitlines():
        delimiter = re.match(r" {0,3}(`{3,}|~{3,})", line)
        if delimiter:
            mark = delimiter[1]
            if fence is None:
                fence = mark
            elif mark.startswith(fence) and not line[delimiter.end():].strip():
                fence = None
        elif fence is None and line.startswith(APPROVE):
            lines.append(line)
    return lines


def spec_approval(obs, args, view, owner):
    obs.stage("approval")
    endpoint = f"repos/{REPO}/issues/{args.issue}"
    issue = obs.tools.api(endpoint)
    require(issue.get("number") == args.issue and issue.get("state") == "open"
            and "pull_request" not in issue, "issue_divergente")
    require(any(label.get("name") == "spec-aprovada" for label in issue.get("labels", [])),
            "aprovacao_ausente_ou_revogada")
    comments = pages(obs.tools, endpoint + "/comments?per_page=100")
    ids = [order(row)[1] for row in comments]
    require(len(set(ids)) == len(ids) == issue.get("comments"), "historico_incompleto", "inconclusive")
    declarations = [row for row in comments if owner_id(row) == owner and approval_lines(row)]
    require(declarations, "aprovacao_sem_identidade", "inconclusive")
    approval = max(declarations, key=order)
    require(approval["id"] == args.approval_comment, "comentario_aprovacao_divergente",
            "inconclusive" if args.approval_comment not in ids else "mismatch")
    require(approval.get("updated_at") == approval["created_at"], "aprovacao_editada", "inconclusive")
    lines = approval_lines(approval)
    require(len(lines) == 1, "aprovacao_ambigua", "inconclusive")
    timeline = pages(obs.tools, endpoint + "/timeline?per_page=100")
    events = [row for row in timeline if row.get("event") in ("labeled", "unlabeled")
              and isinstance(row.get("label"), dict) and row["label"].get("name") == "spec-aprovada"]
    require(events, "evento_aprovacao_indeterminado", "inconclusive")
    current = max(events, key=order)
    require(current["event"] == "labeled", "aprovacao_ausente_ou_revogada")
    require(owner_id(current, "actor") == owner, "origem_aprovacao_indeterminada", "inconclusive")
    require(not any(row["event"] == "unlabeled" and order(row)[0] >= order(approval)[0]
                    for row in events), "aprovacao_revogada")
    line = lines[0]
    complete = re.fullmatch(APPROVE + r" caminho=(specs/SPEC-[1-9][0-9]*\.md) blob=([a-f0-9]{40})", line)
    short = re.fullmatch(APPROVE + r" comentario=([1-9][0-9]*) sha256=([a-f0-9]{64})", line)
    path = f"specs/SPEC-{args.issue}.md"
    candidate = view.tree(args.candidate, path).get(path)
    head = view.tree(args.head, path).get(path)
    if complete:
        blob = complete[2]
        require(complete[1] == path and candidate == head and candidate is not None
                and candidate[0] in REGULAR_MODES and candidate[1] == blob, "spec_divergente")
        view.blob(candidate)
        spec = {"type": "complete", "blob": blob, "comment_id": None, "content_sha256": None}
    elif short:
        require(not candidate and not head and not any(
            body_of(row).startswith("<!-- fabrica:spec -->\n") and
            re.search(r"(?m)^\*\*Branch:\*\*", body_of(row)) for row in comments
        ), "spec_completa_prevalece")
        triage = [row for row in comments if body_of(row).split("\n", 1)[0].lower()
                  == "<!-- fabrica:triagem -->"]
        require(triage, "spec_curta_indisponivel", "inconclusive")
        triage = max(triage, key=order)
        body = body_of(triage)
        require(re.search(r"(?im)^\*\*Atalho:\*\*\s*sim\b", body)
                and re.search(r"(?m)^### Spec curta\s*$", body), "spec_curta_indisponivel", "inconclusive")
        digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
        require(triage["id"] == int(short[1]) and digest == short[2]
                and utc_or_none(triage.get("updated_at"))
                and triage["updated_at"] <= approval["created_at"], "spec_curta_divergente")
        spec = {"type": "short", "blob": None, "comment_id": triage["id"], "content_sha256": digest}
    else:
        raise ObservationError("inconclusive", "aprovacao_sem_identidade")
    spec.update(approval_comment=approval["id"], label_event=current["id"])
    obs.identity["spec"] = spec
    obs.record("identidade_normativa_conferida", spec)
    return spec


def distribution(obs, args, view, scratch):
    obs.stage("distribution")
    paths = (*MANIFESTS, ".claude-plugin/marketplace.json", "codex/resources.json", BUILDER)
    now = view.tree(args.head, *paths)
    baseline = view.tree(args.baseline, *MANIFESTS)
    require(set(paths) <= now.keys() and set(MANIFESTS) <= baseline.keys(),
            "metadados_pacote_ausentes")
    versions = []
    for entries in (baseline, now):
        pair = [manifest(view.blob(entries[path])) for path in MANIFESTS]
        values = [item.get("version") for item in pair]
        require(all(item.get("name") == "fabrica" for item in pair)
                and all(matches(VERSION, value) for value in values) and values[0] == values[1],
                "manifestos_divergentes")
        versions.append(values[0])
    baseline_version, head_version = versions
    version = {"policy": args.version_policy, "expected": args.expected_version,
               "baseline": baseline_version, "claude": head_version, "codex": head_version,
               "generated_marker": None}
    obs.identity["version"] = version
    require(head_version == args.expected_version, "versao_divergente")
    require(head_version == baseline_version if args.version_policy == "same" else
            tuple(map(int, head_version.split("."))) > tuple(map(int, baseline_version.split("."))),
            "politica_versao_divergente")
    market = manifest(view.blob(now[paths[2]]))
    plugins = market.get("plugins")
    require(isinstance(plugins, list) and len(plugins) == 1 and isinstance(plugins[0], dict)
            and plugins[0].get("name") == "fabrica" and plugins[0].get("source") == "./",
            "marketplace_divergente")
    builder = regular_file(obs.tools.root / BUILDER)
    require(hashlib.sha256(builder).hexdigest() == BUILDER_SHA256, "builder_confiavel_divergente",
            "inconclusive")
    require(now[BUILDER] == ("100755", sha_of_blob(builder)) or
            now[BUILDER] == ("100644", sha_of_blob(builder)), "builder_candidato_divergente", "inconclusive")
    inventory_data = view.blob(now["codex/resources.json"])
    inventory = manifest(inventory_data).get("files")
    require(isinstance(inventory, list) and len(inventory) <= 1024
            and all(matches(RESOURCE, path) and
                    not any(part.startswith("test-") for part in path.split("/"))
                    and not any(part in (".", "..") for part in path.split("/")) for path in inventory),
            "inventario_invalido")
    tree = view.tree(args.head)
    skills = {path for path in tree if re.fullmatch(r"skills/[^/]+/SKILL\.md", path)}
    files = sorted(set(inventory) | skills)
    require(set(files) <= tree.keys() and all(tree[path][0] in REGULAR_MODES for path in files),
            "recursos_pacote_invalidos")
    data = view.blobs(tree[path] for path in files)
    source_root = scratch / "source"
    tool_dir = scratch / "tool"
    tool_dir.mkdir()
    (tool_dir / "build-plugin.py").write_bytes(builder)
    (tool_dir / "plugin.json").write_bytes(view.blob(now["codex/plugin.json"]))
    (tool_dir / "resources.json").write_bytes(inventory_data)
    (source_root / "skills").mkdir(parents=True)
    for name in files:
        mode, oid = tree[name]
        target = source_root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data[oid])
        target.chmod(0o755 if mode == "100755" else 0o644)
    package = scratch / "package"
    try:
        obs.tools.run("python3", "-I", tool_dir / "build-plugin.py", "--source", source_root,
                      "--output", package, timeout=30, limit=4096)
    except CommandError:
        raise ObservationError("mismatch", "builder_recusou_pacote") from None
    built = package / "plugins/fabrica"
    generated = regular_file(built / "codex/githooks-version", 64)
    require(generated == (head_version + "\n").encode("ascii") and
            manifest(regular_file(built / "plugin.json")) == manifest(view.blob(now["codex/plugin.json"])),
            "marcador_pacote_divergente")
    version["generated_marker"] = head_version
    changed = view.git("diff", "--name-only", "-z", args.baseline, args.head, "--").split(b"\0")
    reviewer_touched = any(name in (b"agents/revisor.md", b"agy-agents/revisor.md", b"agents.json")
                           for name in changed)
    adapter_touched = any(name.startswith((b"opencode/", b"skills/", b"hooks/")) or
                          name in (b"agents/revisor.md", b"templates/AGENTS.md") for name in changed)
    obs.record("pacote_estrutural_conferido", {
        "builder_blob": now[BUILDER][1], "claude_blob": now[MANIFESTS[0]][1],
        "codex_blob": now[MANIFESTS[1]][1], "marketplace_blob": now[paths[2]][1],
        "inventory_blob": now[paths[3]][1], "generated_version": head_version,
        "reviewer_parity": "evidencia_pendente" if reviewer_touched else "fora_do_diff",
        "opencode_parity": "evidencia_pendente" if adapter_touched else "fora_do_diff",
    })


def preflight(obs, args):
    owner = obs.repository()
    with tempfile.TemporaryDirectory(dir=obs.tools.scratch) as path:
        scratch = Path(path)
        obs.stage("git")
        first = GitView(obs.tools, scratch / "first", args.worktree, args.issue, args.branch, args.checkpoint)
        git_state = git_preflight(obs, args, first)
        approved = spec_approval(obs, args, first, owner)
        distribution(obs, args, first, scratch)
        obs.stage("recheck")
        repeated = Observation("preflight", obs.tools, obs.identity.copy())
        try:
            second = GitView(obs.tools, scratch / "second", args.worktree, args.issue, args.branch,
                             args.checkpoint)
            require(git_preflight(repeated, args, second) == git_state
                    and spec_approval(repeated, args, second, owner) == approved,
                    "fontes_mudaram")
        except ObservationError as exc:
            if exc.status == "mismatch":
                raise ObservationError("mismatch", "fontes_mudaram") from None
            raise
        obs.record("fontes_revalidadas")
