#!/usr/bin/env python3
"""Prova offline de posse cooperativa por issue em fixtures Git no Linux."""

import argparse
from contextlib import ExitStack, closing
import ctypes
import errno
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import time
import uuid


LEASE_NS = 60_000_000_000
BUSY_NS = 2_000_000_000
MAX_INT = (1 << 63) - 1
VERSION = 1
PERMIT = "permit.json"
ACTIVATION = "activation.json"
DATABASE = "ownership.sqlite3"
JOURNAL = DATABASE + "-journal"
WAL_FILES = (DATABASE + "-wal", DATABASE + "-shm")
DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
CONTROL_FLAGS = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
WRITER = "escritor"
REVIEWER = "julgador"

SCHEMA = {
    "metadata": """
CREATE TABLE metadata (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    version INTEGER NOT NULL,
    activation TEXT NOT NULL,
    common_dir TEXT NOT NULL UNIQUE,
    boot TEXT NOT NULL,
    sampled_ns INTEGER NOT NULL CHECK (sampled_ns >= 0),
    counter INTEGER NOT NULL CHECK (counter >= 0)
) STRICT
""".strip(),
    "ownership": """
CREATE TABLE ownership (
    common_dir TEXT NOT NULL REFERENCES metadata(common_dir),
    issue INTEGER NOT NULL CHECK (issue > 0),
    worktree TEXT NOT NULL CHECK (length(worktree) > 0),
    branch TEXT NOT NULL CHECK (length(branch) > 0),
    assignment TEXT NOT NULL CHECK (length(assignment) > 0),
    owner TEXT NOT NULL CHECK (length(owner) > 0),
    generation INTEGER NOT NULL UNIQUE CHECK (generation > 0),
    deadline_ns INTEGER NOT NULL CHECK (deadline_ns >= 60000000000),
    runtime TEXT CHECK (length(runtime) > 0),
    session TEXT CHECK (length(session) > 0),
    PRIMARY KEY (common_dir, issue)
) STRICT
""".strip(),
}


class Refused(Exception):
    def __init__(self, code, reason):
        super().__init__(reason)
        self.code = code


def invalid(reason):
    raise Refused("entrada_invalida", reason)


def uncertain(reason):
    raise Refused("indeterminado", reason)


def positive(value):
    if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{0,18}", value):
        invalid("esperado um inteiro positivo")
    number = int(value)
    if number > MAX_INT:
        invalid("inteiro fora do intervalo do registro")
    return number


def canonical_uuid(value):
    try:
        return isinstance(value, str) and str(uuid.UUID(value)) == value
    except ValueError:
        return False


def git(cwd, *args):
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null")
    result = subprocess.run(
        ["git", *args], cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, timeout=5, check=True,
    )
    return result.stdout


def git_path(cwd, option):
    value = git(cwd, "rev-parse", "--path-format=absolute", option).removesuffix(b"\n")
    path = Path(os.fsdecode(value))
    if not path.is_absolute():
        invalid("Git não retornou um caminho absoluto")
    physical = path.resolve(strict=True)
    os.fspath(physical).encode("utf-8")
    return physical


def git_context(args):
    try:
        common = git_path(args.git_context, "--git-common-dir")
        root = common / "fabrica" / "ownership-v1"
        if args.root is not None and Path(args.root).absolute() != root:
            invalid("a raiz informada diverge da autoridade canônica")
        if args.operation == "init":
            return common, None

        issue = positive(args.issue)
        branch = args.branch
        if not branch.startswith("refs/heads/"):
            invalid("a branch esperada deve ser uma ref completa de refs/heads/")
        git(args.git_context, "check-ref-format", branch)
        records = [
            row.split(b"\0")
            for row in git(args.git_context, "worktree", "list", "--porcelain", "-z").split(b"\0\0")
            if row
        ]
        if not records or not records[0][0].startswith(b"worktree ") or b"bare" in records[0]:
            invalid("o clone principal da fixture não está registrado")
        clone = Path(os.fsdecode(records[0][0].removeprefix(b"worktree "))).resolve(strict=True)
        expected = clone / ".worktrees" / str(issue)
        worktree = Path(args.worktree).resolve(strict=True)
        ref = branch.encode("utf-8")
        if worktree != expected or not any(
            row[0] == b"worktree " + os.fsencode(worktree) and b"branch " + ref in row
            for row in records[1:]
        ):
            invalid("a worktree ou a branch diverge do registro da issue")
        if (git_path(worktree, "--show-toplevel") != worktree
                or git_path(worktree, "--git-common-dir") != common
                or git(worktree, "symbolic-ref", "HEAD") != ref + b"\n"):
            invalid("o checkout diverge do vínculo Git esperado")
        return common, (str(common), issue, str(worktree), branch)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        invalid("contexto Git ou vínculo da worktree inválido")


def open_root(stack, common):
    fd = os.open(common, DIRECTORY_FLAGS)
    stack.callback(os.close, fd)
    for component in ("fabrica", "ownership-v1"):
        fd = os.open(component, DIRECTORY_FLAGS, dir_fd=fd)
        stack.callback(os.close, fd)
    info = os.fstat(fd)
    if info.st_uid != os.geteuid() or info.st_mode & 0o077:
        uncertain("a raiz de posse não é privada")
    return fd


def check_control(info):
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or info.st_uid != os.geteuid() or not info.st_mode & 0o444):
        uncertain("arquivo de controle inválido ou ilegível")


def control_present(root_fd, name):
    try:
        info = os.stat(name, dir_fd=root_fd, follow_symlinks=False)
    except FileNotFoundError:
        return False
    check_control(info)
    return True


def read_control(root_fd, name, size):
    fd = os.open(name, CONTROL_FLAGS, dir_fd=root_fd)
    with os.fdopen(fd, "rb") as control:
        check_control(os.fstat(control.fileno()))
        return control.read(size)


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        uncertain("descritor de ativação com campos repetidos")
    return fields


def read_descriptor(root_fd, name, common):
    data = read_control(root_fd, name, 65537)
    if len(data) > 65536:
        uncertain("descritor de ativação excede o tamanho esperado")
    try:
        fields = json.loads(data, object_pairs_hook=unique_fields)
    except (ValueError, RecursionError):
        uncertain("descritor de ativação ilegível")
    if (type(fields) is not dict or set(fields) != {"version", "common_dir", "activation"}
            or type(fields["version"]) is not int or fields["version"] != VERSION
            or fields["common_dir"] != str(common) or not canonical_uuid(fields["activation"])):
        uncertain("descritor incompatível com a autoridade da fixture")
    return fields["activation"]


def consume_permit(root_fd):
    try:
        rename = ctypes.CDLL(None, use_errno=True).renameat2
    except AttributeError:
        uncertain("renameat2 com RENAME_NOREPLACE indisponível")
    rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    rename_noreplace = 1
    if rename(root_fd, os.fsencode(PERMIT), root_fd, os.fsencode(ACTIVATION), rename_noreplace):
        if ctypes.get_errno() in (errno.ENOENT, errno.EEXIST):
            return False
        uncertain("consumo atômico da autorização não confirmado")
    os.fsync(root_fd)
    return True


def system_clock():
    boot = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
    return boot, time.clock_gettime_ns(time.CLOCK_BOOTTIME)


def comparable_sample(clock, previous_boot=None, previous_ns=0):
    sample = clock()
    if not isinstance(sample, tuple) or len(sample) != 2:
        uncertain("amostra de CLOCK_BOOTTIME indisponível")
    boot, now = sample
    if (not canonical_uuid(boot) or type(now) is not int or not previous_ns <= now <= MAX_INT
            or (previous_boot is not None and boot != previous_boot)):
        uncertain("boot ou amostra de CLOCK_BOOTTIME incomparável")
    return boot, now


class Transaction:
    def __init__(self, connection, deadline):
        self.connection = connection
        self.deadline = deadline

    def sql(self, statement, parameters=()):
        # Cada chamada ao SQLite recebe somente o tempo que resta do mesmo pedido.
        remaining_ms = max(0, (self.deadline - time.monotonic_ns()) // 1_000_000)
        self.connection.execute(f"PRAGMA busy_timeout = {remaining_ms}")
        return self.connection.execute(statement, parameters)

    def rollback(self):
        try:
            if self.connection.in_transaction:
                self.sql("ROLLBACK")
        except (sqlite3.Error, OSError):
            uncertain("reversão da transação não confirmada")
        if self.connection.in_transaction:
            uncertain("reversão da transação não confirmada")


def busy(error):
    return (getattr(error, "sqlite_errorcode", 0) & 0xff) == sqlite3.SQLITE_BUSY


def commit_transaction(transaction):
    transaction.sql("COMMIT")


def transact(root_fd, mode, action, commit, *, creating=False):
    deadline = time.monotonic_ns() + BUSY_NS
    uri = f"file:/proc/self/fd/{root_fd}/{DATABASE}"
    commit_attempted = False
    try:
        # Uma leitura independente recusa um journal quente preexistente, sem repará-lo.
        if mode == "rw" and control_present(root_fd, JOURNAL):
            with closing(sqlite3.connect(uri + "?mode=ro", uri=True, timeout=0,
                                         isolation_level=None)) as probe:
                Transaction(probe, deadline).sql("SELECT name FROM sqlite_schema").fetchall()
        with closing(sqlite3.connect(uri + f"?mode={mode}", uri=True, timeout=0,
                                     isolation_level=None)) as connection:
            connection.row_factory = sqlite3.Row
            transaction = Transaction(connection, deadline)
            writing = mode == "rw"
            try:
                transaction.sql("PRAGMA trusted_schema = OFF")
                transaction.sql("PRAGMA foreign_keys = ON")
                journal = "PRAGMA journal_mode = DELETE" if creating else "PRAGMA journal_mode"
                if transaction.sql(journal).fetchone()[0] != "delete":
                    uncertain("modo de journal incompatível")
                if writing:
                    transaction.sql("PRAGMA synchronous = EXTRA")
                    if transaction.sql("PRAGMA synchronous").fetchone()[0] != 3:
                        uncertain("synchronous=EXTRA indisponível")
                transaction.sql("BEGIN IMMEDIATE" if writing else "BEGIN")
                result = action(transaction)
            except (Refused, sqlite3.Error, OSError, ValueError):
                transaction.rollback()
                raise

            if not writing:
                transaction.rollback()
                return result

            commit_attempted = True
            try:
                commit(transaction)
            except (sqlite3.Error, OSError) as error:
                if busy(error) and not creating and connection.in_transaction:
                    transaction.rollback()
                    raise Refused("contencao", "orçamento acumulado de contenção SQLite esgotado")
                uncertain("commit SQLite sem confirmação")
            if connection.in_transaction:
                uncertain("commit SQLite sem confirmação")
            return result
    except sqlite3.Error as error:
        if busy(error) and mode == "rw" and not creating and not commit_attempted:
            raise Refused("contencao", "orçamento acumulado de contenção SQLite esgotado") from error
        uncertain("registro ou resultado SQLite indeterminado")


def read_state(transaction, common, activation, issue):
    schema = transaction.sql(
        "SELECT type, name, sql FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*'"
    ).fetchall()
    if ({row["name"]: row["sql"] for row in schema if row["type"] == "table"} != SCHEMA
            or len(schema) != len(SCHEMA)
            or [tuple(row) for row in transaction.sql("PRAGMA integrity_check")] != [("ok",)]
            or transaction.sql("PRAGMA foreign_key_check").fetchone() is not None):
        uncertain("esquema ou integridade do registro incompatível")

    metadata = transaction.sql("SELECT * FROM metadata").fetchall()
    if len(metadata) != 1:
        uncertain("registro sem metadados únicos")
    meta = metadata[0]
    if (meta["version"] != VERSION or meta["activation"] != activation
            or meta["common_dir"] != common or not canonical_uuid(meta["boot"])):
        uncertain("identidade do registro diverge da ativação")
    if transaction.sql(
        "SELECT 1 FROM ownership WHERE generation > ? OR deadline_ns - ? > ? LIMIT 1",
        (meta["counter"], LEASE_NS, meta["sampled_ns"]),
    ).fetchone() is not None:
        uncertain("geração ou prazo fora dos limites gravados")
    row = transaction.sql(
        "SELECT * FROM ownership WHERE common_dir = ? AND issue = ?", (common, issue),
    ).fetchone()
    return meta, row


def generation(activation, counter):
    return f"{activation}:{counter}"


def identity(row, activation):
    return {
        "worktree": row["worktree"], "branch": row["branch"], "assignment": row["assignment"],
        "owner": row["owner"], "generation": generation(activation, row["generation"]),
        "deadline_ns": row["deadline_ns"], "runtime": row["runtime"], "session": row["session"],
    }


def matches_owner(args, row, activation):
    return (row is not None and args.owner == row["owner"]
            and args.generation == generation(activation, row["generation"]))


def next_deadline(now):
    if now > MAX_INT - LEASE_NS:
        uncertain("prazo excede o intervalo do relógio no registro")
    return now + LEASE_NS


def change_ownership(transaction, args, binding, activation, meta, row, now):
    operation = args.operation
    common, issue = binding[:2]
    counter = meta["counter"]
    if operation == "acquire":
        if row is not None:
            raise Refused("conflito", "a issue continua reservada")
        new_owner = args.owner
    else:
        if not matches_owner(args, row, activation):
            raise Refused("conflito", "proprietário ou geração não corresponde à reserva")
        if operation == "transfer":
            if not args.reconciled:
                raise Refused("conflito", "falta a declaração explícita de reconciliação")
            if args.new_owner == row["owner"] or args.assignment != row["assignment"]:
                invalid("a transferência exige outro proprietário e a mesma atribuição")
            new_owner = args.new_owner
        elif now >= row["deadline_ns"]:
            raise Refused("expirada", "o prazo da reserva venceu")

    if operation in ("acquire", "transfer"):
        if counter == MAX_INT:
            uncertain("contador de geração esgotado")
        counter += 1
        deadline = next_deadline(now)
        fields = (args.assignment, new_owner, counter, deadline, args.runtime, args.session)
        if operation == "acquire":
            transaction.sql("INSERT INTO ownership VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (*binding, *fields))
        else:
            transaction.sql(
                """UPDATE ownership SET assignment = ?, owner = ?, generation = ?, deadline_ns = ?,
                   runtime = ?, session = ? WHERE common_dir = ? AND issue = ?""",
                (*fields, common, issue),
            )
    elif operation == "renew":
        transaction.sql("UPDATE ownership SET deadline_ns = ? WHERE common_dir = ? AND issue = ?",
                        (next_deadline(now), common, issue))
    else:
        transaction.sql("DELETE FROM ownership WHERE common_dir = ? AND issue = ?", (common, issue))

    transaction.sql("UPDATE metadata SET sampled_ns = ?, counter = ? WHERE singleton = 1",
                    (now, counter))
    result = {"activation": activation, "key": {"common_dir": common, "issue": issue}}
    current = transaction.sql("SELECT * FROM ownership WHERE common_dir = ? AND issue = ?",
                              (common, issue)).fetchone()
    if current is not None:
        result.update(identity(current, activation))
    return result


def active_request(root_fd, common, activation, args, binding, clock, commit):
    header = read_control(root_fd, DATABASE, 20)
    if header[:16] != b"SQLite format 3\0" or header[18:20] != b"\x01\x01":
        uncertain("cabeçalho SQLite ausente ou incompatível com journal DELETE")
    if any(control_present(root_fd, name) for name in WAL_FILES):
        uncertain("arquivos auxiliares de modo SQLite incompatível")
    control_present(root_fd, JOURNAL)

    def action(transaction):
        issue = binding[1] if binding else None
        meta, row = read_state(transaction, str(common), activation, issue)
        if row is not None and (row["worktree"], row["branch"]) != binding[2:]:
            invalid("o vínculo Git diverge da reserva gravada")
        _, now = comparable_sample(clock, meta["boot"], meta["sampled_ns"])
        if args.operation == "init":
            return {"activation": activation, "reused": True}
        if args.operation == "status":
            result = {"activation": activation, "key": {"common_dir": str(common), "issue": issue},
                      "state": "livre", "write_allowed": False}
            if row is not None:
                result.update(identity(row, activation))
                valid = now < row["deadline_ns"]
                result["state"] = "vigente" if valid else "expirada"
                result["write_allowed"] = valid and args.role == WRITER and matches_owner(
                    args, row, activation,
                )
            return result
        return change_ownership(transaction, args, binding, activation, meta, row, now)

    mode = "ro" if args.operation in ("init", "status") else "rw"
    return transact(root_fd, mode, action, commit)


def initialize(root_fd, common, activation, clock, commit):
    if read_descriptor(root_fd, ACTIVATION, common) != activation:
        uncertain("a autorização consumida diverge do pedido")
    check_empty_registry(root_fd)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    os.close(os.open(DATABASE, flags, 0o600, dir_fd=root_fd))

    def action(transaction):
        boot, now = comparable_sample(clock)
        for statement in SCHEMA.values():
            transaction.sql(statement)
        transaction.sql("INSERT INTO metadata VALUES (1, ?, ?, ?, ?, ?, 0)",
                        (VERSION, activation, str(common), boot, now))
        return {"activation": activation, "reused": False}

    result = transact(root_fd, "rw", action, commit, creating=True)
    os.fsync(root_fd)
    return result


def check_empty_registry(root_fd):
    if any(control_present(root_fd, name) for name in (JOURNAL, *WAL_FILES)):
        uncertain("arquivos auxiliares encontrados sem registro")


def use_authority(root_fd, common, args, binding, clock, commit):
    # Leia o banco antes do descritor. Um init concorrente pode avançar entre leituras.
    database = control_present(root_fd, DATABASE)
    descriptor = control_present(root_fd, ACTIVATION)
    if not descriptor and not database:
        try:
            permit = read_descriptor(root_fd, PERMIT, common)
        except FileNotFoundError:
            permit = None
        if permit is not None and args.operation == "init":
            check_empty_registry(root_fd)
            if consume_permit(root_fd):
                return initialize(root_fd, common, permit, clock, commit)

        descriptor = control_present(root_fd, ACTIVATION)
        database = control_present(root_fd, DATABASE)
        if not descriptor and not database and permit is not None and args.operation != "init":
            check_empty_registry(root_fd)
            raise Refused("desativado", "a fixture aguarda init explícito")

    if not descriptor or not database:
        uncertain("registro ou descritor de ativação ausente na raiz canônica")
    activation = read_descriptor(root_fd, ACTIVATION, common)
    return active_request(root_fd, common, activation, args, binding, clock, commit)


def validate_request(args):
    if args.git_context is None or args.role is None:
        invalid("contexto Git e papel são obrigatórios com opt-in")
    if args.operation != "status" and args.role == REVIEWER:
        raise Refused("papel_nao_autorizado", "o julgador só pode consultar a posse")
    required = {
        "init": (), "status": ("issue", "branch", "worktree"),
        "acquire": ("issue", "branch", "worktree", "owner", "assignment"),
        "renew": ("issue", "branch", "worktree", "owner", "generation"),
        "release": ("issue", "branch", "worktree", "owner", "generation"),
        "transfer": ("issue", "branch", "worktree", "owner", "generation", "new_owner", "assignment"),
    }
    for key in required[args.operation]:
        if not getattr(args, key):
            invalid(f"campo obrigatório ausente: {key}")
    if args.operation in ("acquire", "transfer"):
        for key in ("runtime", "session"):
            if getattr(args, key) == "":
                invalid(f"metadado vazio: {key}")
    if getattr(args, "generation", None) is not None:
        token, sep, counter = args.generation.partition(":")
        if not sep or not canonical_uuid(token):
            invalid("formato de geração inválido")
        positive(counter)
    if args.operation == "status" and bool(args.owner) != bool(args.generation):
        invalid("informe proprietário e geração juntos na consulta")


class Parser(argparse.ArgumentParser):
    def error(self, message):
        invalid(message)


def arguments(argv):
    parser = Parser(description=__doc__, allow_abbrev=False)
    operations = parser.add_subparsers(dest="operation", required=True)
    for operation in ("init", "acquire", "status", "renew", "release", "transfer"):
        cmd = operations.add_parser(operation, allow_abbrev=False)
        cmd.add_argument("--opt-in", action="store_true")
        cmd.add_argument("--git", dest="git_context")
        cmd.add_argument("--root")
        cmd.add_argument("--role", choices=(WRITER, REVIEWER))
        if operation == "init":
            continue
        for key in ("issue", "worktree", "branch", "owner"):
            cmd.add_argument("--" + key)
        if operation != "acquire":
            cmd.add_argument("--generation")
        if operation in ("acquire", "transfer"):
            for key in ("assignment", "runtime", "session"):
                cmd.add_argument("--" + key)
        if operation == "transfer":
            cmd.add_argument("--new-owner")
            cmd.add_argument("--reconciled", action="store_true")
    return parser.parse_args(argv)


def run(argv, *, clock=system_clock, commit=commit_transaction):
    try:
        args = arguments(argv)
        if not args.opt_in:
            raise Refused("desativado", "opt-in explícito ausente")
        validate_request(args)
        common, binding = git_context(args)
        with ExitStack() as stack:
            root_fd = open_root(stack, common)
            result = use_authority(root_fd, common, args, binding, clock, commit)
        return {"code": "ok", "write_allowed": False, **result}
    except Refused as error:
        return {"code": error.code, "reason": str(error), "write_allowed": False}
    except (OSError, ValueError, AttributeError):
        return {"code": "indeterminado", "reason": "registro ou relógio indisponível",
                "write_allowed": False}


def main():
    import sys

    result = run(sys.argv[1:])
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result["code"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
