#!/usr/bin/env python3
"""Aceite offline com Codex CLI: instalação, worktrees, atualização e remoção."""

import json
import os
import queue
import runpy
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
from collections import Counter
from hashlib import sha256
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent
PLUGIN = "fabrica@fabrica-local"
MARKER = "Revisão de fixture local SPEC-245."


def run(*args, cwd=None):
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=45)
    if result.returncode:
        raise RuntimeError(f"{Path(args[0]).name} saiu com {result.returncode}: {result.stderr}")
    return result.stdout.strip()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data, encoding="utf-8")


def catalog(cwds):
    argv = ["codex", "app-server", "--stdio"]
    with subprocess.Popen(argv, cwd=cwds[1], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True) as server:
        replies = queue.Queue()

        def read():
            for line in server.stdout:
                replies.put(line)
            replies.put(None)

        threading.Thread(target=read, daemon=True).start()

        def send(message):
            server.stdin.write(json.dumps(message) + "\n")
            server.stdin.flush()

        def request(request_id, method, params):
            send({"id": request_id, "method": method, "params": params})
            for _ in range(100):
                reply = replies.get(timeout=15)
                if reply is None:
                    raise RuntimeError("o servidor local fechou antes de responder")
                content = json.loads(reply)
                if content.get("id") == request_id:
                    if "error" in content:
                        raise RuntimeError(f"erro em {method}: {content['error']['code']}")
                    return content["result"]
            raise RuntimeError(f"resposta ausente para {method}")

        try:
            request(0, "initialize", {"clientInfo": {"name": "fabrica-ca", "version": "1"}})
            send({"method": "initialized"})
            result = request(1, "skills/list", {"cwds": [str(p) for p in cwds], "forceReload": True})
            hooks = request(2, "hooks/list", {"cwds": [str(cwds[1])]})
            assert not any(hook.get("hooks") for hook in hooks["data"])
            return result["data"]
        finally:
            server.terminate()


def exercise(root, sentinels):
    os.environ["HOME"] = str(root / "home")
    os.environ["CODEX_HOME"] = str(root / "codex-home")
    os.environ["XDG_CONFIG_HOME"] = str(root / "home/.config")
    root.mkdir(mode=0o700)
    Path.home().mkdir()
    Path(os.environ["CODEX_HOME"]).mkdir()
    for cli in ("claude", "opencode", "agy", "antigravity"):
        assert not shutil.which(cli), f"runtime inesperado no PATH: {cli}"
    assert not (Path(os.environ["CODEX_HOME"]) / "auth.json").exists()

    other_configs = (".claude/settings.json", ".claude.json", ".config/opencode/opencode.json",
                     ".gemini/settings.json", ".config/antigravity/config.json")
    if sentinels:
        for name in other_configs:
            path = Path.home() / name
            write(path, json.dumps({"fixture": name}))
            path.chmod(0o640)
    protected = (".claude", ".claude.json", ".config/opencode", ".gemini", ".config/antigravity")

    def fingerprint():
        paths = set()
        for name in protected:
            path = Path.home() / name
            if path.exists():
                paths.add(path)
                paths.update(path.rglob("*"))
        return {
            str(path.relative_to(Path.home())): (
                stat.S_IMODE(path.lstat().st_mode),
                sha256(path.read_bytes()).hexdigest() if path.is_file() else None,
            )
            for path in paths
        }

    original = fingerprint()
    if not sentinels:
        assert original == {}
    repo = root / "clone"
    run("git", "clone", "-q", "--no-local", "/lab/fonte", repo)
    run("git", "remote", "remove", "origin", cwd=repo)
    worktree = root / "worktree"
    run("git", "worktree", "add", "-q", "--detach", worktree, "HEAD", cwd=repo)
    nested = worktree / "subpasta"
    nested.mkdir()
    cwds = (repo, worktree, nested)
    skills = sorted(p.parent.name for p in (repo / "skills").glob("*/SKILL.md"))
    count = Counter(f"fabrica:{name}" for name in skills)

    def verify(installed, updated=False):
        found = catalog(cwds)
        assert {item["cwd"] for item in found} == {str(path) for path in cwds}, found
        for item in found:
            assert not item.get("errors"), item["errors"]
            entries = [entry for entry in item["skills"] if entry["name"].startswith("fabrica:")]
            assert Counter(entry["name"] for entry in entries) == (count if installed else Counter())
            for entry in entries:
                assert entry["enabled"]
                path = Path(entry["path"])
                assert path.is_relative_to(Path(os.environ["CODEX_HOME"]))
                assert (path.parent / "agents/openai.yaml").is_file()
                assert (path.parents[2] / "skills/etapas/regras.md").is_file()
                if entry["name"] == "fabrica:status":
                    assert (MARKER in entry["description"]) == updated, entry
        assert fingerprint() == original
        assert not (Path(os.environ["CODEX_HOME"]) / "auth.json").exists()

    def build(destination):
        assert run(sys.executable, "-I", repo / "codex/build-plugin.py", "--source", repo,
                   "--output", destination) == str(destination)
        assert fingerprint() == original

    def plugin(*args):
        run("codex", "plugin", *args, "--json", cwd=worktree)
        assert fingerprint() == original

    def install(destination):
        plugin("marketplace", "add", destination)
        plugin("add", PLUGIN)

    def remove():
        plugin("remove", PLUGIN)
        plugin("marketplace", "remove", "fabrica-local")

    version = run("codex", "--version")
    print(f"{version} | {root.name}: {len(skills)} skills", flush=True)
    first, second = root / "primeiro", root / "atualizado"
    verify(False)
    build(first)
    install(first)
    verify(True)
    project = worktree / ".fabrica/codex-models.json"
    config = {stage: {"runtime": "codex", "model": f"fixture-{stage}"}
              for stage in ("triagem", "spec", "implementar", "revisar")}
    config["revisar"]["reasoning_effort"] = "fixture-level"
    write(project, json.dumps({"version": 1, **config}))
    installed_status = next(
        skill for item in catalog(cwds) for skill in item["skills"] if skill["name"] == "fabrica:status"
    )
    resolver = Path(installed_status["path"]).parents[2] / "codex/resolve-stage.py"
    result = run(sys.executable, "-I", resolver, "--runtime", "codex",
                 "--stage", "revisar", "--project", worktree)
    assert json.loads(result) == {"stage": "revisar", **config["revisar"]}
    assert run("bash", resolver.parents[1] / "scripts/setup-githooks.sh",
               "--check", cwd=worktree) == "ausente"
    assert fingerprint() == original
    # O formato nativo valida nomes anunciados pelo modelo como strings não vazias.
    native = run("codex", "app-server", "--print-startup-config", "--strict-config",
                 "-c", 'model_reasoning_effort="fixture-level"', cwd=worktree)
    assert json.loads(native)["appServerVersion"] == version.split()[1]
    print("  instalação e configuração na cópia instalada; catálogo no clone, worktree e subpasta",
          flush=True)
    source_skill = repo / "skills/status/SKILL.md"
    content = source_skill.read_text()
    assert content.count("\ndescription: ") == 1
    source_skill.write_text(content.replace("\ndescription: ", f"\ndescription: {MARKER} ", 1))
    build(second)
    remove()
    install(second)
    verify(True, updated=True)
    print("  atualização reconhecida em todos os catálogos, sem duplicatas", flush=True)
    remove()
    verify(False)
    install(first)
    verify(True)
    remove()
    verify(False)
    print("  rollback e remoção conferidos; caminhos, modos e hashes dos sentinelas preservados",
          flush=True)


def sandbox():
    launcher = shutil.which("codex")
    bwrap = shutil.which("bwrap")
    if not launcher or not bwrap:
        raise RuntimeError("instale Codex CLI e bubblewrap para executar o aceite local")
    cli = Path(launcher).resolve()
    with tempfile.TemporaryDirectory(prefix="fabrica-ca245-") as folder:
        lab = Path(folder)
        fixture = lab / "fonte"
        for name in ("bin", "tmp", "fonte", "git-home"):
            (lab / name).mkdir()
        names = json.loads((SOURCE / "codex/resources.json").read_text())["files"]
        names.extend(("codex/build-plugin.py", "codex/resources.json", "codex/plugin.json", "codex/test-local.py"))
        copy_fixture = runpy.run_path(str(SOURCE / "codex/fixtures.py"))["copy_fixture"]
        copy_fixture(SOURCE, fixture, names)
        cmd = [bwrap, "--unshare-net", "--unshare-pid", "--die-with-parent",
               "--ro-bind", "/usr", "/usr", "--ro-bind", "/bin", "/bin",
               "--ro-bind-try", "/lib", "/lib", "--ro-bind-try", "/lib64", "/lib64",
               "--dev", "/dev", "--proc", "/proc", "--bind", folder, "/lab",
               "--chdir", "/lab", "--clearenv"]
        if cli.name == "codex.js":
            node = shutil.which("node")
            if not node:
                raise RuntimeError("a instalação npm do Codex exige node")
            cmd.extend(("--ro-bind", str(Path(node).resolve()), "/lab/bin/node",
                        "--ro-bind", str(cli.parent.parent), "/cli"))
            (lab / "bin/codex").symlink_to("/cli/bin/codex.js")
        else:
            cmd.extend(("--ro-bind", str(cli), "/lab/bin/codex"))
        for key, value in {
            "HOME": "/lab/git-home", "PATH": "/lab/bin:/usr/bin:/bin",
            "TMPDIR": "/lab/tmp", "GIT_CONFIG_NOSYSTEM": "1", "LC_ALL": "C.UTF-8",
            "FABRICA_PARENT_NETNS": os.readlink("/proc/self/ns/net"),
        }.items():
            cmd.extend(("--setenv", key, value))
        subprocess.run([*cmd, "/usr/bin/python3", "-I", "/lab/fonte/codex/test-local.py", "--sandbox"],
                       check=True, timeout=180)


def main():
    if sys.argv[1:] == ["--sandbox"]:
        assert os.environ["FABRICA_PARENT_NETNS"] != os.readlink("/proc/self/ns/net")
        repo = Path("/lab/fonte")
        # Confira os recursos antes de o Git descartar tipos que não versiona.
        run(sys.executable, "-I", repo / "codex/build-plugin.py", "--source", repo,
            "--output", "/lab/fixture-verificada")
        run("git", "init", "-q", repo)
        run("git", "add", ".", cwd=repo)
        run("git", "-c", "user.name=Fixture", "-c", "user.email=fixture@localhost",
            "commit", "-qm", "fixture SPEC-245", cwd=repo)
        exercise(Path("/lab/exclusivo"), sentinels=False)
        exercise(Path("/lab/sentinelas"), sentinels=True)
    else:
        sandbox()


if __name__ == "__main__":
    main()
