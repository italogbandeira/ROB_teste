"""Fila e resultados em SQLite. O PDF nunca é gravado em disco: só o JSON extraído."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

RETENCAO = timedelta(days=7)


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Armazenamento:
    def __init__(self, caminho: Path):
        caminho.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(caminho, check_same_thread=False)
        self._trava = threading.Lock()
        self._db.execute("PRAGMA secure_delete = ON")  # o que é apagado não fica legível no arquivo
        with self._trava, self._db:
            self._db.executescript(
                """
                CREATE TABLE IF NOT EXISTS processos (
                    id TEXT PRIMARY KEY,
                    numero_sei TEXT,
                    situacao TEXT NOT NULL,          -- na_fila | processando | pronto | erro
                    resultado TEXT,
                    erro TEXT,
                    criado_em TEXT NOT NULL,
                    atualizado_em TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_sei ON processos(numero_sei);
                -- auditoria sem dado pessoal: só o nº SEI, o que aconteceu e quando
                CREATE TABLE IF NOT EXISTS auditoria (
                    quando TEXT NOT NULL,
                    numero_sei TEXT,
                    acao TEXT NOT NULL,
                    detalhe TEXT
                );
                -- certo/errado marcado no painel: só o nome do campo, nunca o valor
                -- memória: contadores por campo e característica (nunca valores), ver memoria.py
                CREATE TABLE IF NOT EXISTS memoria (
                    campo TEXT NOT NULL,
                    chave TEXT NOT NULL,
                    certos INTEGER NOT NULL DEFAULT 0,
                    errados INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (campo, chave)
                );
                -- ficha de cada campo lido, sem dado pessoal (valor só como molde), ver ficha.py
                CREATE TABLE IF NOT EXISTS fichas (
                    processo TEXT NOT NULL,
                    campo TEXT NOT NULL,
                    situacao TEXT,
                    documento TEXT,
                    pagina INTEGER,
                    como TEXT,
                    molde TEXT,
                    motivo_agente TEXT,
                    checagens TEXT,                  -- JSON: lista de textos
                    veredito TEXT,                   -- certo | errado | NULL (ainda sem marcação)
                    motivo_voto TEXT,
                    criado_em TEXT NOT NULL,
                    PRIMARY KEY (processo, campo)
                );
                CREATE TABLE IF NOT EXISTS avaliacoes (
                    processo TEXT NOT NULL,          -- id aleatório do envio
                    campo TEXT NOT NULL,
                    situacao TEXT NOT NULL,          -- como o agente tinha marcado
                    documento TEXT,                  -- tipo do documento de origem
                    veredito TEXT NOT NULL,          -- certo | errado
                    motivo TEXT,
                    quando TEXT NOT NULL,
                    PRIMARY KEY (processo, campo)
                );
                """
            )

    def criar(self, id_: str) -> None:
        with self._trava, self._db:
            self._db.execute(
                "INSERT INTO processos (id, situacao, criado_em, atualizado_em) VALUES (?, 'na_fila', ?, ?)",
                (id_, _agora(), _agora()),
            )

    def atualizar(self, id_: str, situacao: str, *, numero_sei: str | None = None,
                  resultado: dict | None = None, erro: str | None = None) -> None:
        with self._trava, self._db:
            self._db.execute(
                """UPDATE processos SET situacao = ?, numero_sei = COALESCE(?, numero_sei),
                   resultado = COALESCE(?, resultado), erro = ?, atualizado_em = ? WHERE id = ?""",
                (situacao, numero_sei, json.dumps(resultado, ensure_ascii=False) if resultado else None,
                 erro, _agora(), id_),
            )

    def buscar(self, chave: str) -> dict | None:
        """Busca pelo id do envio ou pelo nº SEI (o mais recente)."""
        with self._trava:
            linha = self._db.execute(
                """SELECT id, numero_sei, situacao, resultado, erro, criado_em FROM processos
                   WHERE id = ? OR numero_sei = ? ORDER BY criado_em DESC LIMIT 1""",
                (chave, chave),
            ).fetchone()
        if not linha:
            return None
        id_, sei, situacao, resultado, erro, criado = linha
        return {"id": id_, "numero_sei": sei, "situacao": situacao, "erro": erro, "criado_em": criado,
                "resultado": json.loads(resultado) if resultado else None}

    def listar(self) -> list[dict]:
        with self._trava:
            linhas = self._db.execute(
                "SELECT id, numero_sei, situacao, criado_em FROM processos ORDER BY criado_em DESC LIMIT 200"
            ).fetchall()
        return [{"id": i, "numero_sei": s, "situacao": st, "criado_em": c} for i, s, st, c in linhas]

    def apagar(self, chave: str) -> int:
        with self._trava, self._db:
            return self._db.execute("DELETE FROM processos WHERE id = ? OR numero_sei = ?", (chave, chave)).rowcount

    def apagar_tudo(self) -> int:
        """Apaga a fila e os resultados. A auditoria (sem dado pessoal) fica."""
        with self._trava, self._db:
            return self._db.execute("DELETE FROM processos").rowcount

    def auditar(self, numero_sei: str | None, acao: str, detalhe: dict | None = None) -> None:
        with self._trava, self._db:
            self._db.execute(
                "INSERT INTO auditoria VALUES (?, ?, ?, ?)",
                (_agora(), numero_sei, acao, json.dumps(detalhe, ensure_ascii=False) if detalhe else None),
            )

    def avaliar(self, processo: str, campo: str, situacao: str, documento: str | None,
                veredito: str | None, motivo: str | None) -> str | None:
        """Grava ou troca a marcação de um campo; sem veredito, desfaz. Devolve a marcação anterior."""
        with self._trava, self._db:
            antes = self._db.execute("SELECT veredito FROM avaliacoes WHERE processo = ? AND campo = ?",
                                     (processo, campo)).fetchone()
            anterior = antes[0] if antes else None
            if veredito is None:
                self._db.execute("DELETE FROM avaliacoes WHERE processo = ? AND campo = ?", (processo, campo))
                return anterior
            self._db.execute("INSERT OR REPLACE INTO avaliacoes VALUES (?, ?, ?, ?, ?, ?, ?)",
                             (processo, campo, situacao, documento, veredito, motivo, _agora()))
            return anterior

    def fichar(self, processo: str, fichas: list[dict]) -> None:
        with self._trava, self._db:
            for f in fichas:
                self._db.execute(
                    "INSERT OR REPLACE INTO fichas (processo, campo, situacao, documento, pagina, como, molde, "
                    "motivo_agente, checagens, criado_em) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (processo, f["campo"], f["situacao"], f["documento"], f["pagina"], f["como"], f["molde"],
                     f["motivo_agente"], json.dumps(f["checagens"], ensure_ascii=False), _agora()))

    def ficha_votar(self, processo: str, campo: str, veredito: str | None, motivo: str | None) -> None:
        with self._trava, self._db:
            self._db.execute("UPDATE fichas SET veredito = ?, motivo_voto = ? WHERE processo = ? AND campo = ?",
                             (veredito, motivo, processo, campo))

    def fichas_todas(self) -> list[dict]:
        with self._trava:
            cur = self._db.execute("SELECT * FROM fichas ORDER BY criado_em, processo, campo")
            colunas = [c[0] for c in cur.description]
            linhas = [dict(zip(colunas, l)) for l in cur.fetchall()]
        for l in linhas:
            l["checagens"] = json.loads(l["checagens"] or "[]")
        return linhas

    def fichas_do(self, processo: str) -> list[dict]:
        return [f for f in self.fichas_todas() if f["processo"] == processo]

    def fichas_apagar(self) -> int:
        with self._trava, self._db:
            return self._db.execute("DELETE FROM fichas").rowcount

    def memoria_somar(self, campo: str, chave: str, certos: int, errados: int) -> None:
        with self._trava, self._db:
            self._db.execute("INSERT OR IGNORE INTO memoria (campo, chave) VALUES (?, ?)", (campo, chave))
            self._db.execute("UPDATE memoria SET certos = MAX(0, certos + ?), errados = MAX(0, errados + ?) "
                             "WHERE campo = ? AND chave = ?", (certos, errados, campo, chave))

    def memoria_lista(self) -> list[tuple[str, str, int, int]]:
        with self._trava:
            return self._db.execute("SELECT campo, chave, certos, errados FROM memoria "
                                    "WHERE certos + errados > 0").fetchall()

    def memoria_apagar(self) -> int:
        with self._trava, self._db:
            return self._db.execute("DELETE FROM memoria").rowcount

    def avaliacoes_de(self, processo: str) -> dict[str, dict]:
        with self._trava:
            linhas = self._db.execute(
                "SELECT campo, veredito, motivo FROM avaliacoes WHERE processo = ?", (processo,)).fetchall()
        return {c: {"veredito": v, "motivo": m} for c, v, m in linhas}

    def avaliacoes(self) -> list[tuple[str, str, str | None, str, str | None]]:
        with self._trava:
            return self._db.execute(
                "SELECT campo, situacao, documento, veredito, motivo FROM avaliacoes").fetchall()

    def expurgar(self, agora: datetime | None = None) -> int:
        limite = ((agora or datetime.now(timezone.utc)) - RETENCAO).isoformat(timespec="seconds")
        with self._trava, self._db:
            return self._db.execute("DELETE FROM processos WHERE criado_em < ?", (limite,)).rowcount
