"""Aceites offline da SPEC-273. Todo estado Git e SQLite nasce no temporário."""

from collections import Counter
from contextlib import closing, contextmanager
import importlib.util
import json
import os
from pathlib import Path
import select
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import uuid


FIXTURE = Path(__file__).resolve()
SCRIPTS = FIXTURE.parents[2]
HELPER = SCRIPTS / "issue-ownership.py"
SPEC = importlib.util.spec_from_file_location("issue_ownership", HELPER)
ownership = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ownership)

BOOT = "fedcba98-7654-4321-8765-abcdef123456"
OTHER_BOOT = "abcdef12-3456-4321-8765-abcdef123456"
NOW = 50_000_000_000
LEASE = 60_000_000_000
ISSUE = "273"
BRANCH = "refs/heads/feat/273-posse"
ASSIGNMENT = "atribuicao-273"


def fixture_git(cwd, *args):
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null", GIT_OPTIONAL_LOCKS="0")
    return subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-C", str(cwd), *args], env=env,
        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    ).stdout


def worker(clockfile, marker, argv):
    original_sql = ownership.Transaction.sql

    def clock():
        return BOOT, int(clockfile.read_text())

    def observed_sql(transaction, statement, parameters=()):
        if marker is not None and statement in ("BEGIN IMMEDIATE", "COMMIT"):
            (marker / statement).touch()
        return original_sql(transaction, statement, parameters)

    print(f"ready {os.getpid()}", flush=True)
    if sys.stdin.readline() != "go\n":
        raise SystemExit(2)
    with patch.object(ownership.Transaction, "sql", observed_sql):
        result = ownership.run(argv, clock=clock)
    print(json.dumps(result), flush=True)


class CooperativeCaller:
    def __init__(self, request, write):
        self.request = request
        self.write = write
        self.last_query = None
        self.paused = False

    def mutate(self, argv):
        if self.paused:
            return None
        result = self.request(argv)
        if result["code"] == "indeterminado":
            self.paused = True
            self.last_query = None
        return result

    def write_material(self):
        if not self.paused:
            self.write()

    def status(self, argv):
        self.last_query = self.request(argv)
        return self.last_query

    def reconcile(self, explicit):
        if explicit and self.last_query is not None and self.last_query["code"] == "ok":
            self.paused = False


class OwnershipTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="fabrica-ownership-")
        self.addCleanup(temporary.cleanup)
        self.temp = Path(temporary.name).resolve()
        self.clone = self.temp / "clone"
        self.clone.mkdir()
        fixture_git(self.clone, "init", "-q", "-b", "main")
        fixture_git(self.clone, "config", "user.email", "fixture@example.invalid")
        fixture_git(self.clone, "config", "user.name", "Fixture")
        fixture_git(self.clone, "config", "commit.gpgsign", "false")
        for name in ("staged", "unstaged"):
            (self.clone / name).write_text("original\n")
        fixture_git(self.clone, "add", "--", "staged", "unstaged")
        fixture_git(self.clone, "commit", "-qm", "fixture")
        self.common = self.clone / ".git"
        self.worktree = self.linked(ISSUE, BRANCH)
        self.root = self.common / "fabrica" / "ownership-v1"
        self.database = self.root / "ownership.sqlite3"
        self.permit = self.root / "permit.json"
        self.descriptor = self.root / "activation.json"
        self.clockfile = self.temp / "clock"
        self.set_time(NOW)

    def linked(self, issue, branch):
        worktree = self.clone / ".worktrees" / issue
        fixture_git(self.clone, "worktree", "add", "-q", "-b", branch.removeprefix("refs/heads/"),
                    str(worktree))
        return worktree

    def set_time(self, value):
        self.clockfile.write_text(str(value))

    def clock(self):
        return BOOT, int(self.clockfile.read_text())

    def prepare(self):
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        activation = str(uuid.uuid4())
        self.permit.write_text(json.dumps(
            {"version": 1, "common_dir": str(self.common), "activation": activation},
        ) + "\n")
        self.permit.chmod(0o600)
        return activation

    def args(self, operation, *, git=None, issue=ISSUE, worktree=None, branch=BRANCH, root=None,
             opt_in=True, role="escritor", **fields):
        argv = [operation, "--git", str(git if git is not None else self.clone), "--role", role]
        if opt_in:
            argv.append("--opt-in")
        if root is not None:
            argv += ["--root", str(root)]
        if operation != "init":
            argv += ["--issue=" + issue, "--worktree", str(worktree or self.worktree),
                     "--branch=" + branch]
        for name, value in fields.items():
            flag = "--" + name.replace("_", "-")
            if value is not None:
                argv += [flag] if value is True else [f"{flag}={value}"]
        return argv

    def call(self, operation, code="ok", *, clock=None, commit=None, **fields):
        result = ownership.run(self.args(operation, **fields), clock=clock or self.clock,
                               commit=commit or ownership.commit_transaction)
        return self.expect(result, code)

    def expect(self, result, code):
        self.assertEqual(result["code"], code, result)
        if code != "ok":
            self.assertIs(result["write_allowed"], False, result)
        return result

    def initialize(self):
        activation = self.prepare()
        result = self.call("init")
        self.assertEqual(result["activation"], activation)
        self.assertIs(result["reused"], False)
        return activation

    def acquire(self, owner="A", **fields):
        return self.call("acquire", owner=owner, assignment=ASSIGNMENT, **fields)

    def script(self, argv, code="ok", env=None):
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(HELPER), *argv], env=env,
            capture_output=True, timeout=8,
        )
        self.assertEqual(result.stderr, b"")
        self.assertEqual(result.returncode, int(code != "ok"), result.stdout)
        return self.expect(json.loads(result.stdout), code)

    @contextmanager
    def db(self, mode="ro"):
        with closing(sqlite3.connect(self.database.as_uri() + "?mode=" + mode,
                                     uri=True, isolation_level=None)) as connection:
            yield connection

    def saved(self):
        with self.db() as connection:
            return (connection.execute("SELECT * FROM metadata").fetchall(),
                    connection.execute("SELECT * FROM ownership ORDER BY issue").fetchall())

    @staticmethod
    def state_files(root):
        return {file.name: (file.stat().st_mode, file.read_bytes()) for file in root.iterdir()}

    def reference_snapshot(self):
        return (
            fixture_git(self.worktree, "rev-parse", "HEAD"),
            fixture_git(self.worktree, "symbolic-ref", "HEAD"),
            fixture_git(self.clone, "for-each-ref", "--format=%(refname) %(objectname)"),
            fixture_git(self.clone, "worktree", "list", "--porcelain", "-z"),
        )

    def material(self):
        index = Path(os.fsdecode(fixture_git(
            self.worktree, "rev-parse", "--path-format=absolute", "--git-path", "index",
        ).removesuffix(b"\n")))
        return (
            self.reference_snapshot(), index.read_bytes(),
            fixture_git(self.worktree, "status", "--porcelain=v1", "-z"),
            tuple((self.worktree / name).read_bytes() for name in ("staged", "unstaged", "untracked")),
        )

    def child(self, argv, marker=None):
        process = subprocess.Popen(
            [sys.executable, "-I", "-B", str(FIXTURE), "worker", str(self.clockfile),
             str(marker or "-"), *argv],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        self.addCleanup(self.close_process, process)
        ready, _, _ = select.select([process.stdout], [], [], 5)
        self.assertTrue(ready, "subprocesso não chegou à barreira")
        self.assertEqual(process.stdout.readline(), f"ready {process.pid}\n")
        return process

    @staticmethod
    def close_process(process):
        if process.poll() is None:
            process.kill()
        process.communicate(timeout=5)

    @staticmethod
    def go(process):
        process.stdin.write("go\n")
        process.stdin.flush()

    def response(self, process):
        stdout, stderr = process.communicate(timeout=8)
        self.assertEqual((process.returncode, stderr), (0, ""))
        return json.loads(stdout)

    def wait_for(self, marker):
        deadline = time.monotonic() + 5
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.005)
        self.assertTrue(marker.exists(), f"marcador ausente: {marker.name}")

    def test_ca01_legacy_and_metadata(self):
        fixture_git(self.clone, "update-ref", "refs/remotes/origin/main", "refs/heads/main")
        before = self.reference_snapshot()
        for operation in ("init", "acquire", "status", "renew", "release", "transfer"):
            self.script([operation], "desativado")
        result = subprocess.run(
            ["bash", str(SCRIPTS / "issue-worktree.sh"), "ensure", ISSUE, BRANCH.removeprefix("refs/heads/")],
            cwd=self.clone, check=True, capture_output=True, text=True,
        )
        self.assertEqual(result.stdout.strip(), str(self.worktree))
        self.assertFalse(self.root.parent.exists())
        self.assertEqual(self.reference_snapshot(), before)

        self.prepare()
        descriptor_before = self.permit.read_bytes()
        self.script(self.args("init", opt_in=False), "desativado")
        self.assertEqual(self.permit.read_bytes(), descriptor_before)
        self.assertFalse(self.descriptor.exists())
        self.script(self.args("init"))
        for runtime, session in (("Claude Code", "claude-1"), ("Codex CLI", "codex-1"),
                                 ("OpenCode", None), ("Antigravity", "agy-1")):
            with self.subTest(runtime=runtime):
                started = self.script(self.args(
                    "acquire", owner="A", assignment=ASSIGNMENT, runtime=runtime, session=session,
                ))
                query = self.script(self.args("status", owner="A", generation=started["generation"]))
                self.assertEqual((query["runtime"], query["session"]), (runtime, session))
                self.assertIs(query["write_allowed"], True)
                self.script(self.args("release", owner="A", generation=started["generation"]))
        self.assertEqual(self.reference_snapshot(), before)

    def test_ca02_explicit_single_use_and_sync_order(self):
        activation = self.prepare()
        permit = self.permit.read_bytes()
        inode = self.permit.stat().st_ino
        self.call("status", "desativado")
        self.call("acquire", "desativado", owner="A", assignment=ASSIGNMENT)
        self.assertEqual(set(self.state_files(self.root)), {"permit.json"})
        self.permit.write_text(json.dumps({"version": 1, "common_dir": str(self.temp),
                                           "activation": activation}))
        self.call("init", "indeterminado")
        self.assertFalse(self.descriptor.exists())
        self.assertFalse(self.database.exists())
        self.permit.write_bytes(permit)
        auxiliary = self.root / (self.database.name + "-journal")
        auxiliary.write_bytes(b"preservar")
        files = self.state_files(self.root)
        self.call("init", "indeterminado")
        self.assertEqual(self.state_files(self.root), files)
        auxiliary.unlink()
        fsync = os.fsync
        phases = []

        def observe_sync(fd):
            self.assertTrue(self.descriptor.exists())
            self.assertFalse(self.permit.exists())
            phases.append(self.database.exists())
            fsync(fd)

        with patch.object(ownership.os, "fsync", side_effect=observe_sync):
            self.assertIs(self.call("init", root=self.root)["reused"], False)
        self.assertEqual(phases, [False, True])
        first = self.acquire()
        self.assertEqual(self.descriptor.stat().st_ino, inode)
        self.assertEqual(self.descriptor.read_bytes(), permit)
        saved = self.saved()
        self.assertEqual(saved[0][0][-1], 1)
        self.assertEqual(saved[1][0][6], 1)
        self.assertNotEqual(self.prepare(), activation)
        files = self.state_files(self.root)
        repeated = self.call("init")
        self.assertIs(repeated["reused"], True)
        self.assertEqual(repeated["activation"], activation)
        self.assertEqual(self.descriptor.read_bytes(), permit)
        self.assertEqual(self.state_files(self.root), files)
        self.assertEqual(self.saved(), saved)
        self.assertEqual(self.call("status")["generation"], first["generation"])

    def test_ca03_simultaneous_processes(self):
        activation = self.initialize()
        children = [self.child(self.args("acquire", owner=owner, assignment=ASSIGNMENT))
                    for owner in ("A", "B")]
        self.assertEqual(len({child.pid for child in children}), 2)
        self.assertTrue(all(child.poll() is None for child in children))
        for child in children:
            self.go(child)
        answers = [self.response(child) for child in children]
        self.assertCountEqual([answer["code"] for answer in answers], ["ok", "conflito"])
        winner = next(answer for answer in answers if answer["code"] == "ok")
        self.assertEqual(winner["generation"], activation + ":1")
        observed = self.expect(self.response_for("status"), "ok")
        self.assertEqual((observed["owner"], observed["generation"], observed["state"]),
                         (winner["owner"], winner["generation"], "vigente"))
        _, rows = self.saved()
        self.assertEqual(len(rows), 1)

    def response_for(self, operation, **fields):
        child = self.child(self.args(operation, **fields))
        self.go(child)
        return self.response(child)

    def test_ca04_budget_includes_begin_and_commit(self):
        self.initialize()
        reserved = self.acquire()
        self.set_time(NOW + 1)
        request = self.args("renew", owner="A", generation=reserved["generation"])
        saved = self.saved()
        for staggered in (False, True):
            with self.subTest(staggered=staggered), self.db("rw") as writer, self.db() as reader:
                writer.execute("BEGIN IMMEDIATE")
                if staggered:
                    reader.execute("BEGIN")
                    reader.execute("SELECT * FROM ownership").fetchall()
                marker = self.temp / f"locks-{staggered}"
                marker.mkdir()
                child = self.child(request, marker)
                started = time.monotonic()
                self.go(child)
                self.wait_for(marker / "BEGIN IMMEDIATE")
                if staggered:
                    time.sleep(1.0)
                    writer.execute("ROLLBACK")
                    self.wait_for(marker / "COMMIT")
                self.expect(self.response(child), "contencao")
                elapsed = time.monotonic() - started
                print(f"\n  CA4 {('BEGIN + COMMIT' if staggered else 'BEGIN')}: {elapsed:.3f} s",
                      flush=True)
                # Inclui comandos Git, agendamento e a comunicação do subprocesso.
                self.assertGreaterEqual(elapsed, 1.80)
                self.assertLess(elapsed, 2.65)
                if staggered:
                    reader.execute("ROLLBACK")
                else:
                    writer.execute("ROLLBACK")
                self.assertEqual(self.saved(), saved)

    def test_ca05_canonical_git_identity(self):
        alias = self.temp / "alias"
        alias.symlink_to(self.clone, target_is_directory=True)
        subdir = self.clone / "subdir"
        subdir.mkdir()
        foreign = self.temp / "other"
        foreign.mkdir()
        fixture_git(foreign, "init", "-q", "-b", "main")
        self.initialize()
        key = {"common_dir": str(self.common), "issue": int(ISSUE)}
        for entry in (self.clone, subdir, alias, self.worktree):
            with self.subTest(entry=entry):
                self.assertEqual(self.call("status", git=entry)["key"], key)
        start = self.acquire(git=alias)
        self.assertEqual(start["key"], key)
        saved = self.saved()
        bad_requests = [
            {"issue": value} for value in ("", "0", "-1", "9223372036854775808")
        ] + [
            {"worktree": self.clone}, {"worktree": foreign}, {"git": foreign},
            {"branch": "refs/heads/bad..ref"}, {"branch": "refs/heads/main"},
        ]
        for fields in bad_requests:
            with self.subTest(fields=fields):
                self.call("acquire", "entrada_invalida", owner="B", assignment=ASSIGNMENT, **fields)
        with patch.dict(os.environ, {"GIT_DIR": str(foreign / ".git"),
                                     "GIT_COMMON_DIR": str(foreign / ".git"),
                                     "GIT_WORK_TREE": str(foreign),
                                     "GIT_INDEX_FILE": str(self.temp / "wrong-index")}):
            self.assertEqual(self.call("status", git=subdir)["key"], key)
        self.assertFalse((self.temp / "wrong-index").exists())
        fixture_git(self.worktree, "switch", "-q", "--detach")
        self.call("acquire", "entrada_invalida", owner="B", assignment=ASSIGNMENT)
        fixture_git(self.worktree, "switch", "-q", "-c", "feat/273-outra")
        self.call("status", "entrada_invalida", branch="refs/heads/feat/273-outra")
        self.assertEqual(self.saved(), saved)

    def test_ca06_owner_and_generation(self):
        activation = self.initialize()
        g1 = self.acquire()["generation"]
        saved = self.saved()
        for operation in ("renew", "release"):
            self.call(operation, "conflito", owner="B", generation=g1)
        self.assertEqual(self.saved(), saved)
        self.set_time(NOW + 1)
        renewed = self.call("renew", owner="A", generation=g1)
        self.assertEqual((renewed["generation"], renewed["deadline_ns"], renewed["assignment"]),
                         (g1, NOW + 1 + LEASE, ASSIGNMENT))
        self.call("release", owner="A", generation=g1)
        self.assertEqual(self.call("status")["state"], "livre")
        g2 = self.acquire(owner="A")["generation"]
        self.assertEqual((g1, g2), (activation + ":1", activation + ":2"))
        saved = self.saved()
        for operation in ("renew", "release"):
            self.call(operation, "conflito", owner="A", generation=g1)
        self.assertIs(self.call("status", owner="A", generation=g1)["write_allowed"], False)
        self.assertIs(self.call("status", owner="A", generation=g2)["write_allowed"], True)
        self.assertEqual(self.saved(), saved)
        self.call("release", owner="A", generation=g2)
        with self.db("rw") as connection:
            connection.execute("UPDATE metadata SET counter = ?", ((1 << 63) - 1,))
        saved = self.saved()
        self.call("acquire", "indeterminado", owner="A", assignment=ASSIGNMENT)
        self.assertEqual(self.saved(), saved)

    def test_ca07_expiration_at_boundary_and_after_begin(self):
        self.initialize()
        running = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"],
                                   stdin=subprocess.PIPE)
        self.addCleanup(self.close_process, running)
        owner = f"pid-{running.pid}"
        granted = self.acquire(owner=owner)
        token = granted["generation"]
        deadline = granted["deadline_ns"]
        self.assertEqual(deadline, NOW + LEASE)
        self.set_time(deadline - 1)
        before = self.call("status", owner=owner, generation=token)
        self.assertEqual((before["state"], before["write_allowed"]), ("vigente", True))

        marker = self.temp / "boundary"
        marker.mkdir()
        with self.db("rw") as lock:
            lock.execute("BEGIN IMMEDIATE")
            child = self.child(self.args("renew", owner=owner, generation=token), marker)
            self.go(child)
            self.wait_for(marker / "BEGIN IMMEDIATE")
            time.sleep(0.05)
            self.assertIsNone(child.poll())
            self.set_time(deadline)
            lock.execute("ROLLBACK")
            self.expect(self.response(child), "expirada")
        self.assertIsNone(running.poll())

        saved = self.saved()
        for moment in (deadline, deadline + 1):
            self.set_time(moment)
            observed = self.call("status", owner=owner, generation=token)
            self.assertEqual((observed["state"], observed["write_allowed"]), ("expirada", False))
            self.call("acquire", "conflito", owner="B", assignment=ASSIGNMENT)
            self.call("renew", "expirada", owner=owner, generation=token)
            self.call("release", "expirada", owner=owner, generation=token)
            self.assertEqual(self.saved(), saved)
        transferred = self.call("transfer", owner=owner, generation=token, new_owner="B",
                                assignment=ASSIGNMENT, reconciled=True)
        self.assertNotEqual(transferred["generation"], token)
        self.assertEqual(transferred["deadline_ns"], deadline + 1 + LEASE)

    def test_ca08_transfer_after_process_exit(self):
        activation = self.initialize()
        child = self.child(self.args("acquire", owner="A", assignment=ASSIGNMENT,
                                     runtime="Codex CLI", session="origem"))
        self.go(child)
        first = self.expect(self.response(child), "ok")
        self.assertEqual(child.poll(), 0)
        self.call("acquire", "conflito", owner="B", assignment=ASSIGNMENT)
        transfer = dict(owner="A", generation=first["generation"], new_owner="B", assignment=ASSIGNMENT)
        saved = self.saved()
        self.call("transfer", "conflito", **transfer)
        self.assertEqual(self.saved(), saved)
        result = self.call("transfer", reconciled=True, runtime="OpenCode", **transfer)
        self.assertEqual((result["assignment"], result["owner"], result["generation"], result["session"]),
                         (ASSIGNMENT, "B", activation + ":2", None))
        saved = self.saved()
        for operation in ("renew", "release"):
            self.call(operation, "conflito", owner="A", generation=first["generation"])
        self.call("transfer", "conflito", reconciled=True, **transfer)
        self.assertIs(self.call("status", owner="B", generation=result["generation"])["write_allowed"], True)
        self.assertEqual(self.saved(), saved)

    def test_ca09_invalid_transfer_leaves_exact_reservation(self):
        self.initialize()
        token = self.acquire()["generation"]
        saved = self.saved()
        for new_owner, assignment in (("A", ASSIGNMENT), ("B", "outra-tarefa")):
            self.call("transfer", "entrada_invalida", owner="A", generation=token, new_owner=new_owner,
                      assignment=assignment, reconciled=True)
            self.assertEqual(self.saved(), saved)

    def test_ca10_detached_reviewer_never_authorizes_write(self):
        self.initialize()
        token = self.acquire()["generation"]
        judge = self.temp / "judge"
        fixture_git(self.clone, "worktree", "add", "-q", "--detach", str(judge), "HEAD")
        head = fixture_git(judge, "rev-parse", "HEAD")
        role = dict(git=judge, role="julgador")
        credentials = dict(owner="A", generation=token)
        before = self.saved()
        observed = self.call("status", **role, **credentials)
        self.assertEqual((observed["state"], observed["write_allowed"]), ("vigente", False))
        self.call("acquire", "papel_nao_autorizado", **role, owner="A", assignment=ASSIGNMENT)
        for operation in ("renew", "release"):
            self.call(operation, "papel_nao_autorizado", **role, **credentials)
        self.call("transfer", "papel_nao_autorizado", **role, **credentials, new_owner="B",
                  assignment=ASSIGNMENT, reconciled=True)
        self.call("init", "papel_nao_autorizado", **role)
        self.assertEqual(fixture_git(judge, "rev-parse", "HEAD"), head)
        self.assertEqual(self.saved(), before)

    def test_ca11_preserve_head_index_and_material(self):
        self.initialize()
        current = self.acquire()
        (self.worktree / "staged").write_bytes(b"novo em stage\0")
        fixture_git(self.worktree, "add", "--", "staged")
        (self.worktree / "unstaged").write_bytes(b"novo fora de stage\0")
        (self.worktree / "untracked").write_bytes(b"novo sem rastreamento\0")
        for operation, code, fields in (
            ("release", "conflito", dict(owner="B", generation=current["generation"])),
            ("renew", "expirada", dict(owner="A", generation=current["generation"])),
            ("transfer", "ok", dict(owner="A", generation=current["generation"], new_owner="B",
                                     assignment=ASSIGNMENT, reconciled=True)),
        ):
            self.set_time(current["deadline_ns"])
            before = self.material()
            self.assertEqual(before[2], b"M  staged\0 M unstaged\0?? untracked\0")
            self.call(operation, code, **fields)
            self.assertEqual(self.material(), before)

    def test_ca12_lost_invalid_and_incomplete_registry(self):
        self.initialize()
        token = self.acquire()["generation"]
        descriptor = self.descriptor.read_bytes()
        database = self.database.read_bytes()
        requests = (
            ("status", {}), ("init", {}), ("acquire", dict(owner="B", assignment=ASSIGNMENT)),
            ("renew", dict(owner="A", generation=token)), ("release", dict(owner="A", generation=token)),
            ("transfer", dict(owner="A", generation=token, new_owner="B",
                              assignment=ASSIGNMENT, reconciled=True)),
        )
        for corruption in ("missing-db", "missing-descriptor", "corrupt", "version", "schema",
                           "counter", "activation", "invalid-json", "unreadable", "auxiliary", "symlink"):
            with self.subTest(corruption=corruption):
                if corruption == "missing-db":
                    self.database.unlink()
                    self.prepare()
                elif corruption == "missing-descriptor":
                    self.descriptor.unlink()
                elif corruption == "corrupt":
                    self.database.write_bytes(database[:32])
                elif corruption in ("version", "schema", "counter"):
                    with self.db("rw") as connection:
                        statement = {
                            "version": "UPDATE metadata SET version = 2",
                            "schema": "CREATE TABLE sqliteXextra (name TEXT)",
                            "counter": "UPDATE metadata SET counter = 0",
                        }[corruption]
                        connection.execute(statement)
                elif corruption == "activation":
                    activation = json.loads(descriptor)
                    activation["activation"] = str(uuid.uuid4())
                    self.descriptor.write_text(json.dumps(activation))
                elif corruption == "invalid-json":
                    self.descriptor.write_text("[" * 10_000 + "]" * 10_000)
                elif corruption == "unreadable":
                    self.database.chmod(0)
                elif corruption == "auxiliary":
                    (self.root / (self.database.name + "-wal")).write_bytes(b"preservar")
                else:
                    copy = self.temp / "db-copy"
                    self.database.rename(copy)
                    self.database.symlink_to(copy)
                before = self.disk_entries()
                for operation, fields in requests:
                    self.call(operation, "indeterminado", **fields)
                    self.assertEqual(self.disk_entries(), before)
                for path in self.root.iterdir():
                    path.unlink()
                self.descriptor.write_bytes(descriptor)
                self.database.write_bytes(database)
                self.database.chmod(0o600)

        for component in (self.root, self.root.parent):
            target = self.temp / "moved-control"
            component.rename(target)
            component.symlink_to(target, target_is_directory=True)
            files = self.state_files(self.root)
            for operation, fields in requests:
                self.call(operation, "indeterminado", **fields)
            self.assertEqual(self.state_files(self.root), files)
            self.assertTrue(component.is_symlink())
            component.unlink()
            target.rename(component)

        shutil.rmtree(self.root)
        self.assertFalse(self.root.exists())
        self.call("status", "indeterminado")
        self.call("init", "indeterminado")
        self.assertFalse(self.root.exists())

        activation = self.prepare()
        with patch.object(ownership.os, "fsync", side_effect=OSError):
            self.call("init", "indeterminado")
        self.assertEqual(json.loads(self.descriptor.read_bytes())["activation"], activation)
        self.assertFalse(self.database.exists())
        self.call("init", "indeterminado")
        self.assertFalse(self.database.exists())

    def disk_entries(self):
        entries = {}
        for path in self.root.iterdir():
            mode = path.lstat().st_mode
            if path.is_symlink():
                content = os.readlink(path), path.read_bytes()
            elif not mode & 0o444:
                # Leia a imagem sem depender da execução como root, restaurando o modo inválido.
                path.chmod(0o600)
                try:
                    content = path.read_bytes()
                finally:
                    path.chmod(0)
            else:
                content = path.read_bytes()
            entries[path.name] = (mode, content)
        return entries

    def test_ca13_confirmed_commit_and_single_uncertain_attempt(self):
        self.initialize()
        request = dict(owner="A", assignment=ASSIGNMENT)
        before = self.saved()
        commits = []
        statements = Counter()
        original_sql = ownership.Transaction.sql

        def trace(transaction, statement, parameters=()):
            statements[statement.split()[0]] += 1
            return original_sql(transaction, statement, parameters)

        def unconfirmed(transaction):
            commits.append("uncertain")
            self.assertTrue(transaction.connection.in_transaction)
            self.assertEqual(self.saved(), before)
            raise sqlite3.OperationalError("confirmação indisponível na fixture")

        with patch.object(ownership.Transaction, "sql", trace):
            self.call("acquire", "indeterminado", commit=unconfirmed, **request)
        self.assertEqual((statements["BEGIN"], statements["INSERT"], commits), (1, 1, ["uncertain"]))
        self.assertEqual(self.response_for("status")["state"], "livre")
        self.assertEqual(self.saved(), before)

        def confirmed(transaction):
            commits.append("confirmed")
            self.assertEqual(self.saved(), before)
            self.assertEqual(transaction.connection.execute("PRAGMA journal_mode").fetchone()[0], "delete")
            self.assertEqual(transaction.connection.execute("PRAGMA synchronous").fetchone()[0], 3)
            ownership.commit_transaction(transaction)
            self.assertFalse(transaction.connection.in_transaction)

        result = self.call("acquire", commit=confirmed, **request)
        self.assertEqual(commits, ["uncertain", "confirmed"])
        status = self.response_for("status", owner="A", generation=result["generation"])
        self.assertIs(status["write_allowed"], True)
        self.assertEqual(self.saved()[0][0][-1], 1)

    def test_ca14_copied_root_cannot_authorize(self):
        activation = self.initialize()
        alternative = self.temp / "another-authority"
        shutil.copytree(self.root, alternative)
        alias = self.temp / "alias-of-authority"
        alias.symlink_to(self.root)
        before = self.state_files(self.root)
        other = self.state_files(alternative)
        for root in (alternative, alias):
            self.call("acquire", "entrada_invalida", git=self.worktree, root=root,
                      owner="A", assignment=ASSIGNMENT)
            self.assertEqual(self.state_files(self.root), before)
            self.assertEqual(self.state_files(alternative), other)
        granted = self.acquire(root=self.root)
        self.assertEqual(granted["generation"], activation + ":1")
        self.assertEqual(len(self.saved()[1]), 1)
        self.assertEqual(self.state_files(alternative), other)
        self.call("acquire", "conflito", git=self.worktree, owner="B", assignment=ASSIGNMENT)

    def test_ca15_incomparable_boot_or_time_blocks_free_and_reserved(self):
        activation = self.initialize()
        current = self.acquire()
        free_branch = "refs/heads/feat/274-livre"
        free_worktree = self.linked("274", free_branch)
        contexts = ({}, dict(issue="274", branch=free_branch, worktree=free_worktree))
        self.assertEqual(self.call("status", **contexts[1])["state"], "livre")
        before = self.state_files(self.root)
        saved = self.saved()
        self.assertEqual(saved[0][0][2:6], (activation, str(self.common), BOOT, NOW))
        for sample in ((OTHER_BOOT, NOW), (BOOT, NOW - 1), (BOOT, -1), ("", NOW),
                       (BOOT, "inválido"), None):
            for context in contexts:
                with self.subTest(sample=sample, context=context):
                    fields = dict(clock=lambda: sample, **context)
                    credentials = dict(owner="A", generation=current["generation"])
                    self.call("status", "indeterminado", **fields, **credentials)
                    self.call("acquire", "indeterminado", owner="B", assignment=ASSIGNMENT, **fields)
                    for operation in ("renew", "release"):
                        self.call(operation, "indeterminado", **fields, **credentials)
                    self.call("transfer", "indeterminado", **fields, **credentials,
                              new_owner="B", assignment=ASSIGNMENT, reconciled=True)
                    self.assertEqual(self.saved(), saved)
                    self.assertEqual(self.state_files(self.root), before)

    def test_ca16_caller_pauses_until_observation_and_explicit_reconciliation(self):
        self.initialize()
        calls = Counter()
        sentinel = self.worktree / "sentinela"

        def request(argv):
            operation = argv[0]
            calls[operation] += 1
            if operation == "status":
                return self.response_for("status")
            if calls[operation] == 1:
                return ownership.run(argv, clock=self.clock, commit=lost_confirmation)
            return ownership.run(argv, clock=self.clock)

        def lost_confirmation(transaction):
            calls["commit-incerto"] += 1
            raise sqlite3.OperationalError("confirmação indisponível na fixture")

        caller = CooperativeCaller(request, lambda: sentinel.write_text("decisão nova\n"))
        first_request = self.args("acquire", owner="A", assignment=ASSIGNMENT)
        new_request = self.args("acquire", owner="B", assignment=ASSIGNMENT)
        self.expect(caller.mutate(first_request), "indeterminado")
        caller.reconcile(explicit=True)
        self.assertIsNone(caller.mutate(first_request))
        caller.write_material()
        self.assertFalse(sentinel.exists())
        self.assertEqual(caller.status(self.args("status"))["state"], "livre")
        caller.reconcile(explicit=False)
        self.assertIsNone(caller.mutate(new_request))
        caller.write_material()
        self.assertFalse(sentinel.exists())
        self.assertEqual(calls, {"acquire": 1, "commit-incerto": 1, "status": 1})
        caller.reconcile(explicit=True)
        new = self.expect(caller.mutate(new_request), "ok")
        self.assertEqual(new["owner"], "B")
        caller.write_material()
        self.assertEqual(sentinel.read_text(), "decisão nova\n")
        self.assertEqual(calls, {"acquire": 2, "commit-incerto": 1, "status": 1})


if __name__ == "__main__":
    if sys.argv[1:2] == ["worker"]:
        worker(Path(sys.argv[2]), None if sys.argv[3] == "-" else Path(sys.argv[3]), sys.argv[4:])
    else:
        unittest.main()
