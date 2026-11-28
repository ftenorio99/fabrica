"""Prepare cópias descartáveis das fontes do plugin sem ler alvos de links."""

import os
import shutil
import stat
import tempfile
from contextlib import ExitStack
from pathlib import PurePosixPath


def copy_fixture(source, destination, names):
    for name in names:
        parts = PurePosixPath(name).parts
        if not parts or any(part in ("/", "..") for part in parts):
            raise ValueError("caminho de fixture inválido")
        copy = destination
        with ExitStack() as opened:
            fd = os.open(source, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW)
            opened.callback(os.close, fd)
            for part in parts:
                copy /= part
                fd = os.open(part, os.O_PATH | os.O_NOFOLLOW, dir_fd=fd)
                opened.callback(os.close, fd)
                attrs = os.fstat(fd)
                mode = stat.S_IMODE(attrs.st_mode)
                if stat.S_ISLNK(attrs.st_mode):
                    if not copy.is_symlink():
                        copy.symlink_to(os.readlink("", dir_fd=fd))
                    break
                if stat.S_ISDIR(attrs.st_mode):
                    copy.mkdir(exist_ok=True)
                    continue
                if stat.S_ISREG(attrs.st_mode):
                    if attrs.st_nlink > 1:
                        # Preserve nlink > 1 sem ler os bytes do inode compartilhado.
                        other_fd, other = tempfile.mkstemp(prefix=".fixture-link-", dir=destination)
                        os.close(other_fd)
                        os.link(other, copy)
                    else:
                        with open(f"/proc/self/fd/{fd}", "rb") as reader, copy.open("wb") as writer:
                            shutil.copyfileobj(reader, writer)
                elif stat.S_ISFIFO(attrs.st_mode):
                    os.mkfifo(copy, mode)
                else:
                    raise ValueError("tipo de arquivo não suportado na fixture")
                copy.chmod(mode)
