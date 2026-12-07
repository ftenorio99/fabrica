#!/usr/bin/env python3
"""Confere fatos da publicação assistida da Fabrica em modo de leitura."""

import argparse
import contextlib
import hashlib
import io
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
import zipfile
import zlib
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import NamedTuple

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
BUILDER_SHA256 = "1f5f3320209c6766bb55b245e7e5ab67f3ed8024adae74eb067c9f21a856fd2a"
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


def decode(data, *, parse_float=float):
    def invalid_constant(value):
        raise ValueError("invalid JSON constant")

    return json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields,
                      parse_constant=invalid_constant, parse_float=parse_float)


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
        "GIT_CEILING_DIRECTORIES": "/tmp",
    }


def command(argv, *, cwd, env, timeout=15, limit=MAX_DATA, accepted=(0,), data=None):
    if timeout <= 0:
        raise CommandError()
    deadline = time.monotonic() + timeout
    with subprocess.Popen(
        argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL if data is None else subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True,
    ) as process:
        finished = False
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
            finished = True
            if code not in accepted:
                raise CommandError(code)
            return code, bytes(output)
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise CommandError() from exc
        finally:
            if not finished:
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

    def check_gh(self, *, timeout=15):
        try:
            self.run("bash", self.root / "scripts/check-gh.sh", env=self.api_env, limit=4096,
                     timeout=timeout)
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
            result = decode(output)
        except (ValueError, RecursionError):
            raise ObservationError("error", "resposta_invalida") from None
        if pages and isinstance(result, list):
            self.api_requests += max(0, len(result) - 1)
        return result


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
        for index, previous in enumerate(self.checks):
            if previous["id"] == self.phase:
                self.checks[index] = {"id": self.phase, "status": status, "reason": reason,
                                      "evidence": previous["evidence"] if evidence is None else evidence}
                return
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
            oid = ascii_value(self.git("rev-parse", "--verify", "--end-of-options", ref))
            require(matches(SHA, oid), "objeto_git_invalido", "inconclusive")
            actual = ascii_value(self.git("cat-file", "-t", oid))
        except CommandError:
            raise ObservationError("inconclusive", "objeto_git_indisponivel") from None
        require(actual == kind, "tipo_objeto_git_divergente")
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
        value = decode(data, parse_float=Decimal)
    except (ValueError, InvalidOperation, RecursionError):
        return {}
    return value if isinstance(value, dict) else {}


def manifest_pair(view, entries):
    require(set(MANIFESTS) <= entries.keys(), "metadados_pacote_ausentes")
    pair = [manifest(view.blob(entries[path])) for path in MANIFESTS]
    versions = [item.get("version") for item in pair]
    require(all(item.get("name") == "fabrica" for item in pair)
            and all(matches(VERSION, value) for value in versions) and versions[0] == versions[1],
            "manifestos_divergentes")
    return pair


def same_json(old, new):
    if type(old) is not type(new):
        return False
    if isinstance(old, dict):
        return old.keys() == new.keys() and all(same_json(old[key], new[key]) for key in old)
    if isinstance(old, list):
        return len(old) == len(new) and all(same_json(left, right) for left, right in zip(old, new))
    return old == new


def version_policy_matches(policy, baseline, candidate):
    if policy == "same":
        return candidate == baseline
    return policy == "bump" and tuple(map(int, candidate.split("."))) > tuple(map(int, baseline.split(".")))


def git_preflight(obs, args, view):
    identity = obs.identity
    obs.stage("git")
    require(view.head == args.head, "head_local_divergente")
    try:
        candidate = view.oid(args.candidate, "commit")
        baseline = view.oid(args.baseline, "commit")
        view.assert_clean()
        base_sha = remote_ref(obs.tools, "main")
        if base_sha != args.baseline:
            obs.record("baseline_observada", {"sha": base_sha, "drift": view.drift(base_sha)}, "mismatch")
            raise ObservationError("mismatch", "baseline_divergente")
        require(view.ancestor(baseline, candidate), "baseline_nao_ancestral")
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
            for name, old, new in zip(MANIFESTS, manifest_pair(view, before), manifest_pair(view, after)):
                old_version, new_version = old.pop("version"), new.pop("version")
                require(same_json(old, new) and before[name][0] == after[name][0]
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


HTML_START = re.compile(r"<!--|<!\[CDATA\[|<\?|<![A-Z]|<(/?)([A-Za-z][A-Za-z0-9-]*)(?=[ \t]|/?>|$)")
HTML_END = re.compile(r"""(?:[^"'<>]|"[^"]*"|'[^']*')*>""")
HTML_BLOCK_END = {"<!--": "-->", "<![CDATA[": "]]>", "<?": "?>"}
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
             "meta", "param", "source", "track", "wbr"}
LIST_ITEM = re.compile(r"^( {0,3})([-+*]|[0-9]{1,9}[.)])( +|$)")
QUOTE = re.compile(r"^ {0,3}>")
ATX_HEADING = re.compile(r"^ {0,3}#{1,6}(?:[ \t]|$)")
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")
INLINE_CODE = re.compile(r"(?<![\\`])`+(?!`)")


class MarkdownContainers:
    """Segue a indentação do item e suas continuações de parágrafo."""

    def __init__(self):
        self.list_indent = None
        self.lazy = False

    def contains(self, line):
        if not line.strip():
            # Uma linha em branco encerra o parágrafo, mas não o item de lista.
            self.lazy = False
            return False
        line = line.expandtabs(4)
        indentation = len(line) - len(line.lstrip(" "))
        if self.list_indent is not None and indentation >= self.list_indent:
            self.lazy = True
            return True
        marker = LIST_ITEM.match(line)
        if marker:
            padding = len(marker[3])
            self.list_indent = marker.end(2) + (padding if 1 <= padding <= 4 else 1)
            self.lazy = True
            return True
        if QUOTE.match(line):
            self.list_indent = None
            self.lazy = True
            return True
        if indentation < 4 and self.lazy and not ATX_HEADING.match(line):
            return True
        self.list_indent = None
        self.lazy = False
        return indentation >= 4


def declarative_lines(body):
    """Expõe só linhas em contexto textual de nível superior."""
    fence, html_block, code_span = None, None, None
    containers = MarkdownContainers()
    tags = []
    for line in body.splitlines():
        delimiter = FENCE.match(line)
        if fence is not None:
            if delimiter and delimiter[1].startswith(fence) and not line[delimiter.end():].strip():
                fence = None
            continue
        if not html_block and not tags and delimiter:
            fence = delimiter[1]
            continue
        plain = not html_block and not tags
        offset = 0
        while offset <= len(line):
            if html_block:
                end = line.find(html_block, offset)
                if end < 0:
                    break
                offset, html_block = end + len(html_block), None
                continue
            token = HTML_START.search(line, offset)
            if token is None:
                break
            plain = False
            offset = token.end()
            if token[2] is None:
                html_block = HTML_BLOCK_END.get(token[0], ">")
                continue
            end = HTML_END.match(line, offset)
            if end is None:
                # Uma tag incompleta pode tornar o restante um bloco HTML.
                return
            offset = end.end()
            tag = token[2].lower()
            if token[1]:
                if tags and tags[-1] == tag:
                    tags.pop()
            elif tag not in VOID_TAGS:
                tags.append(tag)
        if not line.strip():
            code_span = None
        container = containers.contains(line)
        if plain and not container:
            if code_span is None:
                yield line
            for mark in INLINE_CODE.finditer(line):
                width = len(mark[0])
                if code_span == width:
                    code_span = None
                elif code_span is None:
                    code_span = width


def approval_lines(row):
    body = body_of(row)
    if body.lstrip().lower().startswith("<!-- fabrica:"):
        return []
    return [line for line in declarative_lines(body) if line.startswith(APPROVE)]


def short_spec_branch(body):
    sections = []
    active = False
    for line in declarative_lines(body):
        if re.fullmatch(r"### Spec curta[ \t]*", line):
            sections.append([])
            active = True
        elif re.match(r"^#{1,3}[ \t]", line):
            active = False
        elif active and line.startswith("**Branch:**"):
            sections[-1].append(line)
    require(len(sections) == 1 and len(sections[0]) == 1, "branch_spec_curta_indeterminada",
            "inconclusive")
    field = re.fullmatch(r"\*\*Branch:\*\*[ \t]*(.+?)[ \t]*", sections[0][0])
    value = field[1] if field else ""
    if value.startswith("`") and value.endswith("`"):
        value = value[1:-1]
    require(matches(BRANCH, value), "branch_spec_curta_indeterminada", "inconclusive")
    return value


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
        require(short_spec_branch(body) == args.branch, "branch_spec_curta_divergente")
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
    baseline_version, head_version = (manifest_pair(view, entries)[0]["version"]
                                      for entries in (baseline, now))
    version = {"policy": args.version_policy, "expected": args.expected_version,
               "baseline": baseline_version, "claude": head_version, "codex": head_version,
               "generated_marker": None}
    obs.identity["version"] = version
    require(head_version == args.expected_version, "versao_divergente")
    require(version_policy_matches(args.version_policy, baseline_version, head_version),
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
            require(repeated.repository() == owner, "fontes_mudaram")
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


WORKFLOW = ".github/workflows/ci.yml"
WORKFLOW_BLOB = "fae294d6fdfefe657377bc2d27120395bb84a391"
CHECKOUT_ACTION = "3d3c42e5aac5ba805825da76410c181273ba90b1"
CHECKOUT_STEP = f"Run actions/checkout@{CHECKOUT_ACTION}"
TEST_STEP = "Roda suítes unitárias"
MAX_ZIP = 32 * 1024 * 1024
MAX_STEP = 1024 * 1024
PENDING_STATES = {"queued", "in_progress", "requested", "waiting", "pending"}
CONCLUSIONS = {"success", "failure", "cancelled", "skipped", "neutral", "timed_out",
               "action_required", "stale", "startup_failure"}


class WaitExpired(Exception):
    pass


class Clock:
    monotonic = staticmethod(time.monotonic)
    epoch = staticmethod(time.time)
    sleep = staticmethod(time.sleep)


def ci_limits(tools):
    try:
        _, data = tools.run("bash", tools.root / "scripts/ci-wait.sh", "--structured-limits", limit=4096)
        limits = decode(data)
        keys = {"interval", "slice", "no_ci", "max", "failures", "query_timeout"}
        if not isinstance(limits, dict) or set(limits) != keys or not all(map(positive, limits.values())):
            raise ValueError("invalid limits")
    except (CommandError, ValueError) as exc:
        raise ObservationError("error", "limites_ci_indisponiveis") from exc
    return limits


class CiBudget:
    def __init__(self, clock, since, limits, entered):
        self.clock = clock
        self.limits = limits
        start, epoch = entered
        offset = utc_timestamp(since) - epoch
        self.absence = start + offset + limits["no_ci"]
        self.deadline = start + offset + limits["max"]
        self.spot = start >= self.deadline
        if self.spot:
            self.deadline = start + limits["query_timeout"]
        self.slice_end = start + limits["slice"]
        self.final_window = self.deadline - limits["query_timeout"]

    def timeout(self):
        left = self.deadline - self.clock.monotonic()
        if left <= 0:
            raise WaitExpired()
        return min(left, self.limits["query_timeout"])

    def api(self, tools, endpoint, **options):
        result = tools.api(endpoint, timeout=self.timeout(), **options)
        self.completed_in_time()
        return result

    def completed_in_time(self):
        if self.clock.monotonic() > self.deadline:
            raise WaitExpired()

    def next_poll(self, started, *, absent=False):
        now = self.clock.monotonic()
        if now >= self.slice_end:
            self.slice_end = now + self.limits["slice"]
        until = min(started + self.limits["interval"], self.slice_end, self.deadline)
        return min(until, self.absence) if absent else until

    def sleep_until(self, until):
        if not self.spot:
            delay = until - self.clock.monotonic()
            if delay > 0:
                self.clock.sleep(delay)

    def pause(self, started, *, absent=False):
        until = self.next_poll(started, absent=absent)
        self.sleep_until(min(until, self.final_window))

    def retry(self, started):
        until = self.next_poll(started)
        now = self.clock.monotonic()
        # Preserve a chance de releitura quando o intervalo normal não cabe.
        if until >= self.deadline:
            until = now + (self.deadline - now) / 2
        self.sleep_until(until)


def own_repo(data):
    return isinstance(data, dict) and data.get("id") == REPO_ID and data.get("full_name") == REPO


def read_pr(obs, args, budget, prior=None):
    obs.stage("pull_request")
    pr = budget.api(obs.tools, f"repos/{REPO}/pulls/{args.pr}")
    head, base = pr.get("head") or {}, pr.get("base") or {}
    require(pr.get("number") == args.pr and pr.get("state") == "open", "pr_fechado_ou_divergente")
    require(own_repo(head.get("repo")) and own_repo(base.get("repo"))
            and base.get("ref") == "main", "origem_ou_base_do_pr_divergente")
    require(head.get("sha") == args.head and matches(BRANCH, head.get("ref"))
            and matches(SHA, base.get("sha")), "head_ou_ref_do_pr_divergente")
    main = budget.api(obs.tools, f"repos/{REPO}/git/ref/heads/main")
    require(main.get("ref") == "refs/heads/main" and (main.get("object") or {}).get("type") == "commit"
            and matches(SHA, (main.get("object") or {}).get("sha")), "base_indeterminada", "inconclusive")
    require(main["object"]["sha"] == base["sha"], "base_do_pr_divergente")
    if prior is not None:
        identity = prior["identity"]
        require(prior["repository"] == {"name": REPO, "id": REPO_ID}
                and identity["head_sha"] == head["sha"] and identity["branch"] == head["ref"]
                and identity["baseline_sha"] == base["sha"], "recibo_preflight_divergente")
    result = {"head_sha": head["sha"], "branch": head["ref"], "base_sha": base["sha"]}
    obs.identity.update(result)
    return result


def complete_pages(document, key):
    require(isinstance(document, list) and document and all(isinstance(page, dict)
            and isinstance(page.get(key), list) and type(page.get("total_count")) is int
            for page in document), "listagem_ci_incompleta", "error")
    rows = [row for page in document for row in page[key]]
    require(all(page["total_count"] == len(rows) for page in document)
            and all(isinstance(row, dict) and positive(row.get("id")) for row in rows)
            and len({row["id"] for row in rows}) == len(rows), "listagem_ci_incompleta", "error")
    return rows


def run_projection(item):
    code = item.get("conclusion")
    return {
        "id": item["id"], "attempt": item["run_attempt"], "status": item["status"],
        "conclusion": code if isinstance(code, str) and code in CONCLUSIONS else None,
        "created_at": utc_or_none(item.get("created_at")),
        "started_at": utc_or_none(item.get("run_started_at")),
        "updated_at": utc_or_none(item.get("updated_at")),
        "url": f"https://github.com/{REPO}/actions/runs/{item['id']}/attempts/{item['run_attempt']}",
    }


def run_origin(row, workflow, pr, since):
    repo = row.get("head_repository")
    fields = (
        (row.get("workflow_id"), workflow), (row.get("path"), WORKFLOW),
        (row.get("event"), "pull_request"), (row.get("head_sha"), pr["head_sha"]),
        (row.get("head_branch"), pr["branch"]),
        (repo.get("id") if isinstance(repo, dict) else None, REPO_ID),
    )
    created = utc_or_none(row.get("created_at"))
    if (created and created < since) or any(
        value is not None and value != expected for value, expected in fields
    ):
        return False
    return True if all(value == expected for value, expected in fields) else None


def candidate_run(row, workflow, pr, since):
    origin = run_origin(row, workflow, pr, since)
    if origin is False:
        return False
    require(origin is True, "origem_run_indeterminada", "inconclusive")
    require(utc_or_none(row.get("created_at"))
            and positive(row.get("run_number")) and positive(row.get("run_attempt"))
            and isinstance(row.get("status"), str)
            and row["status"] in PENDING_STATES | {"completed"}, "run_ci_indeterminado", "error")
    return True


def pr_link(row, number, pr):
    links = row.get("pull_requests")
    if not isinstance(links, list) or any(
        not isinstance(link, dict) or not positive(link.get("number")) for link in links
    ):
        return "unknown"
    if not links:
        return "checkout"
    matches_pr = [link for link in links if link.get("number") == number]
    if not matches_pr:
        return "other"
    if len(matches_pr) == 1:
        head, base = matches_pr[0].get("head"), matches_pr[0].get("base")
        if (isinstance(head, dict) and isinstance(base, dict)
                and head.get("sha") == pr["head_sha"] and base.get("sha") == pr["base_sha"]
                and head.get("ref") == pr["branch"] and base.get("ref") == "main"
                and all(isinstance(side.get("repo"), dict) and side["repo"].get("id") == REPO_ID
                        for side in (head, base))):
            return "linked"
    return "conflict"


def latest_run(obs, args, pr, workflow, budget):
    timeout = budget.timeout()
    obs.tools.poll_queries += 1
    obs.tools.api_requests += 1
    try:
        _, data = obs.tools.run("bash", obs.tools.root / "scripts/ci-wait.sh", "--structured-query",
                                REPO, pr["head_sha"], str(workflow), env=obs.tools.api_env,
                                timeout=timeout)
        budget.completed_in_time()
        document = decode(data)
        rows = complete_pages(document, "workflow_runs")
        obs.tools.api_requests += len(document) - 1
        relevant = [row for row in rows if run_origin(row, workflow, pr, args.since) is not False
                    and pr_link(row, args.pr, pr) != "other"]
    except (CommandError, ValueError, RecursionError, AttributeError, TypeError) as exc:
        raise ObservationError("error", "consulta_ci_falhou") from exc
    if not relevant:
        return None
    require(all(utc_or_none(row.get("created_at")) for row in relevant),
            "ordem_ci_ambigua", "inconclusive")
    newest = max(row["created_at"] for row in relevant)
    same_date = [row for row in relevant if row["created_at"] == newest]
    require(all(positive(row.get("run_number")) for row in same_date),
            "ordem_ci_ambigua", "inconclusive")
    same_date.sort(key=lambda row: row["run_number"], reverse=True)
    require(len(same_date) == 1 or same_date[0]["run_number"] != same_date[1]["run_number"],
            "ordem_ci_ambigua", "inconclusive")
    run = same_date[0]
    candidate_run(run, workflow, pr, args.since)
    return run


def unique_step(job, name, expected_number):
    steps = job.get("steps")
    require(isinstance(steps, list) and all(isinstance(step, dict) for step in steps),
            "steps_ci_indeterminados", "inconclusive")
    chosen = [step for step in steps if step.get("name") == name or step.get("number") == expected_number]
    require(len(chosen) == 1 and chosen[0].get("name") == name and chosen[0].get("number") == expected_number,
            "step_ci_divergente", "inconclusive")
    return chosen[0]


def archive_step(raw, filename):
    require(len(raw) <= MAX_ZIP, "arquivo_ci_acima_do_limite", "inconclusive")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            files = archive.infolist()
            require(len({entry.filename for entry in files}) == len(files),
                    "step_ci_ambiguo", "inconclusive")
            file = [entry for entry in files if entry.filename == filename]
            require(len(file) == 1 and not file[0].is_dir(), "log_checkout_indisponivel", "inconclusive")
            require(file[0].file_size <= MAX_STEP, "log_checkout_acima_do_limite", "inconclusive")
            with archive.open(file[0]) as stream:
                result = stream.read(MAX_STEP + 1)
    except (OSError, ValueError, RuntimeError, EOFError, zipfile.BadZipFile,
            zipfile.LargeZipFile, zlib.error) as exc:
        raise ObservationError("inconclusive", "arquivo_ci_invalido") from exc
    require(len(result) <= MAX_STEP, "log_checkout_acima_do_limite", "inconclusive")
    return result


def checkout_log(tools, budget, attempt_path, job, step):
    try:
        raw = budget.api(tools, f"repos/{REPO}/actions/jobs/{job}/steps/{step}/logs",
                         binary=True, missing=True, limit=MAX_STEP)
    except ObservationError as exc:
        if exc.reason != "fonte_indisponivel":
            raise
        raw = budget.api(tools, attempt_path + "/logs", binary=True, missing=True, limit=MAX_ZIP)
        filename = f"testes/{step}_{CHECKOUT_STEP.replace('/', '_')}.txt"
        return archive_step(raw, filename), "attempt_zip"
    require(len(raw) <= MAX_STEP, "log_checkout_acima_do_limite", "inconclusive")
    return raw, "step_api"


LOG_PREFIX = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?Z ")


def checkout_identity(raw, number):
    try:
        lines = raw.decode("utf-8").splitlines()
    except UnicodeError as exc:
        raise ObservationError("inconclusive", "log_checkout_invalido") from exc
    log_command = "[command]/usr/bin/git log -1 --format=%H"
    checkout_command = "[command]/usr/bin/git checkout --progress --force "
    fetch_command = ("[command]/usr/bin/git -c protocol.version=2 fetch --no-tags --prune "
                     "--no-recurse-submodules --depth=1 origin +")
    proof, refs, fetches = [], [], []
    previous = None
    for index, line in enumerate(lines):
        prefix = LOG_PREFIX.match(line)
        if not prefix:
            require(previous != log_command, "log_checkout_invalido", "inconclusive")
            previous = None
            continue
        value = line[prefix.end():]
        if previous == log_command:
            require(matches(SHA, value), "sha_checkout_indeterminado", "inconclusive")
            proof.append((index, value))
        if value.startswith(checkout_command):
            refs.append((index, value.removeprefix(checkout_command)))
        if value.startswith(fetch_command):
            fetches.append((index, value.removeprefix(fetch_command)))
        previous = value
    require(len(proof) == len(refs) == len(fetches) == 1 and previous != log_command,
            "prova_checkout_ambigua_ou_ausente", "inconclusive")
    checkout_index, ref = refs[0]
    proof_index, sha = proof[0]
    fetch_index, fetched = fetches[0]
    require(ref in {f"refs/pull/{number}/merge", f"refs/remotes/pull/{number}/merge"},
            "ref_checkout_divergente")
    require(fetch_index < checkout_index < proof_index and fetched == f"{sha}:{ref}",
            "sequencia_checkout_indeterminada", "inconclusive")
    return sha


def verified_profile(tools, budget, tested, pr):
    commit = budget.api(tools, f"repos/{REPO}/git/commits/{tested}", missing=True)
    parents = commit.get("parents")
    tree = commit.get("tree") or {}
    require(commit.get("sha") == tested and isinstance(parents, list)
            and len(parents) == 2 and all(isinstance(parent, dict) and matches(SHA, parent.get("sha"))
                                         for parent in parents)
            and matches(SHA, tree.get("sha")), "identidade_checkout_indeterminada", "inconclusive")
    require([parent["sha"] for parent in parents] == [pr["base_sha"], pr["head_sha"]],
            "pais_checkout_divergentes")
    tree_oid = tree["sha"]
    contents = budget.api(tools, f"repos/{REPO}/git/trees/{tree_oid}?recursive=1", missing=True)
    require(contents.get("sha") == tree_oid and contents.get("truncated") is False
            and isinstance(contents.get("tree"), list), "arvore_checkout_indeterminada", "inconclusive")
    files = [entry for entry in contents["tree"] if entry.get("path") == WORKFLOW]
    require(len(files) == 1 and files[0].get("sha") == WORKFLOW_BLOB
            and files[0].get("mode") == "100644" and files[0].get("type") == "blob",
            "perfil_workflow_desconhecido", "inconclusive")


def evidence_ci(obs, args, pr, selected, workflow, budget):
    obs.stage("checkout")
    run_id, attempt = selected["id"], selected["run_attempt"]
    path = f"repos/{REPO}/actions/runs/{run_id}/attempts/{attempt}"
    run = budget.api(obs.tools, path, missing=True)
    require(run.get("id") == run_id and run.get("run_attempt") == attempt
            and candidate_run(run, workflow, pr, args.since)
            and run.get("run_number") == selected["run_number"]
            and run.get("created_at") == selected["created_at"]
            and run.get("status") == selected["status"] == "completed"
            and run.get("conclusion") == selected.get("conclusion"), "tentativa_ci_divergente")
    link = pr_link(run, args.pr, pr)
    selected_link = pr_link(selected, args.pr, pr)
    require(link in {"linked", "checkout"} and selected_link in {"linked", "checkout"},
            "vinculo_pr_indeterminado", "inconclusive")
    run_view = run_projection(run)
    obs.identity["run"] = run_view
    require(run_view["conclusion"] not in (None, "skipped", "neutral"),
            "conclusao_ci_insuficiente", "inconclusive")
    document = budget.api(obs.tools, path + "/jobs?per_page=100", pages=True, missing=True)
    jobs = complete_pages(document, "jobs")
    require(len(jobs) == 1 and jobs[0].get("name") == "testes" and jobs[0].get("workflow_name") == "CI",
            "job_ci_indeterminado", "inconclusive")
    job = jobs[0]
    require(job.get("run_id") == run_id and job.get("run_attempt") == attempt
            and job.get("head_sha") == pr["head_sha"], "job_ci_divergente")
    code = job.get("conclusion")
    require(job.get("status") == "completed" and isinstance(code, str)
            and code in CONCLUSIONS - {"skipped", "neutral"}, "conclusao_job_insuficiente", "inconclusive")
    checkout = unique_step(job, CHECKOUT_STEP, 2)
    suite = unique_step(job, TEST_STEP, 4)
    obs.identity["job"] = {"id": job["id"], "name": "testes", "status": "completed", "conclusion": code,
                           "started_at": utc_or_none(job.get("started_at")),
                           "completed_at": utc_or_none(job.get("completed_at"))}
    require(checkout.get("status") == "completed" and checkout.get("conclusion") == "success",
            "checkout_sem_prova", "inconclusive")
    raw, source = checkout_log(obs.tools, budget, path, job["id"], checkout["number"])
    tested = checkout_identity(raw, args.pr)
    verified_profile(obs.tools, budget, tested, pr)
    obs.identity["tested_sha"] = tested
    obs.identity["checkout_source"] = {"kind": source, "step": checkout["number"]}
    cls = run_view["conclusion"]
    require((cls == "success") == (code == "success"), "conclusoes_ci_conflitantes", "inconclusive")
    if cls == "success":
        require(suite.get("status") == "completed" and suite.get("conclusion") == "success",
                "suite_obrigatoria_sem_sucesso", "inconclusive")
    obs.record("checkout_conferido", {"sha": tested, "job": job["id"], "step": checkout["number"],
                                    "workflow_blob": WORKFLOW_BLOB})
    return "ok" if cls == "success" else "failed"


def recheck_ci(obs, args, prior, pr, workflow_id, budget):
    try:
        obs.stage("recheck")
        run = latest_run(obs, args, pr, workflow_id, budget)
        require(read_pr(obs, args, budget, prior) == pr, "pr_mudou")
        obs.stage("recheck")
        return run
    except WaitExpired:
        raise ObservationError("error", "releitura_ci_fora_do_prazo") from None


def discard_checkout(obs):
    obs.checks = [check for check in obs.checks if check["id"] != "checkout"]
    obs.identity.update(job=None, tested_sha=None, checkout_source=None)


def ci(obs, args, prior=None, clock=Clock, *, entered=None):
    if entered is None:
        entered = clock.monotonic(), clock.epoch()
    limits = ci_limits(obs.tools)
    budget = CiBudget(clock, args.since, limits, entered)
    failures = 0
    obs.tools.check_gh(timeout=budget.timeout())
    obs.repository(timeout=budget.timeout())
    budget.completed_in_time()
    pr = read_pr(obs, args, budget, prior)
    obs.record("pr_conferido", pr)
    obs.stage("workflow")
    workflow = budget.api(obs.tools, f"repos/{REPO}/actions/workflows/ci.yml", missing=True)
    require(workflow.get("path") == WORKFLOW and workflow.get("name") == "CI"
            and positive(workflow.get("id")), "workflow_ci_indeterminado", "inconclusive")
    workflow_id = workflow["id"]
    obs.identity["workflow"] = {"id": workflow_id, "path": WORKFLOW}
    obs.identity["event"] = "pull_request"
    obs.record("workflow_conferido", obs.identity["workflow"])

    confirming = False
    proof = None
    while True:
        obs.stage("wait")
        started = clock.monotonic()
        final_window = budget.spot or started >= budget.final_window
        rechecking = confirming or final_window
        try:
            run = (recheck_ci(obs, args, prior, pr, workflow_id, budget) if rechecking
                   else latest_run(obs, args, pr, workflow_id, budget))
        except WaitExpired:
            raise ObservationError("error", "prazo_consulta_ci_esgotado") from None
        except ObservationError as exc:
            if exc.status != "error" or clock.monotonic() >= budget.deadline:
                raise
            failures += 1
            if failures >= limits["failures"] or budget.spot:
                raise ObservationError("error", "consulta_ci_falhou") from None
            budget.retry(started)
            continue
        failures = 0
        obs.identity["run"] = run_projection(run) if run else None

        if proof is not None:
            tested_run, outcome, evidence_error = proof
            proof = None
            if run and run["status"] != "completed":
                discard_checkout(obs)
            elif not run or run_projection(run) != run_projection(tested_run) or (
                pr_link(run, args.pr, pr) != pr_link(tested_run, args.pr, pr)
            ):
                discard_checkout(obs)
                raise ObservationError("mismatch", "tentativa_ci_mudou")
            else:
                if evidence_error is not None:
                    obs.stage("checkout")
                    raise evidence_error
                obs.record("fontes_revalidadas")
                if outcome == "failed":
                    obs.stage("result")
                    raise ObservationError("failed", "ci_obrigatorio_falhou")
                return

        if run and run["status"] == "completed":
            try:
                proof = (run, evidence_ci(obs, args, pr, run, workflow_id, budget), None)
            except ObservationError as exc:
                proof = (run, None, exc)
            except WaitExpired:
                raise ObservationError("error", "prova_ci_fora_do_prazo") from None
            confirming = True
            continue
        if run is None and (clock.monotonic() >= budget.absence or budget.spot):
            if rechecking:
                raise ObservationError("absent", "run_ci_ausente")
            confirming = True
            continue
        if run and final_window:
            raise ObservationError("pending", "run_ci_pendente")

        confirming = False
        budget.pause(started, absent=run is None)


STATUS_CODES = {"ok": 0, "failed": 1, "invalid_input": 2, "mismatch": 3, "absent": 4,
                "pending": 5, "inconclusive": 6, "error": 7}
STATUS_LABELS = {"ok": "conferido", "failed": "falha comprovada", "invalid_input": "entrada inválida",
                 "mismatch": "divergente", "absent": "ausente", "pending": "pendente",
                 "inconclusive": "inconclusivo", "error": "erro"}
PHASES = ("repository", "git", "approval", "distribution", "pull_request", "workflow",
          "wait", "checkout", "recheck", "result", "receipt")
NEXT_ACTION = {
    "failed": "examinar_falha_ci", "invalid_input": "corrigir_entrada",
    "mismatch": "conferir_identidades", "absent": "conferir_disparo_ci",
    "pending": "observar_tentativa_vigente", "inconclusive": "conferir_evidencia",
    "error": "corrigir_leitura_ou_destino",
}
MAX_RECEIPT = 64 * 1024


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ObservationError("invalid_input", "argumentos_invalidos")


def integer_argument(text):
    if not re.fullmatch(r"[1-9][0-9]{0,18}", text) or not positive(int(text)):
        raise argparse.ArgumentTypeError("ID inválido")
    return int(text)


def path_argument(text):
    path = Path(text)
    if not path.is_absolute() or ".." in path.parts or "\0" in text or "\n" in text:
        raise argparse.ArgumentTypeError("caminho inválido")
    return path


def cli_args(argv, clock):
    parser = Parser(description=__doc__, allow_abbrev=False)
    modes = parser.add_subparsers(dest="mode", required=True)
    pre = modes.add_parser("preflight", help="Conferir o candidato e a distribuição", allow_abbrev=False)
    ci_parser = modes.add_parser("ci", help="Observar o CI do PR e provar o checkout", allow_abbrev=False)
    for mode in (pre, ci_parser):
        mode.add_argument("--repo", required=True)
        mode.add_argument("--head", required=True)
        mode.add_argument("--receipts-root", required=True, type=path_argument)
        mode.add_argument("--receipt", required=True, type=path_argument)
    pre.add_argument("--issue", required=True, type=integer_argument)
    pre.add_argument("--worktree", required=True, type=path_argument)
    for name in ("baseline", "candidate", "checkpoint", "branch", "remote-head", "expected-version"):
        pre.add_argument(f"--{name}", required=True)
    pre.add_argument("--version-policy", choices=("bump", "same"), required=True)
    pre.add_argument("--approval-comment", required=True, type=integer_argument)
    ci_parser.add_argument("--pr", required=True, type=integer_argument)
    ci_parser.add_argument("--since", required=True)
    ci_parser.add_argument("--preflight-receipt", type=path_argument)

    args = parser.parse_args(argv)
    require(args.repo == REPO and matches(SHA, args.head), "argumentos_invalidos", "invalid_input")
    if args.mode == "preflight":
        require(all((
            matches(SHA, args.baseline), matches(SHA, args.candidate),
            args.remote_head == "absent" or matches(SHA, args.remote_head),
            matches(VERSION, args.expected_version),
            len(args.branch) <= 200, len(args.checkpoint) <= 200,
            matches(BRANCH, args.branch), matches(CHECKPOINT, args.checkpoint),
        )), "argumentos_invalidos", "invalid_input")
        require(BRANCH.fullmatch(args.branch)[1] == str(args.issue)
                and CHECKPOINT.fullmatch(args.checkpoint)[1] == str(args.issue),
                "argumentos_invalidos", "invalid_input")
    else:
        try:
            since = utc_timestamp(args.since)
        except ValueError as exc:
            raise ObservationError("invalid_input", "inicio_utc_invalido") from exc
        require(since <= clock.epoch(), "inicio_utc_invalido", "invalid_input")
    return args


RECEIPT_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def entry_exists(directory, name):
    try:
        os.stat(name, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return True


def require_outside_git(directory):
    if entry_exists(directory, ".git") or all(
        entry_exists(directory, marker) for marker in ("HEAD", "objects", "config")
    ):
        raise ValueError("receipt inside repository")


def require_private_directory(directory):
    attrs = os.fstat(directory)
    if attrs.st_uid != os.geteuid() or attrs.st_mode & 0o077:
        raise ValueError("receipt directory is not private")


def walk_receipt_dirs(stack, directory, parts, *, private=False):
    for component in parts:
        directory = os.open(component, RECEIPT_DIR_FLAGS, dir_fd=directory)
        stack.callback(os.close, directory)
        require_outside_git(directory)
        if private:
            require_private_directory(directory)
    return directory


@contextlib.contextmanager
def receipt_parent(root, root_fd, path):
    relative = path.relative_to(root)
    if not relative.parts or ".." in relative.parts:
        raise ValueError("invalid receipt name")
    with contextlib.ExitStack() as stack:
        yield walk_receipt_dirs(stack, root_fd, relative.parent.parts, private=True)


class ReceiptDestination(NamedTuple):
    root: Path
    root_fd: int
    path: Path
    parent_fd: int


@contextlib.contextmanager
def receipt_destination(root, path):
    with contextlib.ExitStack() as stack:
        base = os.open("/", RECEIPT_DIR_FLAGS)
        stack.callback(os.close, base)
        require_outside_git(base)
        root_fd = walk_receipt_dirs(stack, base, root.parts[1:])
        require_private_directory(root_fd)
        parent_fd = stack.enter_context(receipt_parent(root, root_fd, path))
        yield ReceiptDestination(root, root_fd, path, parent_fd)


def assert_new_receipt(directory, name):
    if entry_exists(directory, name):
        raise FileExistsError()


def file_identity(attrs):
    return attrs.st_dev, attrs.st_ino


def verify_receipt_location(dest):
    with receipt_destination(dest.root, dest.path) as current:
        for expected, observed in ((dest.root_fd, current.root_fd),
                                   (dest.parent_fd, current.parent_fd)):
            if file_identity(os.fstat(expected)) != file_identity(os.fstat(observed)):
                raise ValueError("receipt directory changed")


@contextlib.contextmanager
def temporary_receipt(directory):
    # Sem nome provisório para outro escritor substituir durante a limpeza.
    unnamed = getattr(os, "O_TMPFILE", None)
    if unnamed is None:
        raise OSError("anonymous receipt unsupported")
    fd = os.open(".", unnamed | os.O_WRONLY, 0o600, dir_fd=directory)
    try:
        yield fd
    finally:
        os.close(fd)


def write_receipt(dest, payload):
    data = (json.dumps(payload, ensure_ascii=True, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")
    if len(data) > MAX_RECEIPT:
        raise ValueError("receipt limit")
    verify_receipt_location(dest)
    with temporary_receipt(dest.parent_fd) as fd:
        with os.fdopen(fd, "wb", closefd=False) as output:
            os.fchmod(fd, 0o600)
            output.write(data)
            output.flush()
            os.fsync(fd)
        verify_receipt_location(dest)
        # Seguir apenas o link do kernel para o descritor que esta invocação abriu.
        os.link(f"/proc/self/fd/{fd}", dest.path.name, dst_dir_fd=dest.parent_fd, follow_symlinks=True)
        os.fsync(dest.parent_fd)
        verify_receipt_location(dest)
        entry = os.stat(dest.path.name, dir_fd=dest.parent_fd, follow_symlinks=False)
        if (file_identity(entry) != file_identity(os.fstat(fd)) or entry.st_uid != os.geteuid()
                or stat.S_IMODE(entry.st_mode) != 0o600):
            raise ValueError("published receipt changed")
        # Em caso de falha pós-link, preserve o nome público cuja posse pode ter mudado.


def fields(value, *keys):
    return isinstance(value, dict) and set(value) == set(keys)


def validate_preflight_identity(identity):
    if (not fields(identity, "issue", "baseline_sha", "candidate_sha", "head_sha", "branch",
                   "remote_branch", "checkpoint", "spec", "version")
            or not all(matches(SHA, identity[name]) for name in ("head_sha", "candidate_sha", "baseline_sha"))
            or not positive(identity["issue"]) or not matches(BRANCH, identity["branch"])
            or len(identity["branch"]) > 200
            or BRANCH.fullmatch(identity["branch"])[1] != str(identity["issue"])):
        raise ValueError("receipt identity")
    remote = identity["remote_branch"]
    if (not fields(remote, "state", "sha")
            or not ((remote["state"] == "present" and matches(SHA, remote["sha"]))
                    or (remote["state"] == "absent" and remote["sha"] is None))):
        raise ValueError("receipt remote")
    checkpoint = identity["checkpoint"]
    if (not fields(checkpoint, "ref", "object", "target")
            or not matches(CHECKPOINT, checkpoint["ref"]) or len(checkpoint["ref"]) > 200
            or CHECKPOINT.fullmatch(checkpoint["ref"])[1] != str(identity["issue"])
            or not matches(SHA, checkpoint["object"]) or checkpoint["target"] != identity["candidate_sha"]
            or checkpoint["object"] == checkpoint["target"]):
        raise ValueError("receipt checkpoint")
    spec = identity["spec"]
    if (not fields(spec, "type", "blob", "comment_id", "content_sha256", "approval_comment", "label_event")
            or not positive(spec["approval_comment"]) or not positive(spec["label_event"])
            or not (
                (spec["type"] == "complete" and matches(SHA, spec["blob"])
                 and spec["comment_id"] is None and spec["content_sha256"] is None)
                or (spec["type"] == "short" and spec["blob"] is None and positive(spec["comment_id"])
                    and matches(SHA256, spec["content_sha256"]))
            )):
        raise ValueError("receipt spec")
    version = identity["version"]
    version_fields = ("expected", "baseline", "claude", "codex", "generated_marker")
    if (not fields(version, "policy", *version_fields)
            or any(not matches(VERSION, version[name]) for name in version_fields)
            or any(version[name] != version["expected"] for name in ("claude", "codex", "generated_marker"))
            or not version_policy_matches(version["policy"], version["baseline"], version["expected"])):
        raise ValueError("receipt version")


def validate_preflight_checks(checks, repo, identity):
    distro = ("builder_blob", "claude_blob", "codex_blob", "marketplace_blob", "inventory_blob")
    if (not all(fields(check, "id", "status", "reason", "evidence") and check["status"] == "ok"
                for check in checks)
            or [(check["id"], check["reason"]) for check in checks] != [
                ("repository", "repositorio_conferido"), ("git", "git_conferido"),
                ("approval", "identidade_normativa_conferida"), ("distribution", "pacote_estrutural_conferido"),
                ("recheck", "fontes_revalidadas"),
            ]):
        raise ValueError("receipt observations")
    repo_seen, git_seen, approved, package, repeated = (check["evidence"] for check in checks)
    if (not same_json(repo_seen, {"id": repo["id"]})
            or not same_json(git_seen, {"baseline_sha": identity["baseline_sha"],
                                      "remote_head_sha": identity["remote_branch"]["sha"]})
            or not same_json(approved, identity["spec"]) or repeated is not None
            or not fields(package, *distro, "generated_version", "reviewer_parity", "opencode_parity")
            or any(not matches(SHA, package[name]) for name in distro)
            or package["generated_version"] != identity["version"]["expected"]
            or any(package[name] not in ("evidencia_pendente", "fora_do_diff")
                   for name in ("reviewer_parity", "opencode_parity"))):
        raise ValueError("receipt evidence")


def load_preflight_receipt(dest, path):
    with receipt_parent(dest.root, dest.root_fd, path) as directory:
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, "rb") as stream:
            attrs = os.fstat(stream.fileno())
            if (not stat.S_ISREG(attrs.st_mode) or stat.S_IMODE(attrs.st_mode) != 0o600
                    or attrs.st_uid != os.geteuid()):
                raise ValueError("receipt permissions")
            raw = stream.read(MAX_RECEIPT + 1)
    if len(raw) > MAX_RECEIPT:
        raise ValueError("receipt limit")
    row = decode(raw)
    keys = {"schema_version", "mode", "status", "exit_code", "repository", "started_at",
            "observed_at", "identity", "checks", "metrics", "next_action"}
    if (not isinstance(row, dict) or set(row) != keys
            or type(row["schema_version"]) is not int or row["schema_version"] != 1
            or row["mode"] != "preflight" or row["status"] != "ok"
            or type(row["exit_code"]) is not int or row["exit_code"] != 0
            or not utc_or_none(row["started_at"]) or not utc_or_none(row["observed_at"])
            or not isinstance(row["checks"], list) or not isinstance(row["metrics"], dict)
            or not isinstance(row["next_action"], str)):
        raise ValueError("receipt contract")
    metrics, checks = row["metrics"], row["checks"]
    if (set(metrics) != {"elapsed_ms", "api_requests", "poll_queries"}
            or any(type(value) is not int or value < 0 for value in metrics.values())
            or metrics["poll_queries"] != 0 or row["next_action"] != "conferir_publicacao_manual"):
        raise ValueError("receipt observations")
    repo, identity = row["repository"], row["identity"]
    if (not fields(repo, "id", "name") or not positive(repo["id"])
            or not isinstance(repo["name"], str)
            or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo["name"])):
        raise ValueError("receipt identity")
    validate_preflight_identity(identity)
    validate_preflight_checks(checks, repo, identity)
    # Campos históricos são inertes. Só o subconjunto de correlação segue para o modo CI.
    return {"repository": repo, "identity": {
        name: identity[name] for name in ("head_sha", "branch", "baseline_sha")
    }}


def initial_identity(args):
    if args.mode == "preflight":
        return {
            "issue": args.issue, "baseline_sha": args.baseline, "candidate_sha": args.candidate,
            "head_sha": args.head, "branch": args.branch, "remote_branch": None,
            "checkpoint": {"ref": args.checkpoint, "object": None, "target": None},
            "spec": None, "version": {"policy": args.version_policy, "expected": args.expected_version,
                                      "baseline": None, "claude": None, "codex": None, "generated_marker": None},
        }
    return {"pr": args.pr, "expected_head_sha": args.head, "head_sha": None, "branch": None,
            "base_sha": None, "since": args.since, "workflow": None, "event": None,
            "run": None, "job": None, "tested_sha": None, "checkout_source": None}


def make_receipt(obs, status, started_at, started):
    checks = sorted(obs.checks, key=lambda check: PHASES.index(check["id"]))
    if status == "ok":
        action = "conferir_publicacao_manual" if obs.mode == "preflight" else "encaminhar_evidencia_para_revisao"
    else:
        action = NEXT_ACTION[status]
    return {
        "schema_version": 1, "mode": obs.mode, "status": status, "exit_code": STATUS_CODES[status],
        "repository": {"name": REPO, "id": obs.repo_id},
        "started_at": started_at, "observed_at": utc_now(), "identity": obs.identity,
        "checks": checks, "metrics": {
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "api_requests": obs.tools.api_requests, "poll_queries": obs.tools.poll_queries,
        }, "next_action": action,
    }


def report(receipt, persistence):
    identity = receipt["identity"]
    print(f"Publicação assistida · {receipt['mode']} · observação · "
          f"{STATUS_LABELS[receipt['status']]} ({receipt['exit_code']})")
    print(f"persistencia={persistence}")
    print(f"Repositório {receipt['repository']['name']}")
    if receipt["mode"] == "preflight":
        print(f"Issue #{identity['issue']} · branch {identity['branch']}")
        print(f"Baseline {identity['baseline_sha']} · candidato {identity['candidate_sha']}")
        print(f"Head {identity['head_sha']} · versão esperada {identity['version']['expected']}")
        spec = identity.get("spec")
        if spec is not None:
            if spec["type"] == "complete":
                print(f"Spec aprovada no blob {spec['blob']} · comentário {spec['approval_comment']}")
            else:
                print(f"Spec curta no comentário {spec['comment_id']} · SHA-256 {spec['content_sha256']}")
    else:
        print(f"PR #{identity['pr']} · head esperado {identity['expected_head_sha']}")
        if identity["head_sha"]:
            print(f"Head observado {identity['head_sha']} · base {identity['base_sha']}")
        if identity["workflow"]:
            print(f"Workflow {identity['workflow']['path']} ({identity['workflow']['id']})")
        if identity["run"]:
            run = identity["run"]
            print(f"Run {run['id']} · tentativa {run['attempt']} · {run['conclusion'] or run['status']}")
            print(run["url"])
        if identity["tested_sha"]:
            print(f"SHA testado {identity['tested_sha']} · job {identity['job']['id']}")
    for check in receipt["checks"]:
        print(f"- {check['id']} · {check['reason'].replace('_', ' ')}")
    action = receipt["next_action"] if persistence == "confirmada" else NEXT_ACTION["error"]
    print(f"Próxima ação · {action.replace('_', ' ')}")


def main(argv=None, *, tools_factory=Tools, clock=Clock):
    entered = clock.monotonic(), clock.epoch()
    started, started_at = time.monotonic(), utc_now()
    with contextlib.ExitStack() as stack:
        try:
            args = cli_args(argv, clock)
            dest = stack.enter_context(receipt_destination(args.receipts_root, args.receipt))
            assert_new_receipt(dest.parent_fd, args.receipt.name)
            prior = load_preflight_receipt(dest, args.preflight_receipt) if (
                args.mode == "ci" and args.preflight_receipt is not None
            ) else None
        except (OSError, ValueError, RecursionError, ObservationError) as exc:
            reason = exc.reason if isinstance(exc, ObservationError) else "caminho_ou_recibo_invalido"
            print(f"Publicação assistida · entrada inválida (2) · {reason.replace('_', ' ')}")
            print("persistencia=nao-iniciada")
            return 2
        try:
            scratch = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="fabrica-publicacao-", dir="/tmp")))
        except OSError:
            print("Publicação assistida · erro (7) · diretório temporário indisponível")
            print("persistencia=nao-iniciada")
            return 7
        obs = Observation(args.mode, tools_factory(scratch), initial_identity(args))
        try:
            if args.mode == "preflight":
                obs.tools.check_gh()
                preflight(obs, args)
            else:
                ci(obs, args, prior, clock, entered=entered)
            status = "ok"
        except ObservationError as exc:
            status = exc.status
            obs.record(exc.reason, status=status)
        except WaitExpired:
            status = "error"
            obs.record("prazo_consulta_ci_esgotado", status=status)
        except (CommandError, OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError):
            status = "error"
            obs.record("dados_indisponiveis", status=status)
        except KeyboardInterrupt:
            print("Publicação assistida · erro (7) · observação interrompida")
            print("persistencia=nao-iniciada")
            return 7
        receipt = make_receipt(obs, status, started_at, started)
        try:
            write_receipt(dest, receipt)
        except (OSError, ValueError, KeyboardInterrupt):
            report(receipt, "indeterminada")
            print("Saída (7) · falha ao gravar recibo")
            return STATUS_CODES["error"]
        report(receipt, "confirmada")
        return STATUS_CODES[status]


if __name__ == "__main__":
    raise SystemExit(main())
