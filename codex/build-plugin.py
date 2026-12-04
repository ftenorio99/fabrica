#!/usr/bin/env python3
"""Gera o marketplace Codex local ou a árvore nativa da Fábrica."""

import argparse
import ctypes
import errno
import html
import json
import os
import re
import secrets
import stat
import string
from contextlib import ExitStack, contextmanager
from pathlib import Path, PurePosixPath
from typing import NamedTuple
from urllib.parse import unquote, urlsplit

DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
METADATA = Path(__file__).absolute().parent
MARKDOWN_EVENT = re.compile(r"<https?://[^\s<>]+>|\\|[\[\]`]|\r?\n[ \t]*\r?\n", re.I)
DEFINITION_PREFIX = re.compile(r"[ \t]*(?:>[ \t]*)*(?:[-+*][ \t]+|[0-9]+[.)][ \t]+)?")
MARKDOWN_ESCAPES = re.compile(
    r"\\([" + re.escape(string.punctuation)
    + r"])|&(?:#[0-9]+|#[xX][0-9A-Fa-f]+|[A-Za-z][A-Za-z0-9]+);"
)
LINE_QUOTE = re.compile(r"[ \t]*(?:>[ \t]*)*")
HTTP_TEXT = re.compile(r"""(?<![\w/])https?://[^\s`<>"']+""", re.I)
FRONTMATTER_FIELD = re.compile(
    r"""([\w-]+|'[\w-]+'|"[\w-]+")[ \t]*:[ \t]+([^\r\n]+)""", re.ASCII
)
YAML_QUOTED = re.compile(r"""(?:'(?:''|[^'])*'|"(?:\\.|[^"\\])*")(?:[ \t]+#.*)?""")
PORTABLE_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
# O manifesto fornece a versão ao setup dos hooks (SPEC-246).
VERSION_COMPONENT = r"(?:0|[1-9][0-9]{0,8})"
HOOKS_VERSION = re.compile(rf"{VERSION_COMPONENT}(?:\.{VERSION_COMPONENT}){{2}}")
BASE_MARKER = re.compile(r"<diretório base(?: desta skill| da skill| da etapa)?>")
STAGE_TAIL = "../<etapa>/"
ROOTS = {"agents", "scripts", "skills", "templates"}
NATIVE_FILES = (
    ".claude-plugin/marketplace.json",
    ".claude-plugin/plugin.json",
    "agents.json",
    "agy-agents/revisor.md",
    "hooks/hooks.json",
    "hooks/protect-main.sh",
    "hooks/protect-production.sh",
    "hooks/protect-worktree.sh",
    "hooks/session-start.sh",
    "opencode/server.ts",
)
EDITORIAL_PATH = re.compile(
    r"""(?<![\w/])(?:agents|scripts|skills|templates)/[^\s`<>"',;()]+"""
)
PROGRAMS = ("bash", "sh", "python", "python3")
# Localize grafias decoradas para rejeição. O único nome aceito é literal.
PROGRAM_SPELLINGS = "|".join(r"""['"\\]*""".join(program) for program in PROGRAMS)
SHELL_START = re.compile(
    r"""(?P<spelling>(?:"[^"`\r\n]*/|'[^'`\r\n]*/|(?:[A-Za-z0-9_./~+-]*/)?['"]?)"""
    r"""\\?(?:""" + PROGRAM_SPELLINGS + r""")['"]?)(?:(?P<gap>[ \t]+)|(?=[;&|()<>{}]))"""
)
CODE_SPAN = re.compile(r"(?<!`)(?P<ticks>`+)(?!`)(?P<code>[^\r\n]+?)(?<!`)(?P=ticks)(?!`)")
WORD_END = frozenset(" \t\r\n`")
COMMAND_SEPARATORS = frozenset((";", "&", "&&", "|", "|&", "||"))
OPERATOR_CHARS = frozenset(";&|()<>{}")
INLINE_PYTHON = "-c 'import statistics,sys; print(statistics.median(map(float, sys.argv[1:])))'"
EXAMPLE_LINKS = {
    "skills/avancar/SKILL.md": ("url",),
    "skills/metricas/SKILL.md": ("url",),
    "skills/retro/SKILL.md": ("url", "<link>"),
    "skills/revisar/publicar.md": ("<link>", "<link do run>"),
    "skills/status/SKILL.md": ("url", "url do comentário"),
}


class BuildError(ValueError):
    pass


class Reference(NamedTuple):
    kind: str
    start: int
    end: int
    target: str | None
    context: str | None = None


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "codex: argumentos inválidos; consulte --help.\n")


def absolute(path):
    if ".." in path.parts:
        raise BuildError("caminho de origem ou saída inválido")
    return Path("/", *path.absolute().parts[1:])


@contextmanager
def directory(root_fd, parts):
    # Cada componente é aberto a partir do descritor anterior, sem seguir links.
    fd = os.dup(root_fd)
    try:
        for part in parts:
            child = os.open(part, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def authorized_name(name):
    if not isinstance(name, str):
        raise BuildError("inventário inválido")
    parts = name.split("/")
    if not parts or any(
        not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", part)
        or part.startswith("test-")
        for part in parts
    ):
        raise BuildError("caminho não autorizado no inventário")
    return PurePosixPath(name)


def read_file(root_fd, path, *, normalize_mode=True):
    try:
        with directory(root_fd, path.parts[:-1]) as parent:
            fd = os.open(path.name, os.O_PATH | os.O_NOFOLLOW, dir_fd=parent)
            try:
                attrs = os.fstat(fd)
                if not stat.S_ISREG(attrs.st_mode) or attrs.st_nlink != 1:
                    raise BuildError("recurso não é um arquivo regular independente")
                mode = stat.S_IMODE(attrs.st_mode)
                if normalize_mode:
                    mode = 0o755 if mode & 0o111 else 0o644
                with open(f"/proc/self/fd/{fd}", "rb") as stream:
                    return stream.read(), mode
            finally:
                os.close(fd)
    except OSError:
        raise BuildError("recurso autorizado ausente, ilegível ou simbólico") from None


def json_bytes(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()


def invocation(data):
    lines = data.replace("\r\n", "\n").split("\n")
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise BuildError("frontmatter de skill inválido")
    fields = {}
    for line in lines[1:lines.index("---", 1)]:
        if not line.strip(" \t") or line.lstrip(" \t").startswith("#"):
            continue
        match = FRONTMATTER_FIELD.fullmatch(line.rstrip(' \t'))
        if not match:
            raise BuildError("frontmatter de skill fora do formato plano")
        key, value = match.groups()
        key = key.strip("\"'")
        if key in fields:
            raise BuildError("campo duplicado no frontmatter da skill")
        if value.startswith(("'", '"')):
            if not YAML_QUOTED.fullmatch(value):
                raise BuildError("escalar cotado inválido no frontmatter da skill")
        elif value[0] in "&*!|>{[#%@`,:]}<?-":
            raise BuildError("escalar fora do formato plano no frontmatter da skill")
        fields[key] = re.split(r"[ \t]+#", value, maxsplit=1)[0].rstrip(" \t")
    flag = fields.get("disable-model-invocation", "false")
    if flag not in ("true", "false"):
        raise BuildError("política de invocação inválida")
    return flag == "false"


def link_space(content, pos, quotes, *, continuation):
    while pos < len(content) and content[pos] in " \t":
        pos += 1
    if continuation and content[pos:pos + 1] in ("\n", "\r"):
        pos += 2 if content.startswith("\r\n", pos) else 1
        prefix = LINE_QUOTE.match(content, pos)[0]
        if prefix.count(">") != quotes:
            raise BuildError("continuação Markdown fora do formato editorial")
        pos += len(prefix)
    return pos


def link_token(content, start):
    angle = content.startswith("<", start)
    pos = start + angle
    depth = 0
    while pos < len(content):
        char = content[pos]
        if char in "\r\n":
            break
        if char == "\\" and pos + 1 < len(content) and content[pos + 1] in string.punctuation:
            pos += 2
            continue
        if angle:
            if char == ">":
                return content[start:pos + 1], pos + 1
            if char == "<":
                break
        elif char in " \t":
            break
        elif char == "(":
            depth += 1
        elif char == ")":
            if not depth:
                break
            depth -= 1
        pos += 1
    if angle or depth or pos == start or content[start] in "\"'":
        raise BuildError("destino Markdown vazio ou fora do formato editorial")
    return content[start:pos], pos


def link_end(content, pos, quotes, inline):
    token_end = pos
    # O destino pode estar na linha seguinte, e o fechamento inline também.
    pos = link_space(content, pos, quotes, continuation=inline)
    next_char = content[pos:pos + 1]
    if next_char in ('"', "'", "("):
        if pos == token_end:
            raise BuildError("título Markdown sem separador")
        delimiter = ")" if next_char == "(" else next_char
        reserved = "()" if delimiter == ")" else delimiter
        title = re.match(r"(?:\\[^\r\n]|[^\\\r\n" + re.escape(reserved)
                         + r"])*" + re.escape(delimiter), content[pos + 1:])
        if title is None:
            raise BuildError("título Markdown fora do formato editorial")
        pos = link_space(content, pos + 1 + title.end(), quotes, continuation=inline)
    if inline:
        if not content.startswith(")", pos):
            raise BuildError("link Markdown fora do formato editorial")
        return pos + 1
    if pos < len(content) and content[pos] not in "\r\n":
        raise BuildError("definição de link fora do formato editorial")
    return pos


def markdown_links(content, path):
    labels = []
    pos = 0
    while event := MARKDOWN_EVENT.search(content, pos):
        token = event[0]
        pos = event.end()
        if token == "\\":
            if pos < len(content) and content[pos] in string.punctuation:
                pos += 1
        elif token == "[":
            labels.append(event.start())
        elif token == "]" and labels:
            label = labels.pop()
            line_start = content.rfind("\n", 0, label) + 1
            inline = content.startswith("(", pos)
            definition = content.startswith(":", pos) and DEFINITION_PREFIX.fullmatch(content[line_start:label])
            if not inline and not definition:
                continue
            payload = pos
            quotes = LINE_QUOTE.match(content, line_start)[0].count(">")
            start = link_space(content, pos + 1, quotes, continuation=True)
            for example in EXAMPLE_LINKS.get(path.as_posix(), ()) if inline else ():
                if content.startswith(example + ")", start):
                    pos = start + len(example) + 1
                    yield Reference("example", label, pos, None), payload
                    break
            else:
                target, end = link_token(content, start)
                pos = link_end(content, end, quotes, inline)
                kind = "markdown-inline" if inline else "markdown-definition"
                yield Reference(kind, label, pos, target), payload
        elif token == "`" and labels:
            # Colchetes em um trecho de código do rótulo são literais.
            code = CODE_SPAN.match(content, event.start())
            if code is not None:
                pos = code.end()
        elif token.startswith(("\r", "\n")):
            labels.clear()


def markdown_path(reference):
    if reference.startswith("<") and reference.endswith(">"):
        reference = reference[1:-1]
    reference = MARKDOWN_ESCAPES.sub(lambda m: m[1] or html.unescape(m[0]), reference)
    if any(ord(char) < 32 or ord(char) == 127 for char in reference):
        raise BuildError("referência local externa ou inválida")
    target = urlsplit(reference)
    if target.scheme in ("https", "http") and target.netloc:
        return None
    if target.scheme or target.netloc:
        raise BuildError("referência local externa ou inválida")
    if target.path:
        return unquote(target.path, errors="strict")
    if reference.startswith("#") and target.fragment:
        return None
    raise BuildError("destino Markdown vazio ou fora do formato editorial")


def local_target(path, base, files, folders):
    if not path or path.startswith("/") or "\\" in path or any(
        ord(char) < 32 or ord(char) == 127 for char in path
    ):
        raise BuildError("referência local externa ou inválida")
    normalized = base
    pieces = path.split("/")
    for component in pieces[:-1]:
        if component == "..":
            if normalized == PurePosixPath("."):
                raise BuildError("referência ultrapassa a raiz autorizada")
            normalized = normalized.parent
        elif component not in ("", "."):
            normalized /= component
            if normalized not in folders:
                raise BuildError("referência atravessa diretório fora do inventário")
    normalized /= pieces[-1]
    if normalized not in files:
        raise BuildError("referência a recurso fora do inventário autorizado")
    return normalized


def hide(text, start, end):
    text[start:end] = (" " if char not in "\r\n" else char for char in text[start:end])


def operator_end(content, start):
    end = start
    while end < len(content) and content[end] in OPERATOR_CHARS:
        end += 1
    return end


def command_context(content, start):
    previous = content[start - 1:start] if start else ""
    if previous and previous not in WORD_END and previous not in OPERATOR_CHARS:
        # Nomes como "dash" ou "check-sh" são texto, sem referência à CLI.
        return None
    end = start
    while end > 0 and content[end - 1] in " \t":
        end -= 1
    begin = end
    while begin > 0 and content[begin - 1] in OPERATOR_CHARS:
        begin -= 1
    if begin != end:
        separator = content[begin:end]
        if separator not in COMMAND_SEPARATORS or (begin and content[begin - 1] == "\\"):
            raise BuildError("fronteira de comando fora do formato editorial")
        return separator
    if end == 0 or content[end - 1] in "\r\n":
        return "line"
    if content[end - 1] == "`":
        return "inline"
    return "text"


def literal_word(content, start, *, operand=False):
    quote = content[start:start + 1]
    if quote in ("'", '"'):
        end = start + 1
        while end < len(content) and content[end] not in "\r\n`" and content[end] != quote:
            if content[end] == "\\":
                raise BuildError("escape em operando fora do formato editorial")
            end += 1
        if not content.startswith(quote, end):
            raise BuildError("operando com aspas sem fechamento")
        value = content[start + 1:end]
        end += 1
    else:
        marker = BASE_MARKER.match(content, start)
        end = marker.end() if marker else start
        if marker and content.startswith("/" + STAGE_TAIL, end):
            end += len(STAGE_TAIL) + 1
        while end < len(content) and content[end] not in WORD_END:
            if operand and content[end] in OPERATOR_CHARS:
                break
            if content[end] in "\"'\\":
                raise BuildError("concatenação ou escape em operando fora do formato editorial")
            end += 1
        value = content[start:end]
    if end < len(content) and content[end] not in WORD_END:
        if not operand or content[end] not in OPERATOR_CHARS:
            raise BuildError("concatenação de operando fora do formato editorial")
        if content[end:operator_end(content, end)] not in COMMAND_SEPARATORS:
            raise BuildError("fronteira de operando fora do formato editorial")
    return value, end


def is_code_path(text):
    return text.startswith(("./", "../", "file:")) or (
        text.startswith("/") and not text.startswith(("/fabrica:", "/plugin "))
    ) or text.partition("/")[0] in ROOTS


def operational_references(content, path):
    visible = list(content)
    references = []
    consumed = 0
    urls = iter(HTTP_TEXT.finditer(content))
    url = next(urls, None)
    for command in SHELL_START.finditer(content):
        start = command.end()
        if start < consumed or content[start:start + 1] in ("\r", "\n", "`", ""):
            continue
        context = command_context(content, command.start())
        if context is None:
            continue
        while url is not None and url.end() <= command.start():
            url = next(urls, None)
        if url is not None and url.start() <= command.start():
            raise BuildError("fronteira entre URL e comando fora do formato editorial")
        program = command["spelling"]
        if program not in PROGRAMS:
            raise BuildError("nome de interpretador fora do formato editorial")
        if command["gap"] is None:
            raise BuildError("operador adjacente ao nome do interpretador fora do formato editorial")
        if content[start] in "<>" and not BASE_MARKER.match(content, start):
            raise BuildError("redirecionamento antes do operando fora do formato editorial")
        # Menções fixas do manual e o cálculo editorial da mediana.
        example_end = start + len(INLINE_PYTHON)
        if content.startswith("-c`", start) or (
            path.as_posix() == "skills/metricas/SKILL.md"
            and program == "python3"
            and content.startswith(INLINE_PYTHON, start)
            and (example_end == len(content) or content[example_end] in WORD_END)
        ):
            continue
        target, end = literal_word(content, start, operand=True)
        consumed = end
        references.append(Reference("operand", start, end, target, context))
        hide(visible, start, end)

    for url in HTTP_TEXT.finditer("".join(visible)):
        references.append(Reference("http-text", url.start(), url.end(), url[0]))
        hide(visible, url.start(), url.end())

    for code in CODE_SPAN.finditer("".join(visible)):
        target = code["code"]
        if BASE_MARKER.fullmatch(target):
            continue  # O nome do placeholder sem complemento é uma menção.
        prefix = target.lstrip(" \t")
        if prefix[:1] in ("'", '"') and (
            is_code_path(prefix[1:]) or BASE_MARKER.match(prefix, 1)
        ):
            raise BuildError("caminho inline cotado fora do formato editorial")
        if BASE_MARKER.match(target):
            kind = "placeholder"
        elif is_code_path(prefix):
            kind = "code-path"
        else:
            continue
        references.append(Reference(kind, code.start("code"), code.end("code"), target))
        hide(visible, code.start(), code.end())

    prose = "".join(visible)
    for marker in re.finditer(r"<diretório base[^>\r\n]*>/", prose):
        if not BASE_MARKER.match(prose, marker.start()):
            raise BuildError("placeholder de diretório fora do formato editorial")
        target, end = literal_word(prose, marker.start())
        references.append(Reference("placeholder", marker.start(), end, target))
        hide(visible, marker.start(), end)

    for match in EDITORIAL_PATH.finditer("".join(visible)):
        target = match[0].removesuffix(".")
        references.append(Reference("prose-path", match.start(), match.start() + len(target), target))
    return references


def recognize(content, path, *, operational=True):
    visible = list(content)
    references = []
    for reference, payload in markdown_links(content, path):
        references.append(reference)
        # Uma URL no rótulo pertence ao link já reconhecido.
        for url in HTTP_TEXT.finditer(content, reference.start + 1, payload - 1):
            hide(visible, url.start(), url.end())
        hide(visible, payload, reference.end)
    if operational:
        references.extend(operational_references("".join(visible), path))
    return sorted(references, key=lambda reference: reference.start)


def reference_paths(reference, path):
    if reference.kind in ("example", "http-text"):
        return ()
    target = reference.target
    if reference.kind.startswith("markdown-"):
        destination = markdown_path(target)
        return ((path.parent, destination),) if destination is not None else ()

    marker = BASE_MARKER.match(target)
    if marker:
        tail = target[marker.end():]
        if not tail.startswith("/"):
            raise BuildError("placeholder sem caminho no formato editorial")
        target = tail[1:]
        base = path.parent
        if target == STAGE_TAIL:
            return tuple((base, f"../{name}/SKILL.md") for name in ("triagem", "spec", "implementar", "revisar"))
    else:
        base = PurePosixPath(".") if target.partition("/")[0] in ROOTS else path.parent

    if not target or target.startswith("-") or any(
        char.isspace() or char in "\\\"'`$~*?[]{}()<>|&;:" for char in target
    ):
        raise BuildError("caminho operacional fora do formato literal")
    return ((base, target),)


def validate(files, dependencies):
    folders = {folder for path in files for folder in path.parents}
    for path, (data, _) in files.items():
        if path.suffix != ".md":
            continue
        operational = path.parts[0] == "skills" or path == PurePosixPath("agents/revisor.md")
        observed = set()
        for reference in recognize(data.decode("utf-8"), path, operational=operational):
            for base, target in reference_paths(reference, path):
                if path.as_posix() == "skills/status/estados.md" and reference.kind in (
                    "operand", "prose-path"
                ) and target == "scripts/test-issue-state.sh":
                    continue  # Referência editorial ao teste do repositório.
                resolved = local_target(target, base, files, folders)
                if not reference.kind.startswith("markdown-"):
                    observed.add(resolved)
        if observed != dependencies.get(path, set()):
            raise BuildError("dependências operacionais divergem do inventário")


def plugin_manifest(data):
    def unique_fields(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise BuildError("manifesto Codex contém campo duplicado")
        return fields

    plugin = json.loads(data, object_pairs_hook=unique_fields)
    if not isinstance(plugin, dict) or plugin.keys() != {"$schema", "name", "description", "version"}:
        raise BuildError("estrutura inválida no manifesto Codex")
    if plugin["$schema"] != PORTABLE_SCHEMA or plugin["name"] != "fabrica":
        raise BuildError("identidade inválida no manifesto Codex")
    description = plugin["description"]
    if not isinstance(description, str) or not description.strip() or any(
        ord(char) < 32 or ord(char) == 127 or 0xD800 <= ord(char) <= 0xDFFF for char in description
    ):
        raise BuildError("descrição inválida no manifesto Codex")
    version = plugin["version"]
    if not isinstance(version, str) or not HOOKS_VERSION.fullmatch(version):
        raise BuildError("versão inválida no manifesto Codex")
    return plugin


def load_package(source_fd, *, layout="codex"):
    # O inventário e o manifesto vêm do diretório confiável da ferramenta,
    # mesmo quando --source seleciona outro clone.
    root_fd = os.open("/", DIRECTORY)
    try:
        with directory(root_fd, METADATA.parts[1:]) as metadata_fd:
            manifest = json.loads(read_file(metadata_fd, PurePosixPath("resources.json"))[0])
            plugin = plugin_manifest(read_file(metadata_fd, PurePosixPath("plugin.json"))[0])
    finally:
        os.close(root_fd)
    paths = [authorized_name(name) for name in manifest["files"]]
    if len(paths) != len(set(paths)):
        raise BuildError("inventário contém recursos repetidos")
    files = {path: read_file(source_fd, path) for path in sorted(paths)}
    # Inclui arestas transitivas dos scripts que leem recursos do pacote.
    dependencies = {
        authorized_name(name): {authorized_name(target) for target in targets}
        for name, targets in manifest["dependencies"].items()
    }
    if any(name not in files or targets - files.keys() for name, targets in dependencies.items()):
        raise BuildError("dependência operacional ausente no inventário")

    validate(files, dependencies)
    skills = {p for p in files if p.match("skills/*/SKILL.md")}
    with directory(source_fd, ("skills",)) as skills_fd:
        # Detecte novas skills para exigir uma decisão explícita no inventário.
        for name in os.listdir(skills_fd):
            info = os.stat(name, dir_fd=skills_fd, follow_symlinks=False)
            if stat.S_ISLNK(info.st_mode):
                raise BuildError("diretório simbólico no catálogo de skills")
            if not stat.S_ISDIR(info.st_mode):
                continue
            with directory(skills_fd, (name,)) as folder:
                if "SKILL.md" in os.listdir(folder) and PurePosixPath("skills", name, "SKILL.md") not in skills:
                    raise BuildError("skill canônica ausente no inventário")
    if layout != "codex":
        native_files = {PurePosixPath(name): read_file(source_fd, PurePosixPath(name)) for name in NATIVE_FILES}
        claude = json.loads(native_files[PurePosixPath(".claude-plugin/plugin.json")][0])
        if claude.get("name") != plugin["name"] or claude.get("version") != plugin["version"]:
            raise BuildError("manifestos Claude e Codex divergem")
        native_package = files | native_files
        if layout == "antigravity":
            # O conversor lê agents/ e agents.json. Aponte ambos ao mesmo agente.
            native_package[PurePosixPath("agents/revisor.md")] = native_package.pop(PurePosixPath("agy-agents/revisor.md"))
            native_package[PurePosixPath("agents.json")] = (json_bytes({"entries": [{"path": "agents/revisor.md"}]}), 0o644)
            hook_path = PurePosixPath("hooks/hooks.json")
            hooks = json.loads(native_package[hook_path][0])
            for group in hooks["hooks"]["SessionStart"]:
                group["hooks"] = [hook for hook in group["hooks"] if "/scripts/setup-statusline.sh" not in hook["command"]]
            native_package[hook_path] = (json_bytes(hooks), 0o644)
        return native_package

    packaged = {PurePosixPath("plugins/fabrica") / path: value for path, value in files.items()}
    for skill in skills:
        policy = str(invocation(files[skill][0].decode("utf-8"))).lower()
        path = PurePosixPath("plugins/fabrica") / skill.parent / "agents/openai.yaml"
        packaged[path] = (f"policy:\n  allow_implicit_invocation: {policy}\n".encode(), 0o644)
    version = plugin["version"]
    packaged[PurePosixPath("plugins/fabrica/codex/githooks-version")] = ((version + "\n").encode(), 0o644)
    packaged[PurePosixPath("plugins/fabrica/plugin.json")] = (
        json_bytes(plugin), 0o644
    )
    packaged[PurePosixPath(".agents/plugins/marketplace.json")] = (json_bytes({
        "name": "fabrica-local",
        "plugins": [{
            "name": "fabrica",
            "source": {"source": "local", "path": "./plugins/fabrica"},
            "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
            "category": "Productivity",
        }],
    }), 0o644)
    return packaged


def publish(stage_fd, staging_name, parent_fd, output_name):
    # rename comum pode substituir um diretório vazio criado durante a geração.
    try:
        rename = ctypes.CDLL(None, use_errno=True).renameat2
    except AttributeError:
        raise BuildError("publicação exige renameat2 com RENAME_NOREPLACE") from None
    rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    rename_noreplace = 1
    if rename(stage_fd, os.fsencode(staging_name), parent_fd, os.fsencode(output_name), rename_noreplace):
        error = ctypes.get_errno()
        if error == errno.EEXIST:
            raise BuildError("o destino já existe e foi preservado")
        if error in (errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP, errno.EXDEV):
            raise BuildError("o sistema de arquivos ou o kernel não oferece publicação atômica sem sobrescrita")
        raise BuildError("não consegui publicar sem sobrescrever o destino")


def identity(attrs):
    return attrs.st_dev, attrs.st_ino


@contextmanager
def output_parent(root_fd, parts, source_id):
    # Pai privado. Ancestrais compartilhados só são aceitos quando o sticky
    # bit protege a próxima entrada, que também precisa de dono confiável.
    with ExitStack() as opened:
        fd = opened.enter_context(directory(root_fd, ()))
        for part in (*parts, None):
            attrs = os.fstat(fd)
            shared = attrs.st_mode & 0o022
            if attrs.st_uid not in (0, os.geteuid()) or (
                shared and (part is None or not attrs.st_mode & stat.S_ISVTX)
            ):
                raise BuildError("diretório de saída ou ancestral sem proteção de escrita")
            if identity(attrs) == source_id:
                raise BuildError("o destino deve ficar fora da origem")
            if part is not None:
                fd = opened.enter_context(directory(fd, (part,)))
        yield fd


def same_entry(parent_fd, name, fd):
    try:
        attrs = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return identity(attrs) == identity(os.fstat(fd))


def clear_tree(fd):
    for entry in os.listdir(fd):
        attrs = os.stat(entry, dir_fd=fd, follow_symlinks=False)
        if attrs.st_uid != os.geteuid():
            raise BuildError("o temporário contém recurso de outro proprietário")
        if stat.S_ISDIR(attrs.st_mode):
            with directory(fd, (entry,)) as child:
                if not same_entry(fd, entry, child) or identity(attrs) != identity(os.fstat(child)):
                    raise BuildError("o temporário mudou durante a limpeza")
                clear_tree(child)
                if not same_entry(fd, entry, child):
                    raise BuildError("o temporário mudou durante a limpeza")
                os.rmdir(entry, dir_fd=fd)
        else:
            os.unlink(entry, dir_fd=fd)


@contextmanager
def created_directory(parent_fd, name):
    os.mkdir(name, 0o700, dir_fd=parent_fd)
    created = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
    with ExitStack() as opened:
        try:
            fd = opened.enter_context(directory(parent_fd, (name,)))
        except OSError:
            # Em falha de abertura, remova só o diretório vazio que criamos.
            # O pai protegido impede que terceiros troquem a entrada.
            try:
                current = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                if identity(current) == identity(created) and current.st_uid == os.geteuid():
                    os.rmdir(name, dir_fd=parent_fd)
            raise
        if identity(os.fstat(fd)) != identity(created):
            raise BuildError("o diretório recém-criado mudou")
        yield fd


@contextmanager
def temporary_tree(parent_fd):
    name = ".fabrica-" + secrets.token_hex(16)
    with created_directory(parent_fd, name) as fd:
        try:
            yield fd
        finally:
            # A limpeza usa apenas a entrada com a identidade criada pelo gerador.
            if same_entry(parent_fd, name, fd):
                clear_tree(fd)
                if same_entry(parent_fd, name, fd):
                    os.rmdir(name, dir_fd=parent_fd)


def write_tree(stage_fd, files):
    folders = {folder for path in files for folder in path.parents}
    for folder in sorted(folders):
        if folder == PurePosixPath("."):
            continue
        with directory(stage_fd, folder.parts[:-1]) as parent:
            with created_directory(parent, folder.name) as child:
                os.fchmod(child, 0o755)
    for path, (data, mode) in sorted(files.items()):
        with directory(stage_fd, path.parts[:-1]) as parent:
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            fd = os.open(path.name, flags, 0o600, dir_fd=parent)
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                os.fchmod(stream.fileno(), mode)

    entries = {folder: set() for folder in folders}
    for path in files.keys() | folders:
        if path != PurePosixPath("."):
            entries[path.parent].add(path.name)
    for folder, expected in entries.items():
        with directory(stage_fd, folder.parts) as fd:
            if set(os.listdir(fd)) != expected:
                raise BuildError("o layout final diverge do inventário")
            if folder.parts and stat.S_IMODE(os.fstat(fd).st_mode) != 0o755:
                raise BuildError("o modo do diretório final diverge do inventário")
    for path, (data, mode) in files.items():
        actual, actual_mode = read_file(stage_fd, path, normalize_mode=False)
        if actual != data or actual_mode != mode:
            raise BuildError("o layout final diverge do inventário")


def build(source, output, *, layout="codex"):
    source, output = absolute(source), absolute(output)
    if output.is_relative_to(source) or not output.name:
        raise BuildError("o destino deve ficar fora da origem")
    parent_parts = output.parts[1:-1]
    root = os.open("/", DIRECTORY)
    try:
        with directory(root, source.parts[1:]) as source_fd:
            source_id = identity(os.fstat(source_fd))
            with output_parent(root, parent_parts, source_id) as parent_fd:
                build_at(root, parent_parts, source_id, source_fd, parent_fd, output.name, layout=layout)
    finally:
        os.close(root)
    return output


def build_at(root, parent_parts, source_id, source_fd, parent_fd, output_name, *, layout="codex"):
    try:
        os.stat(output_name, dir_fd=parent_fd, follow_symlinks=False)
    except FileNotFoundError:
        pass
    else:
        raise BuildError("o destino já existe e foi preservado")
    files = load_package(source_fd, layout=layout)
    with temporary_tree(parent_fd) as scratch_fd:
        with created_directory(scratch_fd, "marketplace") as stage_fd:
            write_tree(stage_fd, files)
            os.fchmod(stage_fd, 0o755)
            # A política de permissões impede terceiros de trocar os nomes
            # usados no rename entre a conferência e a publicação.
            with output_parent(root, parent_parts, source_id) as checked_fd:
                if identity(os.fstat(checked_fd)) != identity(os.fstat(parent_fd)):
                    raise BuildError("o diretório de saída mudou durante a geração")
                if not same_entry(scratch_fd, "marketplace", stage_fd):
                    raise BuildError("a árvore temporária mudou durante a geração")
                publish(scratch_fd, "marketplace", checked_fd, output_name)
            with output_parent(root, parent_parts, source_id) as checked_fd:
                if not same_entry(checked_fd, output_name, stage_fd):
                    raise BuildError("o caminho publicado mudou durante a geração")


def main():
    parser = Parser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    layouts = parser.add_mutually_exclusive_group()
    layouts.add_argument("--native", dest="layout", action="store_const", const="native",
                         help="gera a árvore para Claude Code e OpenCode")
    layouts.add_argument("--antigravity", dest="layout", action="store_const", const="antigravity",
                         help="gera a árvore para conversão pelo agy")
    parser.set_defaults(layout="codex")
    args = parser.parse_args()
    try:
        output = build(args.source, args.output, layout=args.layout)
    except BuildError as error:
        parser.exit(1, f"codex: {error}.\n")
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        parser.exit(1, "codex: origem, destino ou inventário inválido ou inacessível.\n")
    print(output)


if __name__ == "__main__":
    main()
