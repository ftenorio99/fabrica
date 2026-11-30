#!/usr/bin/env python3
"""Fixtures offline da SPEC-270."""

import ctypes
import errno
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
MODULE = importlib.util.spec_from_file_location("publication_check", ROOT / "scripts/publication-check.py")
p = importlib.util.module_from_spec(MODULE)
MODULE.loader.exec_module(p)
BRANCH = "feat/42-confere-publicacao"
TAG = "refs/tags/checkpoint/42-candidato"
ISSUE = f"repos/{p.REPO}/issues/42"
API = f"repos/{p.REPO}"
OWNER = 36052283
SENTINEL = "dado-neutro-8dad975cf8"
ENV = p.isolated_env()
WHEN = "2026-11-30T10:00:00Z"
LATER = "2026-11-30T10:01:00Z"
LATEST = "2026-11-30T10:02:00Z"
FIXTURE_BASE_VERSION = "2.9.9"
FIXTURE_BUMP_VERSION = "2.10.0"


def deny_network():
    # A regra é herdada por Git, gh simulado e pelo builder das fixtures.
    lib = ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
    lib.seccomp_load.argtypes = [ctypes.c_void_p]
    lib.seccomp_release.argtypes = [ctypes.c_void_p]
    ctx = lib.seccomp_init(0x7fff0000)
    if not ctx:
        raise RuntimeError("filtro offline indisponível")
    try:
        for syscall in (b"socket", b"connect", b"io_uring_setup"):
            number = lib.seccomp_syscall_resolve_name(syscall)
            if lib.seccomp_rule_add(ctx, 0x00050000 | errno.EACCES, number, 0):
                raise RuntimeError("regra offline indisponível")
        if lib.seccomp_load(ctx):
            raise RuntimeError("isolamento offline indisponível")
    finally:
        lib.seccomp_release(ctx)


def git(cwd, *args):
    result = subprocess.run(["git", *args], cwd=cwd, env=ENV, capture_output=True, check=True)
    return result.stdout.decode("utf-8").strip()


def edit_manifest(path, **fields):
    value = json.loads(path.read_bytes())
    value.update(fields)
    path.write_text(json.dumps(value) + "\n")


def ref(branch, oid):
    return {"ref": f"refs/heads/{branch}", "object": {"type": "commit", "sha": oid}}


def comment(ident, body, when=WHEN, author=OWNER):
    return {"id": ident, "created_at": when, "updated_at": when, "body": body, "user": {"id": author}}


def label(ident, state="labeled", when=LATEST):
    return {"id": ident, "event": state, "created_at": when,
            "label": {"name": "spec-aprovada"}, "actor": {"id": OWNER}}


class OfflineTools(p.Tools):
    def __init__(self, scratch, responses):
        super().__init__(scratch)
        self.responses = responses
        self.calls = []

    def check_gh(self, *, timeout=15):
        pass

    def api(self, endpoint, **kwargs):
        self.api_requests += 1
        self.calls.append((endpoint, kwargs))
        if endpoint not in self.responses:
            raise AssertionError(f"unexpected local fixture query {endpoint}")
        value = self.responses[endpoint]
        return value() if callable(value) else value


class PreflightTest(unittest.TestCase):
    def setUp(self, *, manifest_root=ROOT):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.temp = Path(self.temp.name)
        self.home = self.temp / "home"
        self.home.mkdir()
        env = patch.dict(os.environ, {"HOME": str(self.home), "XDG_CONFIG_HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)
        self.clone = self.temp / "clone"
        self.clone.mkdir()
        self.scratch = self.temp / "scratch"
        self.scratch.mkdir(mode=0o700)
        git(self.clone, "init", "-b", "main", "--template=")
        git(self.clone, "config", "user.name", "Pessoa da fixture")
        git(self.clone, "config", "user.email", "fixture@example.invalid")
        git(self.clone, "remote", "add", "origin", f"https://github.com/{p.REPO}.git")
        paths = set(json.loads((ROOT / "codex/resources.json").read_bytes())["files"])
        paths.update((*p.MANIFESTS, p.BUILDER, ".claude-plugin/marketplace.json", "codex/resources.json"))
        for name in paths:
            target = self.clone / name
            target.parent.mkdir(parents=True, exist_ok=True)
            source = manifest_root if name in p.MANIFESTS else ROOT
            shutil.copy2(source / name, target)
        for name in p.MANIFESTS:
            edit_manifest(self.clone / name, version=FIXTURE_BASE_VERSION)
        (self.clone / ".gitignore").write_text(".worktrees/\nignored.txt\n")
        git(self.clone, "add", ".")
        git(self.clone, "commit", "-m", "baseline")
        self.base = git(self.clone, "rev-parse", "HEAD")
        self.worktree = self.clone / ".worktrees/42"
        git(self.clone, "worktree", "add", "-b", BRANCH, self.worktree, self.base)
        self.spec = self.worktree / "specs/SPEC-42.md"
        self.spec.parent.mkdir(exist_ok=True)
        self.spec.write_text("# Spec aprovada\n")
        (self.worktree / "feature.txt").write_text("candidato\n")
        self.commit()
        self.anchor()
        self.responses = {
            API: {"id": p.REPO_ID, "full_name": p.REPO, "owner": {"id": OWNER}},
            API + "/git/ref/heads/main": ref("main", self.base),
            API + f"/git/matching-refs/heads/{BRANCH}?per_page=100": [[]],
            ISSUE: {"state": "open", "number": 42, "labels": [{"name": "spec-aprovada"}], "comments": 1},
            ISSUE + "/comments?per_page=100": [[self.full_approval()]],
            ISSUE + "/timeline?per_page=100": [[label(10)]],
        }
        self.args = SimpleNamespace(worktree=self.worktree, issue=42, branch=BRANCH, checkpoint=TAG,
                                    baseline=self.base, candidate=self.head, head=self.head,
                                    remote_head="absent", approval_comment=11,
                                    expected_version=FIXTURE_BASE_VERSION, version_policy="same")

    def commit(self):
        git(self.worktree, "add", "-A")
        git(self.worktree, "commit", "-m", "candidato")
        self.head = git(self.worktree, "rev-parse", "HEAD")

    def prepare_version_bump(self):
        for name in p.MANIFESTS:
            edit_manifest(self.worktree / name, version=FIXTURE_BUMP_VERSION)
        self.commit()
        self.args.head = self.head
        self.args.expected_version = FIXTURE_BUMP_VERSION
        self.args.version_policy = "bump"

    def anchor(self):
        git(self.worktree, "tag", "-f", "-a", TAG.removeprefix("refs/tags/"), self.head, "-m", "candidato")

    def full_approval(self):
        blob = p.sha_of_blob(self.spec.read_bytes())
        return comment(11, f"{p.APPROVE} caminho=specs/SPEC-42.md blob={blob}", LATER)

    def set_comments(self, *comments):
        self.responses[ISSUE]["comments"] = len(comments)
        self.responses[ISSUE + "/comments?per_page=100"] = [list(comments)]

    def run_preflight(self):
        obs = p.Observation("preflight", OfflineTools(self.scratch, self.responses), {})
        p.preflight(obs, self.args)
        return obs

    def assert_outcome(self, status, reason):
        with self.assertRaises(p.ObservationError) as captured:
            self.run_preflight()
        self.assertEqual((captured.exception.status, captured.exception.reason), (status, reason))

    def snapshot(self):
        common = self.clone / ".git"
        candidates = [common / "worktrees/42/index", common / "worktrees/42/HEAD", common / "HEAD"]
        if (common / "packed-refs").is_file():
            candidates.append(common / "packed-refs")
        candidates.extend(path for folder in ("objects", "refs")
                          for path in (common / folder).rglob("*") if path.is_file())
        return {path.relative_to(common): hashlib.sha256(path.read_bytes()).digest()
                for path in candidates}

    def test_ca1_complete_and_ca2_original_git_untouched(self):
        (self.worktree / "ignored.txt").write_text(SENTINEL)
        git(self.clone, "pack-refs", "--all", "--prune")
        snapshot = self.snapshot()
        obs = self.run_preflight()
        self.assertEqual(obs.identity["spec"]["blob"], p.sha_of_blob(self.spec.read_bytes()))
        self.assertEqual(obs.identity["checkpoint"]["target"], self.head)
        self.assertEqual(obs.identity["version"]["generated_marker"], FIXTURE_BASE_VERSION)
        self.assertEqual(snapshot, self.snapshot())
        self.assertEqual(sum(endpoint == ISSUE for endpoint, _ in obs.tools.calls), 2)

    def test_ca1_short_and_ca3_edited_short(self):
        self.spec.unlink()
        self.commit()
        self.anchor()
        self.args.head = self.args.candidate = self.head
        body = f"<!-- fabrica:triagem -->\n**Atalho:** sim\n### Spec curta\ncontrato\n**Branch:** `{BRANCH}`\n"
        triage = comment(9, body)
        digest = hashlib.sha256(body.encode()).hexdigest()
        approval = comment(11, f"{p.APPROVE} comentario=9 sha256={digest}", LATER)
        self.set_comments(triage, approval)
        self.assertEqual(self.run_preflight().identity["spec"]["content_sha256"], digest)
        triage["updated_at"] = LATEST
        self.assert_outcome("mismatch", "spec_curta_divergente")

    def test_ca1_publication_commit_only_changes_versions(self):
        self.prepare_version_bump()
        obs = self.run_preflight()
        self.assertEqual(obs.identity["checkpoint"]["target"], self.args.candidate)
        self.assertEqual(obs.identity["version"]["generated_marker"], FIXTURE_BUMP_VERSION)
        (self.worktree / "feature.txt").write_text("mudança de escopo\n")
        self.commit()
        self.args.head = self.head
        self.assert_outcome("mismatch", "delta_publicacao_divergente")

    def test_ca2_detects_dirty_index_and_assume_unchanged(self):
        path = self.worktree / "feature.txt"
        path.write_text("outro\n")
        git(self.worktree, "add", "feature.txt")
        self.assert_outcome("mismatch", "worktree_suja")
        git(self.worktree, "reset", "--hard", "HEAD")
        git(self.worktree, "update-index", "--assume-unchanged", "feature.txt")
        path.write_text("outro\n")
        self.assert_outcome("mismatch", "worktree_suja")

    def test_ca2_untracked_branch_and_checkpoint(self):
        path = self.worktree / "untracked.txt"
        path.write_text("novo\n")
        self.assert_outcome("mismatch", "worktree_suja")
        path.unlink()
        self.args.branch = "feat/42-outra"
        self.assert_outcome("mismatch", "branch_local_divergente")
        self.args.branch = BRANCH
        git(self.worktree, "tag", "-f", "-a", TAG.removeprefix("refs/tags/"), self.base, "-m", "antigo")
        self.assert_outcome("mismatch", "checkpoint_divergente")

    def test_ca2_origin_worktree_remote_and_baseline(self):
        git(self.clone, "remote", "set-url", "--push", "origin", "https://example.invalid/fabrica.git")
        self.assert_outcome("mismatch", "origem_divergente")
        git(self.clone, "config", "--unset", "remote.origin.pushurl")
        self.args.worktree = self.clone
        self.assert_outcome("mismatch", "worktree_divergente")
        self.args.worktree = self.worktree
        branch_endpoint = API + f"/git/matching-refs/heads/{BRANCH}?per_page=100"
        self.responses[branch_endpoint] = [[ref(BRANCH, self.base)]]
        self.assert_outcome("mismatch", "branch_remota_divergente")
        self.responses[branch_endpoint] = [[]]
        self.responses[API + "/git/ref/heads/main"] = ref("main", self.head)
        snapshot = self.snapshot()
        self.assert_outcome("mismatch", "baseline_divergente")
        self.assertEqual(snapshot, self.snapshot())

    def test_ca2_rereads_remote(self):
        endpoint = API + "/git/ref/heads/main"
        observations = iter((self.base, self.head))
        self.responses[endpoint] = lambda: ref("main", next(observations))
        self.assert_outcome("mismatch", "fontes_mudaram")

    def test_ca3_approval_is_owner_label_and_exact_identity(self):
        self.set_comments(comment(11, self.full_approval()["body"], LATER, author=1))
        self.assert_outcome("inconclusive", "aprovacao_sem_identidade")
        self.set_comments(comment(11, self.full_approval()["body"].replace(p.sha_of_blob(self.spec.read_bytes()),
                                                                         "a" * 40), LATER))
        self.assert_outcome("mismatch", "spec_divergente")
        self.set_comments(self.full_approval())
        self.responses[ISSUE + "/timeline?per_page=100"][0].append(label(12, "unlabeled"))
        self.assert_outcome("mismatch", "aprovacao_ausente_ou_revogada")
        self.responses[ISSUE + "/timeline?per_page=100"] = [[label(10)]]
        self.set_comments(comment(12, self.full_approval()["body"], LATER))
        self.assert_outcome("inconclusive", "comentario_aprovacao_divergente")

    def test_ca3_quoted_or_agent_approval_is_not_a_declaration(self):
        line = self.full_approval()["body"]
        self.set_comments(comment(11, "~~~text\n" + line + "\n~~~"),
                          comment(12, "<!-- fabrica:spec -->\n" + line),
                          comment(13, "<!--\n" + line + "\n-->"))
        self.assert_outcome("inconclusive", "aprovacao_sem_identidade")
        item = self.full_approval()
        self.set_comments(comment(11, item["body"] + "\n" + item["body"], LATER))
        self.assert_outcome("inconclusive", "aprovacao_ambigua")

    def test_r1_b1_hidden_declaration_is_not_an_approval(self):
        directive = self.full_approval()["body"]
        for body in (
            f"<!-- nota --> <!-- comentário interno\n{directive}\n-->",
            f"<div hidden>\n{directive}\n</div>",
            f"> Registro citado\n{directive}",
            f"- Exemplo na lista\n{directive}",
            f"```text\n{directive}\n```",
            f"Exemplo `em código\n{directive}\ncontinua`",
        ):
            with self.subTest(context=body.splitlines()[0]):
                self.set_comments(comment(11, body, LATER))
                self.assert_outcome("inconclusive", "aprovacao_sem_identidade")
        body = f"<!-- nota --> <!-- outra nota -->\n\n{directive}\n"
        self.set_comments(comment(11, body, LATER))
        self.assertEqual(self.run_preflight().identity["spec"]["approval_comment"], 11)

    def test_r2_b1_indented_list_paragraph_keeps_lazy_line_inside_example(self):
        directive = self.full_approval()["body"]
        for marker, indentation in (("-", "  "), ("12.", "    ")):
            with self.subTest(marker=marker):
                example = f"{marker} Exemplo de linha, sem aprovação\n\n{indentation}A linha abaixo é um exemplo:\n"
                self.set_comments(comment(11, example + directive + "\n", LATER))
                self.assert_outcome("inconclusive", "aprovacao_sem_identidade")
                self.set_comments(comment(11, example + "\n" + directive + "\n", LATER))
                self.assertEqual(self.run_preflight().identity["spec"]["approval_comment"], 11)

    def test_r2_b1_literal_placeholder_does_not_hide_following_approval(self):
        directive = self.full_approval()["body"]
        body = f"Nota de revisão sobre o formato <owner/repo>.\n\n{directive}\n"
        self.set_comments(comment(11, body, LATER))
        self.assertEqual(self.run_preflight().identity["spec"]["approval_comment"], 11)

    def test_r1_b2_tag_cannot_replace_any_sha_of_commit(self):
        tag = git(self.worktree, "rev-parse", TAG)
        original = self.snapshot()
        for field, reason in (
            ("candidate", "tipo_objeto_git_divergente"),
            ("baseline", "tipo_objeto_git_divergente"),
            ("head", "head_local_divergente"),
        ):
            with self.subTest(field=field), patch.object(self.args, field, tag):
                self.assert_outcome("mismatch", reason)
                self.assertEqual(original, self.snapshot())
        self.assertEqual(self.run_preflight().identity["checkpoint"]["target"], self.head)

    def test_r1_i1_short_spec_must_name_the_checked_branch(self):
        self.spec.unlink()
        self.commit()
        self.anchor()
        self.args.head = self.args.candidate = self.head
        for branch in ("feat/42-outra-branch", BRANCH):
            body = (
                "<!-- fabrica:triagem -->\n**Atalho:** sim\n### Spec curta\n"
                f"**Objetivo:** conferir candidato\n**Branch:** `{branch}`\n"
            )
            digest = hashlib.sha256(body.encode()).hexdigest()
            self.set_comments(comment(9, body), comment(11, f"{p.APPROVE} comentario=9 sha256={digest}", LATER))
            if branch != BRANCH:
                self.assert_outcome("mismatch", "branch_spec_curta_divergente")
            else:
                self.assertEqual(self.run_preflight().identity["spec"]["type"], "short")

    def test_r2_i1_branch_inside_list_is_not_a_short_spec_field(self):
        self.spec.unlink()
        self.commit()
        self.anchor()
        self.args.candidate = self.args.head = self.head
        branch_field = f"**Branch:** `{BRANCH}`"
        example = ("<!-- fabrica:triagem -->\n**Atalho:** sim\n\n### Spec curta\n\n"
                   "- Exemplos de valores de branch\n\n  Exemplo sem valor normativo:\n")
        for separator in ("", "\n"):
            with self.subTest(top_level=bool(separator)):
                body = example + separator + branch_field + "\n"
                digest = hashlib.sha256(body.encode()).hexdigest()
                self.set_comments(comment(9, body), comment(11, f"{p.APPROVE} comentario=9 sha256={digest}", LATER))
                if separator:
                    self.assertEqual(self.run_preflight().identity["spec"]["type"], "short")
                else:
                    self.assert_outcome("inconclusive", "branch_spec_curta_indeterminada")

    def test_r1_i2_candidate_pair_and_json_types_are_verified_independently(self):
        claude, codex = [self.worktree / name for name in p.MANIFESTS]
        candidate_version = "2.10.1"
        published_version = "2.10.2"

        edit_manifest(claude, version=candidate_version, author={"name": "Pessoa", "optional": False})
        self.commit()
        self.anchor()
        self.args.candidate = self.head
        edit_manifest(claude, version=FIXTURE_BUMP_VERSION, author={"name": "Pessoa", "optional": 0})
        edit_manifest(codex, version=FIXTURE_BUMP_VERSION)
        self.commit()
        self.args.head = self.head
        self.args.expected_version = FIXTURE_BUMP_VERSION
        self.args.version_policy = "bump"
        self.assert_outcome("mismatch", "manifestos_divergentes")

        git(self.worktree, "reset", "--hard", self.args.candidate)
        edit_manifest(codex, version=candidate_version)
        self.commit()
        self.anchor()
        self.args.candidate = self.head
        edit_manifest(claude, version=published_version, author={"name": "Pessoa", "optional": 0})
        edit_manifest(codex, version=published_version)
        self.commit()
        self.args.head, self.args.expected_version = self.head, published_version
        self.assert_outcome("mismatch", "delta_publicacao_divergente")

        git(self.worktree, "reset", "--hard", self.args.candidate)
        edit_manifest(claude, version=published_version)
        edit_manifest(codex, version=published_version)
        self.commit()
        self.args.head = self.head
        self.assertEqual(self.run_preflight().identity["version"]["generated_marker"], published_version)

    def prepare_change(self, path, content):
        (self.worktree / path).write_text(content)
        self.commit()
        self.anchor()
        self.args.head = self.args.candidate = self.head

    def test_ca4_invalid_manifest_marketplace_and_inventory(self):
        path = self.worktree / p.MANIFESTS[0]
        original = path.read_text()
        edit_manifest(path, version=FIXTURE_BUMP_VERSION)
        self.commit()
        self.anchor()
        self.args.head = self.args.candidate = self.head
        self.assert_outcome("mismatch", "manifestos_divergentes")
        self.prepare_change(p.MANIFESTS[0], original)
        self.args.version_policy = "bump"
        self.assert_outcome("mismatch", "politica_versao_divergente")
        self.args.version_policy = "same"
        market = ".claude-plugin/marketplace.json"
        original = (self.worktree / market).read_text()
        self.prepare_change(market, original.replace('"./"', '"/tmp"'))
        self.assert_outcome("mismatch", "marketplace_divergente")
        self.prepare_change(market, original)
        self.prepare_change("codex/resources.json", '{"files":["../../fora"]}')
        self.assert_outcome("mismatch", "inventario_invalido")

    def test_ca4_ca8_candidate_cannot_run_builder_filter_or_fsmonitor(self):
        marker = self.temp / SENTINEL
        hook = self.temp / "hook"
        hook.write_text(f"#!/bin/sh\ntouch {marker}\n")
        hook.chmod(0o755)
        git(self.clone, "config", "core.fsmonitor", str(hook))
        git(self.clone, "config", "filter.exec.clean", str(hook))
        (self.worktree / ".gitattributes").write_text("feature.txt filter=exec\n")
        # Configuração usada apenas para criar a fixture é desativada no Git de preparação.
        git(self.clone, "config", "--unset", "filter.exec.clean")
        git(self.clone, "config", "--unset", "core.fsmonitor")
        resource = "scripts/check-gh.sh"
        self.prepare_change(resource, f"#!/bin/sh\ntouch {marker}\n")
        git(self.clone, "config", "core.fsmonitor", str(hook))
        git(self.clone, "config", "filter.exec.clean", str(hook))
        with patch.dict(os.environ, {"PATH": str(self.temp), "BASH_ENV": str(hook),
                                     "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.fsmonitor",
                                     "GIT_CONFIG_VALUE_0": str(hook)}):
            self.run_preflight()
        self.assertFalse(marker.exists())
        git(self.clone, "config", "--unset", "core.fsmonitor")
        git(self.clone, "config", "--unset", "filter.exec.clean")
        self.prepare_change(p.BUILDER, f"open({str(marker)!r}, 'w').close()\n")
        self.assert_outcome("inconclusive", "builder_candidato_divergente")
        self.assertFalse(marker.exists())


class FakeClock:
    def __init__(self, elapsed=0):
        self.now = elapsed
        self.waits = []

    def monotonic(self):
        return self.now

    def epoch(self):
        return p.utc_timestamp(WHEN) + self.now

    def sleep(self, seconds):
        self.waits.append(seconds)
        self.now += seconds


class CiTools(OfflineTools):
    def __init__(self, scratch, responses, clock, answers):
        super().__init__(scratch, responses)
        self.clock = clock
        self.answers = answers
        self.queries = []

    def run(self, executable, *args, **kwargs):
        if "--structured-query" not in args:
            return super().run(executable, *args, **kwargs)
        if tuple(args[-3:]) != (p.REPO, "a" * 40, "900"):
            raise AssertionError("consulta fora do workflow e head da fixture")
        timeout = kwargs["timeout"]
        self.queries.append((self.clock.now, timeout))
        value = self.answers[min(len(self.queries), len(self.answers)) - 1]
        if value is None:
            raise p.CommandError()
        if isinstance(value, dict):
            value = [value]
        if callable(value):
            value = value()
        return 0, json.dumps(value).encode("utf-8")


def workflows(*runs):
    return {"total_count": len(runs), "workflow_runs": list(runs)}


class CiTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.clock = FakeClock()
        self.args = SimpleNamespace(pr=69, head="a" * 40, since=WHEN)
        self.base, self.tested, self.tree = "b" * 40, "c" * 40, "d" * 40
        self.repo = {"id": p.REPO_ID, "full_name": p.REPO, "owner": {"id": OWNER}}
        self.pr = {"number": 69, "state": "open",
                   "head": {"repo": self.repo, "ref": BRANCH, "sha": self.args.head},
                   "base": {"repo": self.repo, "ref": "main", "sha": self.base}}
        self.run = {"id": 50, "run_attempt": 1, "run_number": 10, "workflow_id": 900,
                    "path": p.WORKFLOW, "head_sha": self.args.head, "head_branch": BRANCH,
                    "head_repository": self.repo, "event": "pull_request", "pull_requests": [],
                    "status": "completed", "conclusion": "success", "created_at": WHEN,
                    "updated_at": LATER, "run_started_at": WHEN}
        self.job = {"id": 60, "name": "testes", "workflow_name": "CI", "run_id": 50,
                    "run_attempt": 1, "status": "completed", "conclusion": "success",
                    "head_sha": self.args.head, "started_at": WHEN, "completed_at": LATER,
                    "steps": [{"number": 2, "name": p.CHECKOUT_STEP, "status": "completed", "conclusion": "success"},
                              {"number": 4, "name": p.TEST_STEP, "status": "completed", "conclusion": "success"}]}
        self.attempt_url = API + "/actions/runs/50/attempts/1"
        self.log_url = API + "/actions/jobs/60/steps/2/logs"
        self.archive_name = f"testes/2_{p.CHECKOUT_STEP.replace('/', '_')}.txt"
        self.git_commit = {"sha": self.tested, "tree": {"sha": self.tree},
                           "parents": [{"sha": self.base}, {"sha": self.args.head}]}
        self.workflow_entry = {"path": p.WORKFLOW, "mode": "100644", "type": "blob", "sha": p.WORKFLOW_BLOB}
        self.responses = {
            API: self.repo,
            API + "/pulls/69": self.pr,
            API + "/git/ref/heads/main": ref("main", self.base),
            API + "/actions/workflows/ci.yml": {"id": 900, "name": "CI", "path": p.WORKFLOW},
            self.attempt_url: lambda: self.run.copy(),
            self.attempt_url + "/jobs?per_page=100": [{"total_count": 1, "jobs": [self.job]}],
            self.log_url: self.step_log(),
            API + f"/git/commits/{self.tested}": self.git_commit,
            API + f"/git/trees/{self.tree}?recursive=1": {
                "sha": self.tree, "truncated": False, "tree": [self.workflow_entry]},
        }
        self.answers = [workflows(self.run)]

    def step_log(self, pr=69):
        ref_name = f"refs/remotes/pull/{pr}/merge"
        statements = [
            "[command]/usr/bin/git -c protocol.version=2 fetch --no-tags --prune "
            f"--no-recurse-submodules --depth=1 origin +{self.tested}:{ref_name}",
            f"[command]/usr/bin/git checkout --progress --force {ref_name}",
            "dado da fixture que deve permanecer isolado " + SENTINEL,
            "[command]/usr/bin/git log -1 --format=%H",
            self.tested,
        ]
        return "".join(f"2026-11-30T10:00:00.1234567Z {line}\n" for line in statements).encode("utf-8")

    def observe(self, prior=None):
        self.tools = CiTools(self.temp, self.responses, self.clock, self.answers)
        self.obs = p.Observation("ci", self.tools, {})
        p.ci(self.obs, self.args, prior, self.clock)
        return self.obs

    def check_ci(self, status, reason, prior=None):
        with self.assertRaises(p.ObservationError) as captured:
            self.observe(prior)
        self.assertEqual((captured.exception.status, captured.exception.reason), (status, reason))

    def test_ca5_step_is_bound_to_attempt_even_without_pr_link(self):
        obs = self.observe()
        self.assertEqual(obs.identity["tested_sha"], self.tested)
        self.assertEqual(obs.identity["head_sha"], self.args.head)
        self.assertEqual(obs.identity["run"]["attempt"], 1)
        self.assertEqual(obs.identity["checkout_source"], {"kind": "step_api", "step": 2})
        self.assertIn("/actions/runs/50/attempts/1", obs.identity["run"]["url"])
        self.assertEqual([path for path, _ in self.tools.calls if path.endswith("/logs")], [self.log_url])

    def test_ca6_verified_failure_and_insufficient_conclusions(self):
        self.run["conclusion"] = self.job["conclusion"] = "failure"
        self.job["steps"][1]["conclusion"] = "failure"
        self.check_ci("failed", "ci_obrigatorio_falhou")
        self.job["steps"][0]["conclusion"] = "failure"
        self.check_ci("inconclusive", "checkout_sem_prova")
        for conclusion in ("skipped", "neutral"):
            with self.subTest(conclusion=conclusion):
                self.run["conclusion"] = conclusion
                self.check_ci("inconclusive", "conclusao_ci_insuficiente")

    def test_ca6_wrong_job_and_attempt_cannot_supply_proof(self):
        self.job["run_attempt"] = 2
        self.check_ci("mismatch", "job_ci_divergente")
        self.job["run_attempt"] = 1
        self.responses[self.attempt_url] = {**self.run, "run_attempt": 2}
        self.check_ci("mismatch", "tentativa_ci_divergente")
        self.assertNotIn(self.log_url, [path for path, _ in self.tools.calls])

    def test_ca6_pr_identity_rejects_foreign_branch_base_and_closed_pr(self):
        self.pr["head"]["repo"] = {"id": 999, "full_name": "outra/fabrica"}
        self.check_ci("mismatch", "origem_ou_base_do_pr_divergente")
        self.pr["head"]["repo"] = self.repo
        self.pr["head"]["sha"] = "e" * 40
        self.check_ci("mismatch", "head_ou_ref_do_pr_divergente")
        self.pr["head"]["sha"] = self.args.head
        self.pr["base"]["sha"] = "e" * 40
        self.check_ci("mismatch", "base_do_pr_divergente")
        self.pr["state"] = "closed"
        self.check_ci("mismatch", "pr_fechado_ou_divergente")

    def test_ca6_ref_parents_and_workflow_blob_are_independent(self):
        self.responses[self.log_url] = self.step_log(68)
        self.check_ci("mismatch", "ref_checkout_divergente")
        self.responses[self.log_url] = self.step_log()
        self.git_commit["parents"].reverse()
        self.check_ci("mismatch", "pais_checkout_divergentes")
        self.git_commit["parents"].reverse()
        self.workflow_entry["sha"] = "e" * 40
        self.check_ci("inconclusive", "perfil_workflow_desconhecido")

    def test_ca6_doubled_checkout_evidence_is_inconclusive(self):
        self.responses[self.log_url] = self.step_log() * 2
        self.check_ci("inconclusive", "prova_checkout_ambigua_ou_ausente")

    def test_ca6_plausible_newer_run_with_unknown_origin_blocks_older_success(self):
        self.answers = [workflows(self.run, {**self.run, "id": 51, "run_number": 11,
                                            "created_at": LATER, "head_repository": None})]
        self.check_ci("inconclusive", "origem_run_indeterminada")
        self.assertNotIn(self.log_url, [path for path, _ in self.tools.calls])

    def test_r1_i3_old_incomplete_run_does_not_block_newest_relevant_proof(self):
        old = {**self.run, "id": 49, "run_number": 9, "head_repository": None}
        self.answers = [workflows(old, self.run)]
        self.assertEqual(self.observe().identity["tested_sha"], self.tested)
        self.assertIn(self.log_url, [path for path, _ in self.tools.calls])
        old["pull_requests"] = [{"number": self.args.pr, "head": {**self.pr["head"], "repo": "incompleto"},
                                 "base": self.pr["base"]}]
        self.answers = [workflows(self.run, old)]
        self.assertEqual(self.observe().identity["tested_sha"], self.tested)
        self.answers = [workflows(self.run, {**old, "run_number": 11})]
        self.check_ci("inconclusive", "origem_run_indeterminada")
        self.assertNotIn(self.log_url, [path for path, _ in self.tools.calls])

    @staticmethod
    def missing_log():
        raise p.ObservationError("inconclusive", "fonte_indisponivel")

    def archive(self, entries):
        import warnings
        output = p.io.BytesIO()
        with p.zipfile.ZipFile(output, "w", compression=p.zipfile.ZIP_DEFLATED) as archive:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                for path, contents in entries:
                    archive.writestr(path, contents)
        return output.getvalue()

    def test_ca6_and_ca8_archive_fallback_reads_step_only_and_is_bounded(self):
        self.responses[self.log_url] = self.missing_log
        endpoint = self.attempt_url + "/logs"
        self.responses[endpoint] = self.archive([("0_testes.txt", self.step_log())])
        self.check_ci("inconclusive", "log_checkout_indisponivel")
        self.responses[endpoint] = self.archive([(self.archive_name, self.step_log())])
        self.assertEqual(self.observe().identity["checkout_source"]["kind"], "attempt_zip")
        self.responses[endpoint] = self.archive([(self.archive_name, self.step_log())] * 2)
        self.check_ci("inconclusive", "step_ci_ambiguo")
        self.responses[endpoint] = self.archive([(self.archive_name, b"x" * (p.MAX_STEP + 1))])
        self.check_ci("inconclusive", "log_checkout_acima_do_limite")
        with patch.object(p, "MAX_ZIP", 32):
            self.check_ci("inconclusive", "arquivo_ci_acima_do_limite")

    def test_ca7_absence_at_600_excludes_other_workflow_event_head_and_window(self):
        self.clock = FakeClock(599)
        self.answers = [workflows(
            {**self.run, "id": 51, "workflow_id": 901},
            {**self.run, "id": 52, "event": "push"},
            {**self.run, "id": 53, "head_sha": "e" * 40},
            {**self.run, "id": 54, "created_at": "2026-11-30T09:59:59Z"},
        )]
        self.check_ci("absent", "run_ci_ausente")
        self.assertEqual([at for at, _ in self.tools.queries], [599, 600, 600])

    def test_ca7_pending_stops_at_global_deadline(self):
        self.clock = FakeClock(3598)
        self.answers = [workflows({**self.run, "status": "in_progress", "conclusion": None})]
        endpoint = API + "/git/ref/heads/main"
        base = self.responses[endpoint]
        reads = 0

        def finish_at_limit():
            nonlocal reads
            reads += 1
            if reads == 2:
                self.clock.now = 3600
            return base

        self.responses[endpoint] = finish_at_limit
        self.check_ci("pending", "run_ci_pendente")
        self.assertEqual(self.tools.queries, [(3598, 2)])
        self.assertEqual(reads, 2)
        self.assertEqual(self.clock.now, 3600)

    def test_ca7_five_failures_across_slices_and_reset_after_full_read(self):
        self.answers = [None] * 5
        self.check_ci("error", "consulta_ci_falhou")
        self.assertEqual([at for at, _ in self.tools.queries], [0, 30, 60, 90, 100])
        self.clock = FakeClock()
        self.answers = [None] * 4 + [workflows()] + [None] * 4 + [workflows(self.run)]
        self.assertEqual(self.observe().identity["tested_sha"], self.tested)
        self.assertEqual(len(self.tools.queries), 11)

    def test_ca7_paginated_incomplete_is_not_absence(self):
        self.clock = FakeClock(599)
        self.answers = [{"total_count": 2, "workflow_runs": [self.run]}]
        self.check_ci("error", "consulta_ci_falhou")
        self.assertEqual(len(self.tools.queries), 5)

    def test_ca7_new_pending_attempt_invalidates_all_old_evidence(self):
        self.answers.append(workflows({**self.run, "run_attempt": 2, "status": "queued", "conclusion": None}))
        self.clock = FakeClock(3580)
        self.check_ci("pending", "run_ci_pendente")
        self.assertEqual(self.obs.identity["run"]["attempt"], 2)
        self.assertIsNone(self.obs.identity["tested_sha"])
        self.assertNotIn("checkout", [item["id"] for item in self.obs.checks])

    def test_ca7_spot_read_never_starts_another_wait(self):
        self.answers = [workflows({**self.run, "status": "queued", "conclusion": None})]
        self.clock = FakeClock(3700)
        self.check_ci("pending", "run_ci_pendente")
        self.assertEqual(self.tools.queries, [(3700, 15)])
        self.assertEqual(self.clock.waits, [])

    def test_ca7_rechecks_after_proof_and_refuses_different_attempt(self):
        self.answers.append(workflows({**self.run, "run_attempt": 2}))
        self.check_ci("mismatch", "tentativa_ci_mudou")

    def test_r1_i4_required_reread_at_global_deadline_returns_error(self):
        self.clock = FakeClock(3599)
        endpoint = API + f"/git/trees/{self.tree}?recursive=1"
        tree = self.responses[endpoint]

        def tree_at_limit():
            self.clock.now = 3600
            return tree

        self.responses[endpoint] = tree_at_limit
        self.check_ci("error", "releitura_ci_fora_do_prazo")
        self.assertEqual(self.obs.identity["tested_sha"], self.tested)
        self.assertEqual(self.tools.queries, [(3599, 1)])

    def test_r1_i5_absent_and_pending_reread_identity(self):
        for start, runs in (
            (599, workflows()),
            (3598, workflows({**self.run, "status": "queued", "conclusion": None})),
        ):
            with self.subTest(start=start):
                self.clock = FakeClock(start)
                self.pr["head"]["sha"] = self.args.head

                def moved():
                    self.pr["head"]["sha"] = "e" * 40
                    return [runs]

                self.answers = [moved]
                self.check_ci("mismatch", "head_ou_ref_do_pr_divergente")
                pr_reads = [path for path, _ in self.tools.calls if path == API + "/pulls/69"]
                self.assertEqual(len(pr_reads), 2)

    def test_r2_i4_retries_transient_failure_during_terminal_reread(self):
        self.clock = FakeClock(600)
        self.answers = [workflows(), None, workflows()]
        self.check_ci("absent", "run_ci_ausente")
        self.assertEqual([at for at, _ in self.tools.queries], [600, 600, 630])

        self.clock = FakeClock(600)
        self.answers = [workflows()] + [None] * 5 + [workflows()]
        self.check_ci("error", "consulta_ci_falhou")
        self.assertEqual(len(self.tools.queries), 6)

        self.clock = FakeClock(3575)
        pending = workflows({**self.run, "status": "queued", "conclusion": None})
        self.answers = [pending, None, pending]
        self.check_ci("pending", "run_ci_pendente")
        times = [at for at, _ in self.tools.queries]
        self.assertEqual(times[:2], [3575, 3585])
        self.assertTrue(3585 < times[-1] < 3600)
        self.assertEqual(self.clock.now, times[-1])

    def test_r2_i5_pending_is_reread_after_the_last_wait(self):
        self.clock = FakeClock(3575)
        self.answers = [workflows({**self.run, "status": "queued", "conclusion": None})]
        sleep = self.clock.sleep

        def move_head_during_wait(seconds):
            self.assertGreater(seconds, 1)
            self.pr["head"]["sha"] = "e" * 40
            sleep(seconds)

        self.clock.sleep = move_head_during_wait
        self.check_ci("mismatch", "head_ou_ref_do_pr_divergente")
        self.assertGreater(self.tools.queries[-1][0], 3576)
        self.assertLessEqual(self.clock.now, 3600)

    def test_ca9_prior_is_a_hint_even_with_matching_fields(self):
        prior = {"repository": {"name": p.REPO, "id": p.REPO_ID},
                 "identity": {"head_sha": self.args.head, "branch": BRANCH, "baseline_sha": self.base}}
        self.assertEqual(self.observe(prior).identity["tested_sha"], self.tested)
        self.pr["head"]["sha"] = "e" * 40
        self.check_ci("mismatch", "head_ou_ref_do_pr_divergente", prior)

class IntegrationTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.output = self.temp / "output"
        self.output.mkdir(mode=0o700)
        self.bin = self.temp / "bin"
        self.bin.mkdir(mode=0o700)
        fake = self.bin / "gh"
        shutil.copy(ROOT / "scripts/fixtures/publication-check/gh.py", fake)
        fake.chmod(0o700)
        self.env = patch.dict(os.environ, {"GH_CONFIG_DIR": str(self.temp), "GH_TOKEN": SENTINEL})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.clock = FakeClock()

    def configure(self, endpoints, extra=None):
        import base64
        responses = {}
        for endpoint, value in endpoints.items():
            value = value() if callable(value) else value
            if isinstance(value, bytes):
                responses[endpoint] = {"binary": base64.b64encode(value).decode("ascii")}
            else:
                flags = ["--paginate", "--slurp"] if isinstance(value, list) else []
                responses[endpoint] = {"value": value, "flags": flags}
        responses.update(extra or {})
        (self.temp / "responses.json").write_text(json.dumps(responses, ensure_ascii=False))

    def invoke(self, argv, tools_type=p.Tools):
        stdout = p.io.StringIO()
        stderr = p.io.StringIO()
        with p.contextlib.redirect_stdout(stdout), p.contextlib.redirect_stderr(stderr):
            result = p.main(argv, tools_factory=lambda scratch: tools_type(
                scratch, binary_dir=(str(self.bin), "/usr/bin", "/bin")
            ), clock=self.clock)
        self.assertNotIn(SENTINEL, stdout.getvalue() + stderr.getvalue())
        return result, stdout.getvalue(), stderr.getvalue()

    def ca5_input(self):
        ci = CiTest()
        ci.setUp()
        self.addCleanup(ci.doCleanups)
        return ci

    def ci_argv(self, ci, path, prior=None, *, root=None):
        argv = ["ci", "--repo", p.REPO, "--pr", str(ci.args.pr), "--head", ci.args.head,
                "--since", ci.args.since, "--receipts-root", str(self.output if root is None else root),
                "--receipt", str(path)]
        return argv + (["--preflight-receipt", str(prior)] if prior else [])

    def configure_ci(self, ci, endpoints=None):
        query = f"{API}/actions/workflows/900/runs?head_sha={ci.args.head}&event=pull_request&per_page=100"
        self.configure((endpoints or {}) | ci.responses, {query: {
            "value": [workflows(ci.run)], "flags": ["--paginate", "--slurp"],
        }})

    def preflight_argv(self, pre, path):
        args = pre.args
        return ["preflight", "--repo", p.REPO, "--issue", str(args.issue), "--worktree", str(args.worktree),
                "--baseline", args.baseline, "--candidate", args.candidate, "--head", args.head,
                "--checkpoint", args.checkpoint, "--branch", args.branch, "--remote-head", args.remote_head,
                "--expected-version", args.expected_version, "--version-policy", args.version_policy,
                "--approval-comment", str(args.approval_comment), "--receipts-root", str(self.output),
                "--receipt", str(path)]

    def stored(self, path, expected):
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        data = path.read_bytes()
        self.assertEqual(data.count(b"\n"), 1)
        self.assertNotIn(SENTINEL.encode(), data)
        result = json.loads(data)
        self.assertEqual(result["exit_code"], expected)
        self.assertEqual(result["schema_version"], 1)
        ids = [check["id"] for check in result["checks"]]
        self.assertEqual(ids, sorted(set(ids), key=p.PHASES.index))
        return result

    def test_preflight_versions_are_independent_of_source_manifests(self):
        for source_version in ("4.8.2", "11.1.0"):
            with self.subTest(source_version=source_version), ExitStack() as cleanup:
                manifest_root = self.temp / source_version
                for name in p.MANIFESTS:
                    path = manifest_root / name
                    path.parent.mkdir(parents=True)
                    shutil.copy2(ROOT / name, path)
                    edit_manifest(path, version=source_version)

                pre = PreflightTest()
                cleanup.callback(pre.doCleanups)
                pre.setUp(manifest_root=manifest_root)
                self.configure(pre.responses)
                for policy, expected in (("same", FIXTURE_BASE_VERSION), ("bump", FIXTURE_BUMP_VERSION)):
                    with self.subTest(policy=policy):
                        if policy == "bump":
                            pre.prepare_version_bump()
                        path = self.output / f"{source_version}-{policy}.json"
                        code, report, _ = self.invoke(self.preflight_argv(pre, path))
                        self.assertEqual(code, 0, report)
                        self.assertIn("persistencia=confirmada", report)
                        self.assertEqual(self.stored(path, 0)["identity"]["version"], {
                            "policy": policy, "expected": expected, "baseline": FIXTURE_BASE_VERSION,
                            "claude": expected, "codex": expected, "generated_marker": expected,
                        })

    def test_ca1_ca5_ca8_ca9_end_to_end_two_modes_with_handoff_and_get_only(self):
        pre = PreflightTest()
        pre.setUp()
        self.addCleanup(pre.doCleanups)
        ci = self.ca5_input()
        ci.args.head = pre.head
        ci.pr["head"]["sha"] = pre.head
        ci.pr["base"]["sha"] = pre.base
        ci.pr.update(title=SENTINEL, body="echo " + SENTINEL)
        ci.run["head_sha"] = ci.job["head_sha"] = pre.head
        ci.run["html_url"] = "https://example.invalid/" + SENTINEL
        ci.git_commit["parents"] = [{"sha": pre.base}, {"sha": pre.head}]
        ci.responses[API + "/git/ref/heads/main"] = ref("main", pre.base)
        pre.responses[ISSUE]["body"] = SENTINEL
        pre.set_comments(pre.full_approval(), comment(12, SENTINEL, LATEST))
        self.configure_ci(ci, pre.responses)
        handoffs = self.output / "handoffs"
        handoffs.mkdir(mode=0o700)
        first = handoffs / "preflight.json"
        snapshot = pre.snapshot()
        code, report, _ = self.invoke(self.preflight_argv(pre, first))
        self.assertEqual(code, 0)
        self.assertIn("persistencia=confirmada", report)
        self.assertEqual(snapshot, pre.snapshot())
        self.stored(first, 0)
        second = self.output / "ci.json"
        code, report, error = self.invoke(self.ci_argv(ci, second, first))
        self.assertEqual((code, error), (0, ""))
        self.assertIn("persistencia=confirmada", report)
        self.assertIn(f"SHA testado {ci.tested}", report)
        result = self.stored(second, 0)
        self.assertEqual(result["identity"]["head_sha"], pre.head)
        self.assertEqual(result["identity"]["tested_sha"], ci.tested)
        self.assertEqual(result["metrics"]["poll_queries"], 2)
        self.assertNotIn(str(self.temp), first.read_text() + second.read_text() + report)
        trace = self.temp / "calls.jsonl"
        initial_calls = trace.read_bytes()
        calls = [json.loads(line) for line in initial_calls.splitlines()]
        api = [call for call in calls if call[0] == "api"]
        self.assertEqual(len(api), result["metrics"]["api_requests"] +
                         json.loads(first.read_bytes())["metrics"]["api_requests"])
        self.assertTrue(all(call[:5] == ["api", "--hostname", "github.com", "--method", "GET"] for call in api))
        self.assertEqual(sum(call[5] == API + "/pulls/69" for call in api), 2)
        self.assertEqual(sum(call[5].endswith("/logs") for call in api), 1)

        outside = self.temp / "preflight-outside.json"
        shutil.copy(first, outside)
        linked = handoffs / "preflight-link.json"
        linked.symlink_to(first)
        last = self.output / "retomada.json"
        for prior in (outside, linked):
            with self.subTest(prior=prior.name):
                self.assertEqual(self.invoke(self.ci_argv(ci, last, prior))[0], 2)
        self.assertEqual(trace.read_bytes(), initial_calls)
        self.assertFalse(last.exists())

        ci.pr["base"]["sha"] = "1" * 40
        ci.responses[API + "/git/ref/heads/main"] = ref("main", "1" * 40)
        self.configure_ci(ci)
        self.assertEqual(self.invoke(self.ci_argv(ci, last, first))[0], 3)
        self.assertEqual(self.stored(last, 3)["checks"][-1]["reason"], "recibo_preflight_divergente")

    def test_ca8_invalid_input_is_rejected_before_gh_and_sanitized(self):
        ci = self.ca5_input()
        self.configure_ci(ci)
        path = self.output / "ci.json"
        argv = self.ci_argv(ci, path)
        cases = [
            argv + ["--" + SENTINEL],
            [SENTINEL if value == ci.args.head else value for value in argv],
            [LATEST if value == ci.args.since else value for value in argv],
            self.ci_argv(ci, self.temp / "absent" / "receipt"),
            self.ci_argv(ci, path, self.output / "absent.json"),
        ]
        bogus = self.output / "bogus.json"
        bogus.write_text('{"schema_version":1,"summary":"' + SENTINEL + '"}')
        bogus.chmod(0o600)
        cases.append(self.ci_argv(ci, path, bogus))
        for malformed in cases:
            self.assertEqual(self.invoke(malformed)[0], 2)
        self.assertFalse(path.exists())
        self.assertFalse((self.temp / "calls.jsonl").exists())

    def test_ca8_receipts_root_has_no_fallback_in_either_mode(self):
        ci = self.ca5_input()
        pre = PreflightTest()
        pre.setUp()
        self.addCleanup(pre.doCleanups)
        path = self.output / "receipt.json"
        with patch.dict(os.environ, {"FABRICA_RECEIPTS_ROOT": str(self.output)}):
            for args in (self.ci_argv(ci, path), self.preflight_argv(pre, path)):
                with self.subTest(mode=args[0]):
                    offset = args.index("--receipts-root")
                    del args[offset:offset + 2]
                    code, report, _ = self.invoke(args)
                    self.assertEqual(code, 2)
                    self.assertIn("persistencia=nao-iniciada", report)
        self.assertFalse((self.temp / "calls.jsonl").exists())
        self.assertFalse(path.exists())

    def test_ca8_invalid_root_and_paths_fail_before_any_query(self):
        ci = self.ca5_input()
        self.configure_ci(ci)
        outside = self.temp / "output-sibling"
        shared = self.temp / "shared"
        shared_child = self.output / "shared"
        clone = self.temp / "clone"
        clone_child = clone / "receipts"
        bare = self.temp / "bare"
        worktree = self.temp / "worktree"
        linked_root = self.temp / "linked_root"
        linked_child = self.output / "linked_child"
        for path in (outside, shared, shared_child, clone, clone_child, bare, worktree):
            path.mkdir(mode=0o700)
        for path in (shared, shared_child):
            path.chmod(0o770)
        (clone / ".git").mkdir()
        git(bare, "init", "--bare", "--template=")
        (worktree / ".git").write_text("gitdir: ../clone/.git/worktrees/fixture\n")
        linked_root.symlink_to(self.output, target_is_directory=True)
        linked_child.symlink_to(outside, target_is_directory=True)
        for root, path in (
            (self.temp / "absent", self.temp / "absent/new.json"),
            (shared, shared / "new.json"),
            (self.output, shared_child / "new.json"),
            (clone, clone / "new.json"),
            (clone_child, clone_child / "new.json"),
            (bare, bare / "new.json"),
            (worktree, worktree / "new.json"),
            (linked_root, linked_root / "new.json"),
            (self.output, linked_child / "new.json"),
            (self.output, outside / "new.json"),
            (self.output, self.output / "../other.json"),
        ):
            with self.subTest(root=root, path=path):
                self.assertEqual(self.invoke(self.ci_argv(ci, path, root=root))[0], 2)
        self.assertFalse((self.temp / "calls.jsonl").exists())

    def test_ca8_negative_result_and_child_diagnostics_are_sanitized(self):
        ci = self.ca5_input()
        ci.run["conclusion"] = SENTINEL
        ci.pr.update(body=SENTINEL)
        self.configure_ci(ci)
        path = self.output / "ci.json"
        code, report, error = self.invoke(self.ci_argv(ci, path))
        self.assertEqual((code, error), (6, ""))
        self.assertIn("persistencia=confirmada", report)
        self.assertIsNone(self.stored(path, 6)["identity"]["run"]["conclusion"])

    def test_ca9_exclusive_atomic_write_with_concurrent_writers(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        ci = self.ca5_input()
        self.configure_ci(ci)
        path = self.output / "concurrent.json"
        barrier = Barrier(2)
        reports = []
        write_receipt = p.write_receipt

        def concurrent_write(dest, payload):
            barrier.wait(timeout=8)
            write_receipt(dest, payload)

        def invoke():
            return p.main(self.ci_argv(ci, path), tools_factory=lambda scratch: p.Tools(
                scratch, binary_dir=(str(self.bin), "/usr/bin", "/bin")
            ), clock=self.clock)

        with (patch.object(p, "write_receipt", concurrent_write),
              patch.object(p, "report", lambda receipt, persistence: reports.append(persistence)),
              p.contextlib.redirect_stdout(p.io.StringIO()), ThreadPoolExecutor(max_workers=2) as pool):
            outcomes = [pool.submit(invoke) for _ in range(2)]
            self.assertEqual(sorted(outcome.result() for outcome in outcomes), [0, 7])
        self.assertCountEqual(reports, ["confirmada", "indeterminada"])
        self.assertEqual(self.stored(path, 0)["status"], "ok")
        self.assertEqual(list(self.output.iterdir()), [path])

    def test_ca9_output_existing_symlinks_and_clone_paths_are_preserved(self):
        ci = self.ca5_input()
        self.configure_ci(ci)
        marker = self.output / "keep"
        marker.write_text(SENTINEL)
        symlink = self.output / "symlink"
        symlink.symlink_to(marker)
        parent_link = self.temp / "parent_link"
        parent_link.symlink_to(self.output, target_is_directory=True)
        (self.temp / "clone").mkdir(mode=0o700)
        (self.temp / "clone/.git").mkdir()
        for path in (marker, symlink, parent_link / "new", self.temp / "clone/new"):
            with self.subTest(path=path.name):
                self.assertEqual(self.invoke(self.ci_argv(ci, path))[0], 2)
        self.assertEqual(marker.read_text(), SENTINEL)
        self.assertTrue(symlink.is_symlink())
        self.assertFalse((self.temp / "calls.jsonl").exists())

    def test_r1_i4_authentication_crossing_deadline_does_not_get_spot_window(self):
        ci = self.ca5_input()
        self.configure_ci(ci)
        self.clock = clock = FakeClock(3599)
        seen = []

        class SlowAuth(p.Tools):
            def check_gh(self, *, timeout):
                seen.append((clock.now, timeout))
                clock.now += 2

        receipt = self.output / "late.json"
        self.assertEqual(self.invoke(self.ci_argv(ci, receipt), tools_type=SlowAuth)[0], 7)
        self.assertEqual(seen, [(3599, 1)])
        self.assertEqual(self.stored(receipt, 7)["metrics"]["api_requests"], 0)
        self.assertFalse((self.temp / "calls.jsonl").exists())

    def test_r1_i6_incomplete_receipt_fails_before_querying_gh(self):
        pre = PreflightTest()
        pre.setUp()
        self.addCleanup(pre.doCleanups)
        self.configure(pre.responses)
        first = self.output / "preflight.json"
        self.assertEqual(self.invoke(self.preflight_argv(pre, first))[0], 0)
        original = first.read_bytes()
        trace = self.temp / "calls.jsonl"
        trace.unlink()
        ci = self.ca5_input()
        output = self.output / "ci.json"

        def wipe_identities(row):
            for name in ("remote_branch", "checkpoint", "spec", "version"):
                row["identity"][name] = {}

        for label, alter in (
            ("missing identity", wipe_identities),
            ("wrong remote state", lambda row: row["identity"]["remote_branch"].update(state="present")),
            ("wrong checkpoint", lambda row: row["identity"]["checkpoint"].update(target="e" * 40)),
            ("wrong approval type", lambda row: row["identity"]["spec"].update(approval_comment=True)),
            ("wrong generated version", lambda row: row["identity"]["version"].update(
                generated_marker=FIXTURE_BUMP_VERSION)),
            ("missing evidence", lambda row: row["checks"][3].update(evidence={})),
            ("unknown identity field", lambda row: row["identity"].update(extra=SENTINEL)),
        ):
            with self.subTest(label=label):
                payload = json.loads(original)
                alter(payload)
                path = self.output / "incomplete.json"
                with p.receipt_destination(self.output, path) as dest:
                    p.write_receipt(dest, payload)
                self.assertEqual(self.invoke(self.ci_argv(ci, output, path))[0], 2)
                self.assertFalse(trace.exists())
                self.assertFalse(output.exists())
                path.unlink()

    def test_r1_i7_moved_destination_does_not_publish_inside_clone(self):
        clone = self.temp / "clone"
        clone.mkdir(mode=0o700)
        (clone / ".git").mkdir()
        moved = clone / "receipts"
        path = self.output / "receipt.json"
        with p.receipt_destination(self.output, path) as dest:
            p.assert_new_receipt(dest.parent_fd, path.name)
            self.output.rename(moved)
            with self.assertRaises((OSError, ValueError)):
                p.write_receipt(dest, {"status": "ok"})
        self.assertFalse(path.exists())
        self.assertEqual(list(moved.iterdir()), [])

    def test_i7_sync_failure_reports_indeterminate_persistence(self):
        ci = self.ca5_input()
        self.configure_ci(ci)
        fsync = os.fsync
        for directory_sync in (False, True):
            with self.subTest(directory_sync=directory_sync):
                path = self.output / f"failed-{directory_sync}.json"

                def fail_sync(fd):
                    if p.stat.S_ISDIR(os.fstat(fd).st_mode) == directory_sync:
                        raise OSError("falha de sincronização simulada")
                    fsync(fd)

                with patch.object(p.os, "fsync", fail_sync):
                    code, report, _ = self.invoke(self.ci_argv(ci, path))
                self.assertEqual(code, 7)
                self.assertIn("persistencia=indeterminada", report)
                self.assertNotIn("persistencia=confirmada", report)
                if directory_sync:
                    self.assertEqual(self.stored(path, 0)["status"], "ok")
                else:
                    self.assertFalse(path.exists())
        self.assertEqual([path.name for path in self.output.iterdir()], ["failed-True.json"])

    def test_i7_close_failure_cannot_confirm_persistence(self):
        ci = self.ca5_input()
        self.configure_ci(ci)
        path = self.output / "close-error.json"
        linked = []
        link, close = os.link, os.close

        def track_fd(source, name, **kwargs):
            link(source, name, **kwargs)
            linked.append(int(source.rsplit("/", 1)[-1]))

        def fail_temp_close(fd):
            close(fd)
            if linked and fd == linked[-1]:
                linked.pop()
                raise OSError("falha simulada ao fechar temporário")

        with patch.object(p.os, "link", track_fd), patch.object(p.os, "close", fail_temp_close):
            code, report, _ = self.invoke(self.ci_argv(ci, path))
        self.assertEqual(code, 7)
        self.assertIn("persistencia=indeterminada", report)
        self.assertEqual(self.stored(path, 0)["status"], "ok")

    def test_i7_replaced_entry_is_preserved_even_on_sync_failure(self):
        ci = self.ca5_input()
        self.configure_ci(ci)
        fsync = os.fsync
        for fail_directory_sync in (False, True):
            with self.subTest(sync_error=fail_directory_sync):
                path = self.output / f"replacement-{fail_directory_sync}.json"
                replacement = self.output / "other-writer.json"
                replacement.write_text("conteúdo do outro escritor\n")
                replacement.chmod(0o600)

                def replace_at_directory_sync(fd):
                    if p.stat.S_ISDIR(os.fstat(fd).st_mode):
                        replacement.replace(path)
                        if fail_directory_sync:
                            raise OSError("falha simulada após substituição")
                    fsync(fd)

                with patch.object(p.os, "fsync", replace_at_directory_sync):
                    code, report, _ = self.invoke(self.ci_argv(ci, path))
                self.assertEqual(code, 7)
                self.assertIn("persistencia=indeterminada", report)
                self.assertEqual(path.read_text(), "conteúdo do outro escritor\n")

    def test_i7_characterizes_visibility_when_equivalent_authority_moves_root(self):
        ci = self.ca5_input()
        self.configure_ci(ci)
        clone = self.temp / "clone"
        clone.mkdir(mode=0o700)
        (clone / ".git").mkdir()
        moved = clone / "receipts"
        path = self.output / "receipt.json"
        link = os.link
        visible = []

        def move_before_link(source, name, **kwargs):
            self.output.rename(moved)
            link(source, name, **kwargs)
            visible.append(json.loads((moved / name).read_bytes())["status"])

        with patch.object(p.os, "link", move_before_link):
            code, report, _ = self.invoke(self.ci_argv(ci, path))
        self.assertEqual(code, 7)
        self.assertIn("persistencia=indeterminada", report)
        self.assertEqual(visible, ["ok"])
        self.assertFalse(path.exists())
        self.assertEqual(list(moved.iterdir()), [moved / path.name])

    def test_offline_suite_cannot_open_network_socket(self):
        import socket
        with self.assertRaises(PermissionError):
            socket.socket(socket.AF_INET, socket.SOCK_STREAM)


if __name__ == "__main__":
    deny_network()
    unittest.main()
