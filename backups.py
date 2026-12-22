"""Cópias locais, retenção por base e restauração verificada."""

import contextlib
import datetime as dt
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tarfile
import tempfile
import uuid
import warnings

from validacao import exigir


def canon(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def hashfile(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def sincronizar(p):
    with open(p, "rb") as f:
        os.fsync(f.fileno())


def sincronizar_pasta(p):
    fd = os.open(p, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def excedentes(pasta, prefixo, agora):
    """Só considera arquivos automáticos desta base, depois da prova de restauração."""
    formato = re.compile(re.escape(prefixo) + r"(\d{8}-\d{6}-\d{6})-[a-f0-9]{32}\.tar\.gz")
    periodos = set()
    recentes = 0
    for arquivo in sorted(pasta.glob(prefixo + "*.tar.gz"), reverse=True):
        nome = formato.fullmatch(arquivo.name)
        if not nome or arquivo.is_symlink() or not arquivo.is_file():
            continue
        try:
            instante = dt.datetime.strptime(nome[1], "%Y%m%d-%H%M%S-%f")
        except ValueError:
            continue
        if instante > agora:
            continue
        idade = (agora.date() - instante.date()).days
        periodo = instante.date() if idade < 30 else (instante.year, instante.month)
        recentes += 1
        if recentes > 20 and periodo in periodos:
            yield arquivo
        periodos.add(periodo)


def criar_backup(base, *, automatico):
    """Snapshot consistente e verificado antes de qualquer mudança oficial."""
    base.backups.mkdir(parents=True, mode=0o700, exist_ok=True)
    agora = dt.datetime.now()
    prefixo = ""
    if automatico and base.db.is_file():
        origem = hashlib.sha256(os.fsencode(base.raiz)).hexdigest()[:24]
        prefixo = f"auto-{origem}-"
    arquivo = base.backups / f"{prefixo}{agora:%Y%m%d-%H%M%S-%f}-{uuid.uuid4().hex}.tar.gz"
    with tempfile.TemporaryDirectory() as tmp:
        staging = Path(tmp) / "snapshot"
        staging.mkdir()
        ignorar = {
            ".ruff_cache",
            ".venv",
            ".agents",
            ".claude",
            ".codex",
            ".aws",
            "node_modules",
            "app/src-tauri/target",
            "app/src-tauri/gen",
        }

        def falha(exc):
            raise exc

        for pasta, diretorios, arquivos in os.walk(base.raiz, onerror=falha):
            pasta = Path(pasta)
            for nome in diretorios.copy():
                caminho = pasta / nome
                if nome in ("__pycache__", ".git") or caminho.relative_to(base.raiz).as_posix() in ignorar:
                    diretorios.remove(nome)
                elif caminho.is_symlink():
                    diretorios.remove(nome)
                    arquivos.append(nome)
            for nome in arquivos:
                p = pasta / nome
                rel = p.relative_to(base.raiz)
                if nome in (".operacao.lock", ".git") or rel.as_posix() in ignorar:
                    continue
                if rel.parent == Path("dados") and nome.startswith("financas.sqlite"):
                    continue
                if p.is_file() or p.is_symlink():
                    dest = staging / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, dest, follow_symlinks=False)
        if base.db.exists():
            dest = staging / "dados/financas.sqlite"
            dest.parent.mkdir(exist_ok=True)
            with contextlib.closing(base.conectar()) as src, contextlib.closing(sqlite3.connect(dest)) as dst:
                src.backup(dst)
        manifest = {}
        for p in staging.rglob("*"):
            if p.is_symlink():
                manifest[str(p.relative_to(staging))] = {"link": os.readlink(p)}
            elif p.is_file():
                manifest[str(p.relative_to(staging))] = hashfile(p)
        (staging / "MANIFESTO.json").write_text(canon(manifest))
        try:
            with tarfile.open(arquivo, "x:gz") as tar:
                for p in sorted(staging.rglob("*")):
                    if p.is_symlink() or p.is_file():
                        tar.add(p, arcname=str(p.relative_to(staging)), recursive=False)
            os.chmod(arquivo, 0o600)
            restaurar(arquivo, Path(tmp) / "prova", exigir_base=bool(prefixo))
            sincronizar(arquivo)
            sincronizar_pasta(base.backups)
        except BaseException:
            arquivo.unlink(missing_ok=True)
            raise
    if prefixo:
        try:
            for anterior in excedentes(base.backups, prefixo, agora):
                anterior.unlink()
        except OSError as erro:
            warnings.warn(f"Backup verificado. Retenção incompleta: {erro}")
    return arquivo


def restaurar(arquivo, destino, exigir_base=False):
    from nucleo import Base

    arquivo = Path(arquivo)
    destino = Path(destino)
    exigir(not destino.exists(), "Restauração exige destino novo; não sobrescreve a base ativa")
    side = arquivo.with_suffix(arquivo.suffix + ".sha256")
    if side.exists():
        checksum = side.read_text().split()
        exigir(checksum and checksum[0] == hashfile(arquivo), "Checksum do arquivo divergente")
    with tempfile.TemporaryDirectory(dir=destino.parent) as tmp:
        stage = Path(tmp) / "restaurado"
        stage.mkdir(mode=0o700)
        inventario = {}
        links = []
        try:
            with gzip.open(arquivo, "rb") as stream, tarfile.open(fileobj=stream, mode="r|") as tar:
                for membro in tar:
                    p = Path(membro.name)
                    exigir(
                        p.parts
                        and p.as_posix() == membro.name
                        and not p.is_absolute()
                        and ".." not in p.parts
                        and membro.name not in inventario
                        and (membro.isfile() or membro.issym()),
                        "Membro de backup inseguro",
                    )
                    target = stage / p
                    if membro.issym():
                        exigir(
                            membro.name not in ("MANIFESTO.json", "dados", "fontes", "dados/financas.sqlite")
                            and not Path(membro.linkname).is_absolute()
                            and (target.parent / membro.linkname).resolve().is_relative_to(stage),
                            "Backup recusa links simbólicos que apontam para fora da base",
                        )
                        links.append((target, membro.linkname, membro.mtime))
                        inventario[membro.name] = {"link": membro.linkname}
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                        with tar.extractfile(membro) as src, open(target, "xb") as dst:
                            shutil.copyfileobj(src, dst)
                        os.chmod(target, 0o600 | (membro.mode & 0o100))
                        os.utime(target, (membro.mtime, membro.mtime))
                        inventario[membro.name] = hashfile(target)
                while stream.read(1024 * 1024):
                    pass
        except (OSError, EOFError, tarfile.TarError) as exc:
            raise ValueError("Não foi possível extrair o arquivo de backup") from exc
        exigir("MANIFESTO.json" in inventario, "Backup sem manifesto de verificação")
        manifest = json.loads((stage / "MANIFESTO.json").read_text())
        inventario.pop("MANIFESTO.json")
        exigir(manifest == inventario, "Inventário ou hash do backup divergente")
        caminhos_link = {target for target, _, _ in links}
        for target, link, mtime in links:
            exigir(
                caminhos_link.isdisjoint(target.parents), "Backup não pode conter arquivos dentro de um link"
            )
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            target.symlink_to(link)
            os.utime(target, (mtime, mtime), follow_symlinks=False)
        for target, _, _ in links:
            try:
                dentro = target.resolve().is_relative_to(stage)
            except RuntimeError as exc:
                raise ValueError("Backup contém um ciclo de links simbólicos") from exc
            exigir(dentro, "Link do backup aponta para fora da base")
        db = stage / "dados/financas.sqlite"
        exigir(not exigir_base or db.is_file(), "O backup não contém uma base financeira.")
        if db.exists():
            (stage / "fontes").mkdir(mode=0o700, exist_ok=True)
        if db.exists():
            b = Base(stage, Path(tmp) / "backups")
            proof = b.verificar()
            exigir(proof["integridade"], "Base restaurada inválida: " + str(proof))
        (stage / "MANIFESTO.json").unlink()
        # Reserve a new destination, then expose the verified directory atomically.
        destino.mkdir(mode=0o700)
        try:
            stage.replace(destino)
        except BaseException:
            with contextlib.suppress(OSError):
                destino.rmdir()
            raise
    return {
        "restaurado": str(destino),
        "hashes_conferidos": len(manifest),
        "base_presente": (destino / "dados/financas.sqlite").exists(),
    }
