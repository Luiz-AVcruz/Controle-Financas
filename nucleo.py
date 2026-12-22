"""Contabilidade de despesas pessoais, sem dependências externas.

Dinheiro oficial: centavos inteiros. JSON é intercâmbio; SQLite é a autoridade.
Nenhum dado sintético é inserido na base de uso.
"""

import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile

from backups import canon, criar_backup, hashfile, restaurar, sincronizar, sincronizar_pasta
from consultas import Consultas
from validacao import (
    CAMPOS,
    CAMPOS_CATEGORIA,
    chave_pessoa,
    data,
    exigir,
    inteiro,
    mesval,
    quantia,
    referente,
    somames,
    validar,
)

VERSAO = 1
SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE registros (
 id TEXT PRIMARY KEY, tipo TEXT NOT NULL, versao INTEGER NOT NULL CHECK(versao>0),
 conteudo TEXT NOT NULL CHECK(json_valid(conteudo))
);
CREATE TABLE auditoria (
 sequencia INTEGER PRIMARY KEY, instante TEXT NOT NULL, lote TEXT NOT NULL,
 registro TEXT NOT NULL, anterior TEXT, posterior TEXT NOT NULL, motivo TEXT NOT NULL
);
CREATE TABLE lotes (id TEXT PRIMARY KEY, hash TEXT NOT NULL, instante TEXT NOT NULL);
CREATE TRIGGER auditoria_sem_update BEFORE UPDATE ON auditoria BEGIN SELECT RAISE(ABORT,'auditoria imutavel'); END;
CREATE TRIGGER auditoria_sem_delete BEFORE DELETE ON auditoria BEGIN SELECT RAISE(ABORT,'auditoria imutavel'); END;
PRAGMA user_version=1;
"""


def hoje():
    return dt.datetime.now(dt.timezone.utc).isoformat()


class Base(Consultas):
    def __init__(self, raiz, backups):
        self.raiz = Path(raiz).resolve()
        self.backups = Path(backups).resolve()
        self.db = self.raiz / "dados/financas.sqlite"
        exigir(not self.backups.is_relative_to(self.raiz), "Backup deve ficar fora da base")

    @contextlib.contextmanager
    def trava(self):
        exigir(self.raiz.is_dir(), "Pasta raiz não existe")
        with open(self.raiz / ".operacao.lock", "a") as f:
            os.chmod(f.name, 0o600)
            fcntl.flock(f, fcntl.LOCK_EX)
            yield

    def conectar(self):
        exigir(self.db.is_file(), "Base não iniciada; execute iniciar")
        c = sqlite3.connect(f"{self.db.as_uri()}?mode=ro", uri=True)
        exigir(c.execute("PRAGMA user_version").fetchone()[0] == VERSAO, "Versão da base não suportada")
        c.row_factory = sqlite3.Row
        return c

    def exportar(self):
        with contextlib.closing(self.conectar()) as c:
            c.execute("BEGIN")  # All exported tables belong to the same read snapshot.
            return {
                "versao_esquema": VERSAO,
                "registros": {
                    r["id"]: {"tipo": r["tipo"], "versao": r["versao"], "dados": json.loads(r["conteudo"])}
                    for r in c.execute("SELECT * FROM registros ORDER BY id")
                },
                "auditoria": [dict(r) for r in c.execute("SELECT * FROM auditoria ORDER BY sequencia")],
                "lotes": [dict(r) for r in c.execute("SELECT * FROM lotes ORDER BY instante,id")],
            }

    def iniciar(self):
        with self.trava():
            exigir(not self.db.exists() and not self.db.is_symlink(), "Base já existe")
            backup = self._backup()
            (self.raiz / "dados").mkdir(mode=0o700, exist_ok=True)
            (self.raiz / "fontes").mkdir(mode=0o700, exist_ok=True)
            try:
                with contextlib.closing(sqlite3.connect(self.db)) as c:
                    c.executescript(SCHEMA)
                os.chmod(self.db, 0o600)
            except BaseException:
                self.db.unlink(missing_ok=True)
                raise
            return {
                "iniciada": True,
                "backup_anterior": str(backup),
                "aviso": "Sem gastos registrados; levantamento incompleto.",
            }

    def _montar(self, batch, pasta):
        exigir(set(batch) == {"id", "registros"}, "Lote exige somente id e registros")
        exigir(
            isinstance(batch["id"], str)
            and bool(batch["id"].strip())
            and isinstance(batch["registros"], list),
            "Lote inválido",
        )
        atual = self.exportar()["registros"]
        novo = json.loads(canon(atual))
        entradas = []
        ids = set()
        for item in batch["registros"]:
            exigir(
                set(item) <= {"id", "tipo", "dados", "versao_esperada", "motivo"}
                and {"id", "tipo", "dados"} <= set(item),
                "Envelope de entrada inválido",
            )
            id_ = item["id"]
            exigir(isinstance(id_, str) and id_ not in ids, "ID repetido no lote")
            ids.add(id_)
            old = atual.get(id_)
            exigir(
                old is not None or "versao_esperada" not in item, "Correção de registro inexistente: " + id_
            )
            exigir(
                old is None
                or (
                    inteiro(item.get("versao_esperada"))
                    and item["versao_esperada"] == old["versao"]
                    and isinstance(item.get("motivo"), str)
                    and bool(item["motivo"].strip())
                ),
                "Correção exige versão atual e motivo",
            )
            x = json.loads(canon(item["dados"]))
            arquivo = None
            exigir(isinstance(x, dict), "Dados do registro devem ser um objeto")
            if item["tipo"] == "liquidacao_acerto" and not x.get("anulado"):
                exigir(
                    data(x.get("data")) <= dt.date.today(),
                    "Liquidação futura não permitida. Use a data prevista do acerto.",
                )
            if item["tipo"] == "fonte" and x.get("natureza") == "documento" and "arquivo" in x:
                arquivo = (Path(pasta) / x.pop("arquivo")).resolve()
                exigir(arquivo.is_file(), "Documento inexistente")
                sha = hashfile(arquivo)
                exigir("sha256" in x, "Informe o sha256 do documento revisado: " + arquivo.name)
                exigir(x["sha256"] == sha, "Documento mudou desde a revisão")
                x.update(sha256=sha, armazenado="fontes/" + sha, nome=arquivo.name)
            novo[id_] = {"tipo": item["tipo"], "dados": x, "versao": 1 if old is None else old["versao"] + 1}
            if old:
                exigir(old["tipo"] == item["tipo"], "Não é permitido trocar o tipo do registro")
                if item["tipo"] == "fonte":
                    exigir(old["dados"] == x, "Fonte é imutável; crie outra e vincule")
                if item["tipo"] == "meta_destinacao":
                    exigir(old["dados"]["natureza"] == x.get("natureza"), "A natureza da meta não pode mudar")
            entradas.append((id_, old, novo[id_], item.get("motivo", "Cadastro inicial"), arquivo))
        validar(novo)
        for id_, old, atualizado, _, _ in entradas:
            x = atualizado["dados"]
            if (
                atualizado["tipo"] not in CAMPOS_CATEGORIA | {"meta_destinacao"}
                or x.get("categoria_id") is None
            ):
                continue
            anterior = old["dados"].get("categoria_id") if old else None
            mudou_mes = atualizado["tipo"] == "meta_destinacao" and old and old["dados"]["mes"] != x["mes"]
            if anterior != x["categoria_id"] or mudou_mes:
                categoria = x["categoria_id"]
                while categoria is not None:
                    dados_categoria = novo[categoria]["dados"]
                    exigir(
                        dados_categoria["ativa"],
                        "Não é permitido atribuir categoria inativa ou descendente de inativa",
                    )
                    categoria = dados_categoria.get("pai_id")
        for r in novo.values():
            if r["tipo"] == "fonte" and r["dados"]["natureza"] == "documento":
                x = r["dados"]
                dest = self.raiz / x["armazenado"]
                if dest.exists():
                    exigir(hashfile(dest) == x["sha256"], "Documento armazenado foi alterado")
                else:
                    exigir(
                        any(e[4] and e[2]["dados"].get("sha256") == x["sha256"] for e in entradas),
                        "Documento não está armazenado",
                    )
        return novo, entradas

    def preparar(self, batch, pasta=Path("."), revisao=None):
        with self.trava():
            self._conferir_revisao(revisao)
            novo, entradas = self._montar(batch, pasta)
            return {
                "valido": True,
                "lote": batch["id"],
                "alteracoes": [{"id": e[0], "versao": e[2]["versao"]} for e in entradas],
                "avisos": self._avisos(novo),
            }

    def _conferir_revisao(self, revisao):
        if revisao is not None:
            with contextlib.closing(self.conectar()) as c:
                atual = c.execute("SELECT coalesce(max(sequencia), 0) FROM auditoria").fetchone()[0]
            exigir(atual == revisao, "A base mudou. Revise a importação novamente.")

    def aplicar(self, batch, pasta=Path("."), revisao=None):
        with self.trava():
            digest = hashlib.sha256(canon(batch).encode()).hexdigest()
            with contextlib.closing(self.conectar()) as c:
                prev = c.execute("SELECT hash FROM lotes WHERE id=?", (batch["id"],)).fetchone()
            if prev:
                exigir(prev[0] == digest, "ID de lote já usado com conteúdo diferente")
                return {"reaplicado": False, "motivo": "Lote já aplicado; nenhuma alteração"}
            self._conferir_revisao(revisao)
            novo, entradas = self._montar(batch, pasta)
            backup = self._backup()
            copiados = []
            try:
                for _, _, r, _, arquivo in entradas:
                    if arquivo:
                        x = r["dados"]
                        dest = self.raiz / x["armazenado"]
                        if dest.exists():
                            exigir(hashfile(dest) == x["sha256"], "Documento mudou durante a operação")
                            sincronizar(dest)
                            continue
                        with tempfile.NamedTemporaryFile(dir=dest.parent) as temporario:
                            shutil.copyfile(arquivo, temporario.name)
                            exigir(
                                hashfile(temporario.name) == x["sha256"], "Documento mudou durante a operação"
                            )
                            os.fsync(temporario.fileno())
                            # Publica o arquivo completo antes de remover o nome temporário.
                            os.link(temporario.name, dest)
                            copiados.append(dest)
                sincronizar_pasta(self.raiz / "fontes")
                with contextlib.closing(sqlite3.connect(self.db)) as c, c:
                    c.execute("PRAGMA synchronous=FULL")
                    c.execute("BEGIN IMMEDIATE")
                    for id_, old, r, motivo, _ in entradas:
                        c.execute(
                            "INSERT INTO registros VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET tipo=excluded.tipo, versao=excluded.versao, conteudo=excluded.conteudo",
                            (id_, r["tipo"], r["versao"], canon(r["dados"])),
                        )
                        c.execute(
                            "INSERT INTO auditoria(instante,lote,registro,anterior,posterior,motivo) VALUES (?,?,?,?,?,?)",
                            (hoje(), batch["id"], id_, canon(old) if old else None, canon(r), motivo),
                        )
                    c.execute("INSERT INTO lotes VALUES (?,?,?)", (batch["id"], digest, hoje()))
            except BaseException:
                for p in copiados:
                    p.unlink(missing_ok=True)
                raise
            return {
                "aplicado": True,
                "backup_anterior": str(backup),
                "alteracoes": len(entradas),
                "avisos": self._avisos(novo),
            }

    def verificar(self):
        return self._snapshot_verificado()[0]

    def _snapshot_verificado(self):
        try:
            with contextlib.closing(self.conectar()) as c:
                exigir(
                    c.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "Falha de integridade SQLite"
                )
            exported = self.exportar()
            rs = exported["registros"]
            validar(rs)
            # Reconstruct all versions independently from the append-only log.
            reconstruido = {}
            for e in exported["auditoria"]:
                exigir(
                    (canon(reconstruido.get(e["registro"])) if e["registro"] in reconstruido else None)
                    == e["anterior"],
                    "Cadeia de auditoria divergente",
                )
                reconstruido[e["registro"]] = json.loads(e["posterior"])
            exigir(reconstruido == rs, "Auditoria não reproduz registros")
            for r in rs.values():
                if r["tipo"] == "fonte" and r["dados"]["natureza"] == "documento":
                    x = r["dados"]
                    exigir(hashfile(self.raiz / x["armazenado"]) == x["sha256"], "Fonte ausente ou alterada")
            ativos, conferidos = self._separar_avisos(rs)
            avisos = [a["texto"] for a in ativos]
            return {
                "ok": not avisos,
                "integridade": True,
                "registros": len(rs),
                "avisos": avisos,
                "avisos_conferidos": [a["texto"] for a in conferidos],
                "premissas": self._premissas(rs),
                "cobertura": "Cobertura declarada não comprova que todos os gastos foram fornecidos.",
            }, exported
        except (ValueError, OSError, sqlite3.Error) as e:
            return {"ok": False, "integridade": False, "avisos": [str(e)]}, None

    def backup(self):
        with self.trava():
            return {"arquivo": str(criar_backup(self, automatico=False))}

    def _backup(self):
        return criar_backup(self, automatico=True)
