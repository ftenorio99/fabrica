"""Caracterização determinística da distribuição e configuração Codex."""

import ctypes
import errno
import json
import os
import runpy
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from itertools import product
from pathlib import Path, PurePosixPath
from unittest.mock import Mock, patch

CODEX = Path(__file__).resolve().parent
SOURCE = CODEX.parent
copy_fixture = runpy.run_path(str(CODEX / "fixtures.py"))["copy_fixture"]
INVENTORY = json.loads((CODEX / "resources.json").read_text())["files"]
STAGES = ("triagem", "spec", "implementar", "revisar")


def snapshot(root):
    return {
        p.relative_to(root).as_posix(): (stat.S_IMODE(p.stat().st_mode), p.read_bytes() if p.is_file() else None)
        for p in root.rglob("*")
    }


def config():
    return {
        "version": 1,
        **{name: {"runtime": "codex", "model": f"provedor/{name}-fixture"} for name in STAGES},
    }


class CodexTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "source"
        self.out = self.root / "market"
        self.source.mkdir()
        copy_fixture(SOURCE, self.source, INVENTORY)

    def command(self, script, *args, **kwargs):
        return subprocess.run([sys.executable, "-I", CODEX / script, *args],
                              cwd=self.root, capture_output=True, text=True,
                              timeout=kwargs.pop("timeout", 10), **kwargs)

    def generate(self, source=None, output=None, **kwargs):
        return self.command("build-plugin.py", "--source", source or self.source,
                            "--output", output or self.out, **kwargs)

    def fails(self, process, secret="LOCAL-CREDENTIAL"):
        self.assertNotEqual(process.returncode, 0)
        self.assertEqual(process.stdout, "")
        self.assertTrue(process.stderr.startswith("codex:"), process.stderr)
        self.assertNotIn(secret, process.stderr)
        self.assertNotIn(str(self.root), process.stderr)
        self.assertNotIn("Traceback", process.stderr)

    def test_reproducible_and_source_preserved(self):
        before = snapshot(self.source)
        other = self.root / "other"
        self.assertEqual(self.generate().stdout.strip(), str(self.out))
        self.assertEqual(self.generate(source="source", output="other", umask=0o077).returncode, 0)
        self.assertEqual(snapshot(self.out), snapshot(other))
        self.assertEqual(snapshot(self.source), before)
        self.assertEqual(stat.S_IMODE(self.out.stat().st_mode), 0o755)

    def test_all_canonical_resources_and_skill_policies(self):
        self.assertEqual(self.generate().returncode, 0)
        package = self.out / "plugins/fabrica"
        for name in INVENTORY:
            with self.subTest(resource=name):
                before, after = self.source / name, package / name
                self.assertEqual(after.read_bytes(), before.read_bytes())
                self.assertEqual(stat.S_IMODE(after.stat().st_mode),
                                 0o755 if before.stat().st_mode & 0o111 else 0o644)
        skills = list((SOURCE / "skills").glob("*/SKILL.md"))
        self.assertGreater(len(skills), 0)
        self.assertEqual(len(list(package.glob("skills/*/agents/openai.yaml"))), len(skills))
        for skill in skills:
            with self.subTest(skill=skill.parent.name):
                allowed = "disable-model-invocation: true" not in skill.read_text().split("---", 2)[1]
                self.assertEqual(
                    (package / skill.parent.relative_to(SOURCE) / "agents/openai.yaml").read_text(),
                    f"policy:\n  allow_implicit_invocation: {str(allowed).lower()}\n",
                )
        local_manifest = json.loads((self.out / ".agents/plugins/marketplace.json").read_bytes())
        self.assertEqual(local_manifest["name"], "fabrica-local")
        self.assertEqual((self.out / local_manifest["plugins"][0]["source"]["path"]).resolve(), package)
        self.assertEqual(json.loads((package / "plugin.json").read_bytes())["name"], "fabrica")

    def test_excludes_everything_outside_inventory(self):
        for name in (".env", "skills/status/credentials.json", "scripts/cache/private",
                     ".worktrees/245/GIT", ".claude/settings.local.json", ".codex/auth.json",
                     "hooks/hooks.json", "opencode/config.json", "agy-agents/custom.md"):
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("LOCAL-CREDENTIAL")
        self.assertEqual(self.generate().returncode, 0)
        packaged = {p.relative_to(self.out / "plugins/fabrica").as_posix()
                    for p in (self.out / "plugins/fabrica").rglob("*") if p.is_file()}
        generated = {"plugin.json", "codex/githooks-version", *(p.replace("SKILL.md", "agents/openai.yaml")
                                      for p in INVENTORY if p.endswith("/SKILL.md"))}
        self.assertEqual(packaged, set(INVENTORY) | generated)
        self.assertFalse(any(b"LOCAL-CREDENTIAL" in p.read_bytes()
                             for p in self.out.rglob("*") if p.is_file()))

    def test_missing_resource_keeps_previous_package(self):
        self.assertEqual(self.generate().returncode, 0)
        previous = snapshot(self.out)
        (self.source / "scripts/issue-state.py").unlink()
        unbuilt = self.root / "next"
        self.fails(self.generate(output=unbuilt))
        self.assertFalse(unbuilt.exists())
        self.assertEqual(snapshot(self.out), previous)
        self.assertFalse(list(self.root.glob(".fabrica-*")))

    def test_native_layout_uses_the_same_catalog_and_excludes_legacy(self):
        native_files = runpy.run_path(str(CODEX / "build-plugin.py"))["NATIVE_FILES"]
        copy_fixture(SOURCE, self.source, native_files)
        for name in ("scripts/review-result.py", "scripts/dispatch.sh", "codex/exec-stage.py"):
            (self.source / name).parent.mkdir(exist_ok=True)
            (self.source / name).write_text("somente no clone")
        native = self.root / "native"
        result = self.command("build-plugin.py", "--native", "--source", self.source, "--output", native)
        self.assertEqual(result.returncode, 0, result.stderr)
        again = self.root / "native-again"
        result = self.command("build-plugin.py", "--native", "--source", self.source, "--output", again)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(snapshot(native), snapshot(again))
        self.assertEqual(
            {p.relative_to(native).as_posix() for p in native.rglob("*") if p.is_file()},
            set(INVENTORY) | set(native_files),
        )
        marketplace = json.loads((native / ".claude-plugin/marketplace.json").read_bytes())
        self.assertEqual((native / marketplace["plugins"][0]["source"]).resolve(), native)
        self.assertEqual(len(list(native.glob("skills/*/SKILL.md"))), 14)

        agy = self.root / "agy"
        result = self.command("build-plugin.py", "--antigravity", "--source", self.source, "--output", agy)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((agy / "agents/revisor.md").read_bytes(),
                         (SOURCE / "agy-agents/revisor.md").read_bytes())
        self.assertEqual(json.loads((agy / "agents.json").read_bytes())["entries"], [{"path": "agents/revisor.md"}])
        self.assertFalse((agy / "agy-agents/revisor.md").exists())
        self.assertNotIn("setup-statusline.sh", (agy / "hooks/hooks.json").read_text())
        self.assertIn("hooks/session-start.sh", (agy / "hooks/hooks.json").read_text())
        self.assertLess(len((agy / "skills/revisar/SKILL.md").read_bytes()), 24000)

    def test_transitive_resource_missing_from_inventory(self):
        functions = runpy.run_path(str(CODEX / "build-plugin.py"))
        build = functions["build"]
        metadata = self.root / "metadata"
        metadata.mkdir()
        shutil.copy2(CODEX / "plugin.json", metadata)
        manifest = json.loads((CODEX / "resources.json").read_text())
        manifest["files"].remove("templates/workflows/ci.yml")
        (metadata / "resources.json").write_text(json.dumps(manifest))
        with patch.dict(build.__globals__, {"METADATA": metadata}):
            with self.assertRaisesRegex(functions["BuildError"], "dependência operacional ausente"):
                build(self.source, self.out)
        self.assertFalse(self.out.exists())

    def test_existing_output_with_sentinel(self):
        self.out.mkdir()
        (self.out / "sentinel").write_text("LOCAL-CREDENTIAL")
        previous = snapshot(self.out)
        self.fails(self.generate())
        self.assertEqual(snapshot(self.out), previous)

    def test_output_created_during_generation_is_preserved(self):
        functions = runpy.run_path(str(CODEX / "build-plugin.py"))
        build, publish = functions["build"], functions["publish"]
        inodes = []

        def competing_process(stage_fd, staged, parent_fd, output_name):
            os.mkdir(output_name, dir_fd=parent_fd)
            inodes.append(self.out.stat().st_ino)
            return publish(stage_fd, staged, parent_fd, output_name)

        with patch.dict(build.__globals__, {"publish": competing_process}):
            with self.assertRaisesRegex(functions["BuildError"], "destino já existe"):
                build(self.source, self.out)
        self.assertEqual(self.out.stat().st_ino, inodes[0])
        self.assertFalse(list(self.out.iterdir()))
        self.assertFalse(list(self.root.glob(".fabrica-*")))

    def test_destination_requires_protected_ancestors(self):
        shared = self.root / "shared"
        shared.mkdir()
        shared.chmod(0o777)
        private = shared / "private"
        private.mkdir(mode=0o700)
        for target in (shared / "market", private / "market"):
            result = self.generate(output=target)
            self.fails(result)
            self.assertIn("sem proteção de escrita", result.stderr)
            self.assertFalse(target.exists())
        shared.chmod(0o1777)
        self.fails(self.generate(output=shared / "market"))
        self.assertEqual(self.generate(output=private / "market").returncode, 0)

    def test_destination_parent_change_at_validation(self):
        functions = runpy.run_path(str(CODEX / "build-plugin.py"))
        build, write_tree = functions["build"], functions["write_tree"]
        parent, renamed = self.root / "parent", self.root / "renamed"
        parent.mkdir(mode=0o700)

        def validate_and_move(stage_fd, files):
            write_tree(stage_fd, files)
            parent.rename(renamed)
            parent.mkdir(mode=0o700)
            (parent / "sentinel").touch()

        with patch.dict(build.__globals__, {"write_tree": validate_and_move}):
            with self.assertRaisesRegex(functions["BuildError"], "diretório de saída mudou"):
                build(self.source, parent / "market")
        self.assertEqual([p.name for p in parent.iterdir()], ["sentinel"])
        self.assertEqual(list(renamed.iterdir()), [])

    def test_unavailable_atomic_publication_keeps_previous_package(self):
        self.assertEqual(self.generate().returncode, 0)
        previous = snapshot(self.out)
        functions = runpy.run_path(str(CODEX / "build-plugin.py"))
        build = functions["build"]
        unavailable = Mock()
        unsupported = Mock()

        def unsupported_rename(*args):
            ctypes.set_errno(errno.EOPNOTSUPP)
            return -1

        unsupported.renameat2.side_effect = unsupported_rename
        del unavailable.renameat2
        future = self.root / "future"
        for library in (unavailable, unsupported):
            with self.subTest(library=library), patch.object(ctypes, "CDLL", return_value=library):
                with self.assertRaisesRegex(functions["BuildError"], "publicação.*sem sobrescrita|RENAME_NOREPLACE"):
                    build(self.source, future)
                self.assertFalse(future.exists())
                self.assertFalse(list(self.root.glob(".fabrica-*")))
                self.assertEqual(snapshot(self.out), previous)

    def test_path_arguments(self):
        alias = self.root / "alias"
        alias.symlink_to(self.source, target_is_directory=True)
        target = self.root / "target-link"
        target.symlink_to(self.root / "missing", target_is_directory=True)
        for source, output in ((alias, self.out), (self.source, target / "market"), (self.source, target),
                               (self.source, self.source / "dist"), (self.source, f"/{self.source}/dist"),
                               (self.source / ".." / self.source.name, self.out)):
            with self.subTest(source=source, output=output):
                self.fails(self.generate(source, output))
        self.assertFalse(self.out.exists())
        self.assertFalse((self.source / "dist").exists())
        self.assertTrue(target.is_symlink())

    def test_symlink_regular_and_special_resources(self):
        p = self.source / "scripts/check-gh.sh"
        secret = self.root / "LOCAL-CREDENTIAL"
        secret.write_text("LOCAL-CREDENTIAL")
        p.unlink()
        p.symlink_to(secret)
        self.fails(self.generate())
        p.unlink()
        os.link(secret, p)
        self.fails(self.generate())
        p.unlink()
        os.mkfifo(p)
        self.fails(self.generate(timeout=5))
        p.unlink()
        scripts = self.source / "scripts"
        scripts.rename(self.root / "outside")
        scripts.symlink_to(self.root / "outside", target_is_directory=True)
        self.fails(self.generate())
        self.assertFalse(self.out.exists())

    def test_unsafe_links_and_operands(self):
        skill = self.source / "skills/prd/SKILL.md"
        original = skill.read_text()
        (self.source / "scripts/LOCAL-CREDENTIAL.sh").touch()
        (self.root / "LOCAL-CREDENTIAL").touch()
        for ref in (
            "[inocente](../../../LOCAL-CREDENTIAL)", "[inocente](/LOCAL-CREDENTIAL)",
            "[inocente](file:///LOCAL-CREDENTIAL)", "[inocente](//host/LOCAL-CREDENTIAL)",
            "[inocente](%2e%2e/%2e%2e/%2e%2e/LOCAL-CREDENTIAL)",
            "[inocente](../../../LOCAL-CREDENTIAL(2))",
            "[inocente](../../../source/skills/prd/template.md)",
            "[inocente](LOCAL-CREDENTIAL/../template.md)",
            "[alvo]: ../../../LOCAL-CREDENTIAL",
            "Rode bash <diretório base desta skill>/../../../LOCAL-CREDENTIAL.",
            "Rode `bash <diretório base desta skill>/../../scripts/LOCAL-CREDENTIAL.sh`.",
            "Rode bash ../../../LOCAL-CREDENTIAL.",
            "Consulte scripts/LOCAL-CREDENTIAL.sh",
            "Leia agents/LOCAL-CREDENTIAL.md",
            "Rode bash <diretório base desta skill>/../../scripts/harness.sh",
        ):
            with self.subTest(ref=ref):
                skill.write_text(original + "\n" + ref + "\n")
                self.fails(self.generate())
                self.assertFalse(self.out.exists())
        self.assertFalse(list(self.root.glob(".fabrica-*")))

    def test_markdown_urls_and_operational_paths_are_distinct(self):
        path = self.source / "skills/prd/SKILL.md"
        original = path.read_text()
        path.write_text(original + "\n[documentação](../../scripts/check%2dgh.sh?doc=1#uso)\n"
                        "[HTTP](https://example.test/manual(a(b)))\n")
        self.assertEqual(self.generate().returncode, 0)
        failed = self.root / "failed"
        for ref in (
            "[rótulo](a(b(c)).md)",
            "> [rótulo]: documento-ausente.md",
            "Rode bash <diretório base>/../../scripts/check-gh.sh?doc=1",
            "Rode bash <diretório base>/../../scripts/check%2dgh.sh",
            "Consulte scripts/check-gh.sh#uso",
            "Consulte `scripts/check-gh.sh.`",
            "Rode bash scripts/check-gh.sh(sufixo)",
        ):
            with self.subTest(ref=ref):
                path.write_text(original + "\n" + ref + "\n")
                self.fails(self.generate(output=failed))
                self.assertFalse(failed.exists())

    def test_multiline_markdown_links_and_definitions(self):
        path = self.source / "skills/prd/SKILL.md"
        original = path.read_text()
        examples = (
            "[guia](\n  ../../scripts/check-gh.sh#uso\n)",
            "[guia-do-projeto]:\n  ../../scripts/check-gh.sh",
            "> [guia](\n> ../../scripts/check-gh.sh\n> )",
            "[guia](\r\n  <../../scripts/check-gh.sh> \"título\")",
            "[guia](../../scripts/check&#45;gh.sh)",
        )
        for index, example in enumerate(examples):
            with self.subTest(example=example):
                path.write_text(original + "\n" + example + "\n")
                result = self.generate(output=self.root / f"link-{index}")
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_unresolved_markdown_destinations_are_rejected(self):
        path = self.source / "skills/prd/SKILL.md"
        original = path.read_text()
        for example in (
            "[guia]()",
            "[guia](<>)",
            "[guia](\n)",
            "[guia](?query=1)",
            "[guia](#)",
            r"[guia](../../scripts/check\&#45;gh.sh)",
            "[guia](\"só título\")",
            "[guia](\n\n../../scripts/check-gh.sh)",
            "[guia](\n  guia-ausente.md\n)",
            "[guia-do-projeto]:\n  guia-ausente.md",
            "[guia-do-projeto]:",
            "[guia](../../scripts/check-gh.sh palavras sem título válido)",
            "[guia](../../scripts/check-gh.sh",
            "[guia](<../../scripts/check-gh.sh)",
            "[guia](url)",
        ):
            with self.subTest(example=example):
                path.write_text(original + "\n" + example + "\n")
                self.fails(self.generate())
                self.assertFalse(self.out.exists())

    def test_http_urls_are_not_operands(self):
        path = self.source / "skills/prd/SKILL.md"
        original = path.read_text()
        url = "https://example.test/guia?recurso=scripts/check-gh.sh#uso"
        for index, example in enumerate((
            "[documentação](" + url + ")",
            "[documentação]: " + url,
            "<" + url + ">",
            "Consulte " + url,
            "[documentação](https://example.test/?s=](valor))",
            "Consulte https://example.test/?s=](valor)",
        )):
            with self.subTest(example=example):
                path.write_text(original + "\n" + example + "\n")
                result = self.generate(output=self.root / f"http-{index}")
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_reference_matrix_markdown_context_and_inventory(self):
        builder = runpy.run_path(str(CODEX / "build-plugin.py"))
        source = PurePosixPath("skills/prd/SKILL.md")
        authorized = PurePosixPath("scripts/check-gh.sh")
        files = {authorized}
        folders = set(authorized.parents)
        local = "../../scripts/check-gh.sh"
        labels = ("guia", "https://example.test/rótulo", "<https://example.test/rótulo[x]>",
                  "Veja [o [guia]]", r"Escapes \[ e \]", "Código `x[y]`", "quebra\nno rótulo")
        links = (
            (local, local, ((source.parent, local),)),
            (f"<{local}#uso>", f"<{local}#uso>", ((source.parent, local),)),
            ("https://example.test/guia(a(b))", "https://example.test/guia(a(b))", ()),
            ("#uso", "#uso", ()),
        )
        for label, (display, raw, targets), newline in product(labels, links, ("", "\n  ", "\r\n  ")):
            with self.subTest(label=label, target=display, newline=newline):
                link = f"[{label}]({newline}{display})"
                content = f"Ver {link} e https://example.test/?p=scripts/check-gh.sh."
                inline, bare = builder["recognize"](content, source)
                self.assertEqual((inline.kind, content[inline.start:inline.end], inline.target),
                                 ("markdown-inline", link, raw))
                self.assertEqual(bare.kind, "http-text")
                self.assertEqual(content[bare.start:bare.end], bare.target)
                self.assertEqual(builder["reference_paths"](bare, source), ())
                self.assertEqual(builder["reference_paths"](inline, source), targets)
                self.assertEqual(
                    [builder["local_target"](target, base, files, folders) for base, target in targets],
                    [authorized] if targets else [],
                )
        for prefix in ("", "> ", "- "):
            with self.subTest(prefix=prefix):
                definition = f"{prefix}[https://example.test/rótulo]:\n{'> ' if prefix == '> ' else '  '}{local}"
                ref, = builder["recognize"](definition, source)
                self.assertEqual((ref.kind, definition[ref.start:ref.end], ref.target),
                                 ("markdown-definition", definition[len(prefix):], local))
                self.assertEqual(builder["reference_paths"](ref, source), ((source.parent, local),))
        adjacent = f"https://example.test/manual[guia]({local})"
        self.assertIn(("markdown-inline", local), [
            (ref.kind, ref.target) for ref in builder["recognize"](adjacent, source)
        ])

    def test_reference_matrix_operand_extent_and_normalization(self):
        builder = runpy.run_path(str(CODEX / "build-plugin.py"))
        source = PurePosixPath("skills/prd/SKILL.md")
        authorized = PurePosixPath("scripts/check-gh.sh")
        forms = (
            ("scripts/check-gh.sh", PurePosixPath("."), "scripts/check-gh.sh"),
            ("../../scripts/check-gh.sh", source.parent, "../../scripts/check-gh.sh"),
            ("<diretório base desta skill>/../../scripts/check-gh.sh", source.parent, "../../scripts/check-gh.sh"),
        )
        for interpreter, quote, (operand, base, normalized), wrapper in product(
            ("bash", "sh", "python3"), ("", "'", '"'), forms, ("", "`", "``"),
        ):
            with self.subTest(interpreter=interpreter, quote=quote, literal=operand, wrapper=wrapper):
                raw = f"{quote}{operand}{quote}"
                command = f"Execute {wrapper}{interpreter} {raw} argumento{wrapper}."
                ref, = builder["recognize"](command, source)
                self.assertEqual((ref.kind, command[ref.start:ref.end], ref.target), ("operand", raw, operand))
                self.assertEqual(builder["reference_paths"](ref, source), ((base, normalized),))
                self.assertEqual(builder["local_target"](normalized, base, {authorized}, set(authorized.parents)),
                                 authorized)

        placeholder = "<diretório base desta skill>/../<etapa>/"
        ref, = builder["recognize"](f"Diretório: `{placeholder}`", source)
        self.assertEqual((ref.kind, ref.target), ("placeholder", placeholder))
        self.assertEqual(builder["reference_paths"](ref, source), tuple(
            (source.parent, f"../{stage}/SKILL.md") for stage in STAGES
        ))

    def test_compound_command_context_matrix(self):
        builder = runpy.run_path(str(CODEX / "build-plugin.py"))
        source = PurePosixPath("skills/prd/SKILL.md")
        authorized = PurePosixPath("scripts/check-gh.sh")
        permitted = {authorized}
        folders = set(authorized.parents)
        root = PurePosixPath(".")
        for separator, program, quote, before, after in product(
            (";", "&", "&&", "|", "|&", "||"), ("bash", "sh", "python", "python3"),
            ("", "'", '"'), ("", " "), ("", " "),
        ):
            with self.subTest(separator=separator, program=program, quote=quote, before=before, after=after):
                word = f"{quote}{authorized.as_posix()}{quote}"
                text = f"`true{before}{separator}{after}{program} {word}`"
                ref, = builder["recognize"](text, source)
                self.assertEqual((ref.kind, text[ref.start:ref.end], ref.target),
                                 ("operand", word, authorized.as_posix()))
                self.assertEqual(ref.context, separator)
                self.assertEqual(builder["reference_paths"](ref, source), ((root, ref.target),))
                self.assertEqual(builder["local_target"](ref.target, root, permitted, folders), authorized)

        for wrapper, context in (("", "line"), ("`", "inline"), ("Execute ", "text")):
            with self.subTest(wrapper=wrapper):
                ref, = builder["recognize"](f"{wrapper}bash scripts/check-gh.sh", source)
                self.assertEqual((ref.kind, ref.context), ("operand", context))

        for separator, quote in product((";", "&", "&&", "|", "|&", "||"), ("", "'", '"')):
            word = f"{quote}{authorized.as_posix()}{quote}"
            text = f"`bash {word}{separator}sh {word}`"
            with self.subTest(separator=separator, quote=quote):
                refs = builder["recognize"](text, source)
                self.assertEqual([(ref.kind, ref.context) for ref in refs],
                                 [("operand", "inline"), ("operand", separator)])
                self.assertEqual([text[ref.start:ref.end] for ref in refs], [word, word])
                self.assertEqual([builder["reference_paths"](ref, source) for ref in refs],
                                 [((root, authorized.as_posix()),)] * 2)

    def test_compound_command_context_rejects_unsupported_forms(self):
        builder = runpy.run_path(str(CODEX / "build-plugin.py"))
        source = PurePosixPath("skills/prd/SKILL.md")
        authorized = PurePosixPath("scripts/check-gh.sh")
        unsupported = ("(", ")", "{", "}", "$(", "<(", ">(", ";;", ";&", ";;&", "&&&", ">", r"\;")
        for boundary, space in product(unsupported, ("", " ")):
            with self.subTest(boundary=boundary, space=space):
                text = f"`{boundary}{space}bash 'scripts/check-gh.sh'`"
                with self.assertRaisesRegex(builder["BuildError"], "fronteira de comando"):
                    builder["recognize"](text, source)
        for separator, quote in product((";", "&", "&&", "|", "|&", "||"), ("'", '"')):
            with self.subTest(separator=separator, quote=quote):
                literal = "scripts/check-gh.sh nome adicional"
                word = f"{quote}{literal}{quote}"
                text = f"`true{separator}bash {word}`"
                ref, = builder["recognize"](text, source)
                self.assertEqual((ref.kind, ref.context, text[ref.start:ref.end], ref.target),
                                 ("operand", separator, word, literal))
                with self.assertRaisesRegex(builder["BuildError"], "caminho operacional"):
                    builder["reference_paths"](ref, source)
        for word in ("'scripts/check-gh.sh", r"scripts/check\-gh.sh", "'scripts/check-gh.sh'x",
                     "scripts/check-gh.sh>", "'scripts/check-gh.sh';;"):
            with self.subTest(word=word), self.assertRaises(builder["BuildError"]):
                builder["recognize"](f"`true;bash {word}`", source)

        ref, = builder["recognize"]("`true&&sh scripts/ausente.sh`", source)
        (base, target), = builder["reference_paths"](ref, source)
        self.assertEqual((ref.kind, ref.context, ref.target, target),
                         ("operand", "&&", "scripts/ausente.sh", "scripts/ausente.sh"))
        with self.assertRaisesRegex(builder["BuildError"], "fora do inventário"):
            builder["local_target"](target, base, {authorized}, set(authorized.parents))

        with self.assertRaisesRegex(builder["BuildError"], "fronteira entre URL e comando"):
            builder["recognize"]("Ver https://example.test/?a=1&bash texto", source)
        # Mencionar um nome que só termina como um interpretador não é invocá-lo.
        self.assertEqual(builder["recognize"]("Use dash para o exemplo.", source), [])

    def test_compound_operands_reach_package_authorization(self):
        skill = self.source / "skills/prd/SKILL.md"
        original = skill.read_text()
        for index, sample in enumerate((
            "`true;bash 'scripts/check-gh.sh adicional'`",
            "`true&&bash scripts/ausente.sh`",
            "`(bash scripts/check-gh.sh)`",
        )):
            with self.subTest(sample=sample):
                skill.write_text(original + "\n" + sample + "\n")
                output = self.root / f"rejeitado-{index}"
                self.fails(self.generate(output=output))
                self.assertFalse(output.exists())
        skill.write_text(original + "\n`true;bash 'scripts/check-gh.sh'`\n")
        result = self.generate()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_nonliteral_interpreter_cannot_fall_back_to_prose(self):
        builder = runpy.run_path(str(CODEX / "build-plugin.py"))
        source = PurePosixPath("skills/prd/SKILL.md")
        spellings = (
            "'bash'", '"bash"', "/bin/bash", "./bin/sh", "../bin/python3",
            "'/um diretório/bin/bash'", '"/um diretório/bin/python"',
            r"\bash", r"ba\sh", "b'a'sh", "'bash", "bash'",
        )
        for prefix, spelling in product(("`", "`true;", "`true | ", "Execute "), spellings):
            with self.subTest(prefix=prefix, spelling=spelling):
                with self.assertRaisesRegex(builder["BuildError"], "nome de interpretador"):
                    builder["recognize"](f"{prefix}{spelling} 'scripts/check-gh.sh'", source)
        skill = self.source / source
        skill.write_text(skill.read_text() + "\n`true;'/bin/bash' 'scripts/check-gh.sh'`\n")
        self.fails(self.generate())
        self.assertFalse(self.out.exists())

    def test_interpreter_right_boundary_rejects_missing_static_operand(self):
        builder = runpy.run_path(str(CODEX / "build-plugin.py"))
        source = PurePosixPath("skills/prd/SKILL.md")
        operators = ("<", ">", "<<", ">>", "<&", ">&", "<>", "&>", "|", "||", "&&", ";", "(")
        for prefix, program, operator in product(
            ("`", "`true;", "`true | "), ("bash", "sh", "python", "python3"), operators,
        ):
            with self.subTest(prefix=prefix, program=program, operator=operator):
                with self.assertRaisesRegex(builder["BuildError"], "operador adjacente ao nome"):
                    builder["recognize"](f"{prefix}{program}{operator}scripts/check-gh.sh`", source)
        for gap, operator in product((" ", "\t"), ("<", ">", ">>", "<<<")):
            with self.subTest(gap=gap, operator=operator):
                with self.assertRaisesRegex(builder["BuildError"], "redirecionamento antes do operando"):
                    builder["recognize"](f"`true;bash{gap}{operator} scripts/check-gh.sh`", source)

        normal = "`true;bash <diretório base>/../../scripts/check-gh.sh`"
        ref, = builder["recognize"](normal, source)
        self.assertEqual((ref.kind, ref.context, normal[ref.start:ref.end]),
                         ("operand", ";", "<diretório base>/../../scripts/check-gh.sh"))
        self.assertEqual(builder["reference_paths"](ref, source),
                         ((source.parent, "../../scripts/check-gh.sh"),))

        skill = self.source / source
        skill.write_text(skill.read_text() + "\n`true;bash<scripts/check-gh.sh`\n")
        self.fails(self.generate())
        self.assertFalse(self.out.exists())

    def test_reference_matrix_rejects_ambiguous_grammar_and_unlisted_paths(self):
        builder = runpy.run_path(str(CODEX / "build-plugin.py"))
        source = PurePosixPath("skills/prd/SKILL.md")
        authorized = PurePosixPath("scripts/check-gh.sh")
        for quote, path in product(("'", '"'), ("scripts/check-gh.sh outro", "scripts/ausente com espaços.sh")):
            with self.subTest(quote=quote, path=path):
                word = quote + path + quote
                content = f"`bash {word}`"
                ref, = builder["recognize"](content, source)
                self.assertEqual((content[ref.start:ref.end], ref.target), (word, path))
                with self.assertRaisesRegex(builder["BuildError"], "caminho operacional"):
                    builder["reference_paths"](ref, source)
        for word in ("'scripts/check-gh.sh", '"scripts/check-gh.sh', "'scripts/check-gh.sh'x",
                     'scripts/"check-gh.sh"', r"scripts/check\-gh.sh", r'"scripts/check\-gh.sh"'):
            with self.subTest(word=word), self.assertRaises(builder["BuildError"]):
                builder["recognize"](f"`bash {word}`", source)
        with self.assertRaisesRegex(builder["BuildError"], "caminho inline cotado"):
            builder["recognize"]("``\"scripts/check-gh.sh contexto\"``", source)
        for word in ("$SCRIPT", "$" + "{SCRIPT}", "~/scripts/check-gh.sh", "scripts/*.sh",
                     "scripts/{check-gh,other}.sh", "-c", "<diretório base>/../<outra>/s"):
            with self.subTest(word=word), self.assertRaises(builder["BuildError"]):
                ref, = builder["recognize"](f"`bash {word} argumento`", source)
                builder["reference_paths"](ref, source)
        for sample in ("[https://example.test/rótulo](../../scripts/ausente.sh)",
                       "`bash '../../scripts/ausente.sh'`"):
            with self.subTest(sample=sample):
                ref, = builder["recognize"](sample, source)
                (base, target), = builder["reference_paths"](ref, source)
                with self.assertRaisesRegex(builder["BuildError"], "fora do inventário"):
                    builder["local_target"](target, base, {authorized}, set(authorized.parents))

    def test_reference_boundaries_reach_authorization_in_package_builder(self):
        path = self.source / "skills/prd/SKILL.md"
        original = path.read_text()
        for label, destination in (("https://example.test/guia", "../../scripts/ausente.sh"),
                                   ("https://example.test/guia", "../../scripts/check-gh.sh")):
            with self.subTest(label=label, destination=destination):
                path.write_text(original + f"\n[{label}](\n  {destination}\n)\n")
                result = self.generate()
                if destination.endswith("ausente.sh"):
                    self.fails(result)
                    self.assertFalse(self.out.exists())
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
        for quote in ("'", '"'):
            with self.subTest(quote=quote):
                path.write_text(original + f"\n`bash {quote}../../scripts/check-gh.sh sufixo{quote}`\n")
                future = self.root / "reprovado"
                self.fails(self.generate(output=future))
                self.assertFalse(future.exists())

    def test_invocation_accepts_unquoted_and_quoted_keys(self):
        path = self.source / "skills/prd/SKILL.md"
        original = path.read_text()
        for key in ("disable-model-invocation", "'disable-model-invocation'", '"disable-model-invocation"'):
            for value, allowed in (("true", "false"), ("false", "true")):
                with self.subTest(key=key, value=value):
                    path.write_text(original.replace("disable-model-invocation: true", f"{key}: {value} # fixture"))
                    output = self.root / f"mode-{key}-{value}"
                    result = self.generate(output=output)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(
                        (output / "plugins/fabrica/skills/prd/agents/openai.yaml").read_text(),
                        f"policy:\n  allow_implicit_invocation: {allowed}\n",
                    )

    def test_invocation_rejects_ambiguous_frontmatter(self):
        path = self.source / "skills/prd/SKILL.md"
        original = path.read_text()
        for policy in (
            "disable-model-invocation: true\n'disable-model-invocation': false",
            "'disable-model-invocation': true\n\"disable-model-invocation\": true",
            "\"disable-model-invocation\": true\n'disable-model-invocation': true",
            "disable-model-invocation: 'true'",
            "disable-model-invocation: \"false\"",
            "disable-model-invocation: yes",
            "disable-model-invocation: null",
            "disable-model-invocation: 1",
            "disable-model-invocation: # sem valor",
            "disable-model-invocation: &policy true",
            "disable-model-invocation: true#sem-espaço",
            "disable-model-invocation: false\u00a0",
            '"disable\\u002dmodel-invocation": true',
            '{disable-model-invocation: true}',
            "<<: *policy",
            "wrapper:\n  disable-model-invocation: true",
            "wrapper: >\n  disable-model-invocation: true",
        ):
            with self.subTest(policy=policy):
                path.write_text(original.replace("disable-model-invocation: true", policy))
                self.fails(self.generate())
                self.assertFalse(self.out.exists())

    def test_invalid_manifest_fails_without_publication_or_diagnostic_leak(self):
        previous_result = self.generate()
        self.assertEqual(previous_result.returncode, 0, previous_result.stderr)
        previous = snapshot(self.out)
        metadata = self.root / "metadata"
        metadata.mkdir()
        shutil.copy2(CODEX / "build-plugin.py", metadata)
        shutil.copy2(CODEX / "resources.json", metadata)
        valid = json.loads((CODEX / "plugin.json").read_text())
        manifests = [[], "LOCAL-CREDENTIAL", 1, True, None, {}]
        manifests.extend({k: v for k, v in valid.items() if k != field} for field in valid)
        manifests.extend({**valid, **override} for override in (
            {"name": "LOCAL-CREDENTIAL"}, {"name": False},
            {"description": " "}, {"description": []}, {"description": "texto\u0000"},
            {"$schema": "LOCAL-CREDENTIAL"}, {"$schema": {}}, {"hooks": {}},
            {"version": "01.2.3"}, {"version": "0.1"}, {"version": "0.1.2-dev"},
            {"version": "1000000000.0.0"}, {"version": "0.1000000000.0"}, {"version": "0.0.1000000000"},
            {"version": 1}, {"version": True}, {"version": None}, {"version": "LOCAL-CREDENTIAL"},
        ))
        raw_duplicate = json.dumps(valid)[:-1] + ', "version": "0.63.0"}'
        for index, raw in enumerate([*(json.dumps(value) for value in manifests), raw_duplicate, "{"]):
            with self.subTest(manifest=raw):
                (metadata / "plugin.json").write_text(raw)
                destination = self.root / f"invalid-marketplace-{index}"
                # Execute o empacotador com os metadados da fixture.
                result = subprocess.run(
                    [sys.executable, "-I", metadata / "build-plugin.py", "--source", self.source,
                     "--output", destination], capture_output=True, text=True, timeout=10,
                )
                self.fails(result)
                self.assertFalse(destination.exists())
                self.assertFalse(list(self.root.glob(".fabrica-*")))
                self.assertEqual(snapshot(self.out), previous)

    def test_initial_directory_open_failure_removes_only_created_entry(self):
        self.assertEqual(self.generate().returncode, 0)
        previous = snapshot(self.out)
        functions = runpy.run_path(str(CODEX / "build-plugin.py"))
        build, open_directory = functions["build"], functions["directory"]
        for fail_marketplace in (False, True):
            with self.subTest(fail_marketplace=fail_marketplace):
                def open_or_fail(fd, parts):
                    name = parts[0] if parts else ""
                    if (fail_marketplace and name == "marketplace"
                            or not fail_marketplace and name.startswith(".fabrica-")):
                        raise PermissionError(errno.EACCES, "fixture")
                    return open_directory(fd, parts)

                with patch.dict(build.__globals__, {"directory": open_or_fail}):
                    with self.assertRaises(PermissionError):
                        build(self.source, self.root / "failed")
                self.assertFalse((self.root / "failed").exists())
                self.assertFalse(list(self.root.glob(".fabrica-*")))
                self.assertEqual(snapshot(self.out), previous)

    def test_fixture_preserves_links_and_fifo_for_builder(self):
        path = self.source / "scripts/check-gh.sh"
        path.unlink()
        path.symlink_to("recurso-inexistente")
        copied = self.root / "copied-source"
        copied.mkdir()
        copy_fixture(self.source, copied, INVENTORY)
        self.assertEqual(os.readlink(copied / "scripts/check-gh.sh"), "recurso-inexistente")
        self.fails(self.generate(source=copied))
        (copied / "scripts/check-gh.sh").unlink()
        path.unlink()
        os.mkfifo(path)
        copy_fixture(self.source, copied, ["scripts/check-gh.sh"])
        self.assertTrue(stat.S_ISFIFO((copied / "scripts/check-gh.sh").lstat().st_mode))
        self.fails(self.generate(source=copied, timeout=4))
        path.unlink()
        (copied / "scripts/check-gh.sh").unlink()
        linked = self.root / "fixture-unlisted"
        linked.write_text("LOCAL-CREDENTIAL")
        os.link(linked, path)
        copy_fixture(self.source, copied, ["scripts/check-gh.sh"])
        copy = copied / "scripts/check-gh.sh"
        self.assertGreater(copy.stat().st_nlink, 1)
        self.assertEqual(copy.read_bytes(), b"")
        self.fails(self.generate(source=copied))

    def test_packaged_git_hook_check_uses_codex_version(self):
        self.assertEqual(self.generate().returncode, 0)
        package = self.out / "plugins/fabrica"
        version = json.loads((package / "plugin.json").read_text())["version"]
        self.assertFalse((package / ".claude-plugin").exists())
        home = self.root / "isolated-home"
        home.mkdir()
        result = subprocess.run(
            ["bash", package / "scripts/setup-githooks.sh", "--check"], cwd=home,
            env={"HOME": str(home), "PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1"},
            capture_output=True, text=True, timeout=5,
        )
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "ausente\n", ""))
        self.assertEqual((package / "codex/githooks-version").read_text(), version + "\n")
        self.assertEqual(list(home.iterdir()), [])

    def test_packaged_hook_version_rejects_invalid_sources_without_fallback(self):
        self.assertEqual(self.generate().returncode, 0)
        package = self.out / "plugins/fabrica"
        marker = package / "codex/githooks-version"
        version = marker.read_bytes()
        home = self.root / "hook-home"
        home.mkdir()

        def check(expected):
            result = subprocess.run(
                ["bash", package / "scripts/setup-githooks.sh", "--check"], cwd=home,
                env={"HOME": str(home), "PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1"},
                capture_output=True, text=True, timeout=5,
            )
            self.assertEqual((result.returncode, result.stdout), expected)
            self.assertNotIn("LOCAL-CREDENTIAL", result.stderr)
            self.assertEqual(list(home.iterdir()), [])

        invalid = (1, "falha origem-invalida\n")
        for value in (b"LOCAL-CREDENTIAL\n", version.rstrip(b"\n"), version + b"\n",
                      version[:1] + b"\x00" + version[1:], b"01.0.0\n"):
            with self.subTest(value=value):
                marker.write_bytes(value)
                check(invalid)
        marker.unlink()
        check(invalid)
        os.mkfifo(marker)
        check(invalid)
        marker.unlink()
        marker.symlink_to(package / "plugin.json")
        check(invalid)
        marker.unlink()

        manifest = package / ".claude-plugin/plugin.json"
        marker.write_text("999999999.999999999.999999999\n")
        check((0, "ausente\n"))
        marker.unlink()
        manifest.parent.mkdir()
        manifest.write_text('{\n  "version": "0.66.0"\n}\n')
        check((0, "ausente\n"))  # A origem Claude tem precedência mesmo sem marcador.
        marker.write_bytes(version)
        manifest.write_text('{\n  "version": "LOCAL-CREDENTIAL"\n}\n')
        check(invalid)  # Um manifesto Claude inválido não ativa fallback.

    def test_portable_manifest_accepts_maximum_hooks_version(self):
        manifest = json.loads((CODEX / "plugin.json").read_text())
        manifest["version"] = "999999999.999999999.999999999"
        validate = runpy.run_path(str(CODEX / "build-plugin.py"))["plugin_manifest"]
        self.assertEqual(validate(json.dumps(manifest))["version"], manifest["version"])

    def test_rejects_missing_skill_and_malformed_policy(self):
        new = self.source / "skills/nova"
        new.mkdir()
        (new / "SKILL.md").write_text("---\nname: nova\n---\n")
        self.fails(self.generate())
        shutil.rmtree(new)
        skill = self.source / "skills/prd/SKILL.md"
        data = skill.read_text().partition("\n---\n")
        for frontmatter in ("disable-model-invocation: LOCAL-CREDENTIAL",
                            "disable-model-invocation: true\ndisable-model-invocation: false"):
            skill.write_text(data[0] + "\n" + frontmatter + data[1] + data[2])
            self.fails(self.generate())
        self.assertFalse(self.out.exists())

    def write_config(self, value):
        path = self.root / ".fabrica/codex-models.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(value if isinstance(value, str) else json.dumps(value))

    def resolve(self, stage="triagem", runtime=("codex",), **kwargs):
        args = ["--runtime", *runtime] if runtime else []
        return self.command("resolve-stage.py", *args, "--stage", stage, "--project", self.root, **kwargs)

    def test_explicit_runtime_and_harness_detection(self):
        self.write_config(config())
        fake_bin = self.root / "bin"
        fake_bin.mkdir()
        codex = fake_bin / "codex"
        codex.write_text(f"#!/bin/sh\ntouch '{self.root / 'called'}'\n")
        codex.chmod(0o755)
        env = {"PATH": f"{fake_bin}:/usr/bin:/bin", "HOME": str(self.root),
               "FABRICA_MODELS_FILE": str(self.root / "LOCAL-CREDENTIAL")}
        self.fails(self.resolve(runtime=(), env=env))
        self.fails(self.resolve(runtime=("claude-code",), env=env))
        self.assertEqual(self.resolve(env=env).returncode, 0)
        self.assertFalse((self.root / "called").exists())
        harness = subprocess.run(["bash", SOURCE / "scripts/harness.sh", "detect"],
                                 env=env, capture_output=True, text=True)
        self.assertEqual((harness.returncode, harness.stdout, harness.stderr), (0, "binario\n", ""))

    def test_models_and_optional_effort_for_all_stages(self):
        value = config()
        for stage, effort in (("spec", "medium"), ("implementar", "fixture-level"), ("revisar", "high")):
            value[stage]["reasoning_effort"] = effort
        self.write_config(value)
        for stage in STAGES:
            with self.subTest(stage=stage):
                result = self.resolve(stage)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout), {"stage": stage, **value[stage]})
                self.assertEqual(self.resolve(stage).stdout, result.stdout)

    def test_non_regular_config_does_not_block_or_follow_links(self):
        path = self.root / ".fabrica/codex-models.json"
        path.parent.mkdir()
        os.mkfifo(path)
        self.fails(self.resolve(timeout=2))
        path.unlink()
        path.mkdir()
        self.fails(self.resolve(timeout=2))
        path.rmdir()
        other = self.root / "LOCAL-CREDENTIAL"
        other.write_text(json.dumps(config()))
        path.symlink_to(other)
        self.fails(self.resolve(timeout=2))
        path.unlink()
        path.parent.rmdir()
        elsewhere = self.root / "other-config"
        elsewhere.mkdir()
        (elsewhere / path.name).write_text(json.dumps(config()))
        path.parent.symlink_to(elsewhere, target_is_directory=True)
        self.fails(self.resolve(timeout=2))

    def test_malformed_configurations_keep_stdout_empty(self):
        self.fails(self.resolve())
        cases = ["", "{", "[]", "null"]
        for version in (None, True, 2, "1", 1.0):
            cases.append(config() | {"version": version})
        for key in ("version", *STAGES):
            item = config()
            item.pop(key)
            cases.append(item)
        cases.append(config() | {"modelo:opus": "LOCAL-CREDENTIAL"})
        cases.extend(config() | {"spec": invalid} for invalid in (
            "LOCAL-CREDENTIAL", [], {}, {"runtime": "claude-code", "model": "LOCAL-CREDENTIAL"},
            {"runtime": "codex"}, {"runtime": "codex", "model": None},
            {"runtime": "codex", "model": ""}, {"runtime": "codex", "model": "LOCAL-CREDENTIAL "},
            {"runtime": "codex", "model": "LOCAL-CREDENTIAL\x00"},
            {"runtime": "codex", "model": "LOCAL-CREDENTIAL\u200b"},
            {"runtime": "codex", "model": "fixture", "reasoning_effort": None},
            {"runtime": "codex", "model": "fixture", "reasoning_effort": ["low"]},
            {"runtime": "codex", "model": "fixture", "reasoning_effort": ""},
            {"runtime": "codex", "model": "fixture", "reasoning_effort": "LOCAL-CREDENTIAL\ud800"},
            {"runtime": "codex", "model": "fixture", "extra": "LOCAL-CREDENTIAL"},
        ))
        cases.append('{"version": 1, ' + json.dumps(config())[1:])
        cases.append(json.dumps(config()).replace('"codex"', '"codex", "runtime": "codex"', 1))
        for value in cases:
            with self.subTest(value=value):
                self.write_config(value)
                self.fails(self.resolve())
        self.fails(self.resolve("LOCAL-CREDENTIAL"))


if __name__ == "__main__":
    unittest.main()
