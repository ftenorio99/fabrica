#!/usr/bin/env python3
"""Resolve a configuração local de uma etapa para Codex."""

import argparse
import json
import os
import stat
import unicodedata
from contextlib import ExitStack
from pathlib import Path

STAGES = ("triagem", "spec", "implementar", "revisar")


class InvalidConfig(ValueError):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "codex: argumentos inválidos; consulte --help.\n")


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidConfig("a configuração contém chave repetida")
        result[key] = value
    return result


def read_config(project):
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as opened:
        project_fd = os.open(project, directory_flags)
        opened.callback(os.close, project_fd)
        config_dir = os.open(".fabrica", directory_flags, dir_fd=project_fd)
        opened.callback(os.close, config_dir)
        # Só abra para leitura depois de comprovar que o objeto fixado é regular.
        fd = os.open("codex-models.json", os.O_PATH | os.O_NOFOLLOW, dir_fd=config_dir)
        opened.callback(os.close, fd)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise InvalidConfig("codex-models.json deve ser um arquivo regular sem symlink")
        with open(f"/proc/self/fd/{fd}", encoding="utf-8") as stream:
            return json.load(stream, object_pairs_hook=unique_keys)


def resolve(project, stage, runtime):
    try:
        config = read_config(project)
    except InvalidConfig:
        raise
    except (OSError, ValueError, RecursionError):
        raise InvalidConfig("não consegui ler .fabrica/codex-models.json") from None
    if not isinstance(config, dict) or type(config.get("version")) is not int or config["version"] != 1:
        raise InvalidConfig("a configuração exige version: 1")
    if set(config) != {"version", *STAGES}:
        raise InvalidConfig("a configuração exige exatamente as quatro etapas")

    for name in STAGES:
        entry = config[name]
        if not isinstance(entry, dict) or set(entry) - {"runtime", "model", "reasoning_effort"}:
            raise InvalidConfig(f"campos inválidos na etapa {name}")
        if entry.get("runtime") != runtime:
            raise InvalidConfig(f"runtime incompatível na etapa {name}")
        model = entry.get("model")
        if not isinstance(model, str) or not model or any(
            char.isspace() or unicodedata.category(char) in ("Cc", "Cf", "Cs") for char in model
        ):
            raise InvalidConfig(f"model inválido na etapa {name}")
        if "reasoning_effort" in entry:
            effort = entry["reasoning_effort"]
            # O Codex 0.172.0 aceita nomes não vazios anunciados pelo modelo.
            if not isinstance(effort, str) or not effort or any(
                unicodedata.category(char) == "Cs" for char in effort
            ):
                raise InvalidConfig(f"reasoning_effort inválido na etapa {name}")
    return {"stage": stage, **config[stage]}


def main():
    parser = Parser(description=__doc__)
    parser.add_argument("--runtime", required=True, choices=("codex",))
    parser.add_argument("--stage", required=True, choices=STAGES)
    parser.add_argument("--project", required=True, type=Path)
    args = parser.parse_args()
    try:
        result = resolve(args.project, args.stage, args.runtime)
    except InvalidConfig as error:
        parser.exit(1, f"codex: {error}.\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
