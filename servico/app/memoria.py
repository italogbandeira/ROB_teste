"""Memória pequena: aprende com os "certo"/"errado" do painel, só com contadores.

Guarda, por campo, quantas vezes uma CARACTERÍSTICA do dado marcado ficou certa ou errada
(tipo do documento de origem, código do tribunal no número do processo, as duas primeiras
palavras do nome do remédio). Nunca guarda valor do processo, nome, número ou texto livre.
Ela só desempata entre candidatos e anota o histórico: o modelo de IA não é alterado e quem
decide continua sendo a pessoa. Com menos de MIN_VOTOS marcações a característica não pesa.
"""
from __future__ import annotations

import re

from . import validadores as v

MIN_VOTOS = 3
NOMES = {
    "numero_processo_judicial": "Nº do processo judicial", "crm": "CRM", "produto.rename": "RENAME (remédio)",
}
_store = None


def usar(armazenamento) -> None:
    global _store
    _store = armazenamento


def campo_base(campo: str) -> str:
    return re.sub(r"^produto\d+\.", "produto.", campo)


def tracos(campo: str, resultado: dict | None) -> list[str]:
    """Características do dado marcado. Só estas campos aprendem; os demais devolvem lista vazia."""
    if not resultado:
        return []
    try:
        if campo == "numero_processo_judicial":
            c = resultado["triagem"]["numero_processo_judicial"]
            d = v.digitos(c.get("valor") or "")
            saida = [f"doc:{c['origem']['documento']}"] if c.get("origem") else []
            return saida + ([f"tr:{d[13:16]}"] if len(d) == 20 else [])
        if campo == "crm":
            c = resultado["farmaceutico"]["crm"]
            return [f"doc:{c['origem']['documento']}"] if c.get("origem") else []
        if m := re.fullmatch(r"produto(\d+)\.rename", campo):
            produto = resultado["farmaceutico"]["produtos"][int(m.group(1)) - 1]["produto"].get("valor") or ""
            return [chave_remedio(produto)] if chave_remedio(produto) else []
    except (KeyError, IndexError, TypeError):
        pass
    return []


def chave_remedio(produto: str) -> str:
    from .rename import _normalizar
    palavras = re.findall(r"[a-z]+", _normalizar(produto))[:2]
    return "prod:" + " ".join(palavras) if palavras else ""


def contagens() -> dict[tuple[str, str], tuple[int, int]]:
    """{(campo, característica): (certos, errados)}"""
    if _store is None:
        return {}
    try:
        return {(c, k): (a, e) for c, k, a, e in _store.memoria_lista()}
    except Exception:  # memória nunca derruba a leitura de um processo
        return {}


def peso(base: dict, campo: str, chave: str) -> float:
    """-1 (sempre errado) a +1 (sempre certo); 0 enquanto há poucas marcações."""
    certos, errados = base.get((campo, chave), (0, 0))
    total = certos + errados
    return (certos - errados) / total if total >= MIN_VOTOS else 0.0


def peso_do_candidato(base: dict, campo: str, chaves: list[str]) -> float:
    pesos = [peso(base, campo, k) for k in chaves]
    return sum(pesos) / len(pesos) if pesos else 0.0


def historico(base: dict, campo: str, chave: str) -> tuple[int, int]:
    return base.get((campo, chave), (0, 0))


def descrever(base: dict) -> list[dict]:
    linhas = []
    for (campo, chave), (certos, errados) in sorted(base.items(), key=lambda x: -(x[1][0] + x[1][1])):
        if chave.startswith("doc:"):
            onde = f"quando vem do documento “{chave[4:]}”"
        elif chave.startswith("tr:"):
            onde = f"quando o número é do tribunal {chave[3]}.{chave[4:]}"
        else:
            onde = f"para o remédio “{chave[5:]}”"
        total = certos + errados
        efeito = ("ainda não pesa (poucas marcações)" if total < MIN_VOTOS else
                  "desconfia e deixa para depois" if certos < errados else
                  "confia mais" if certos > errados else "neutro")
        linhas.append({"campo": NOMES.get(campo, campo), "regra": onde, "certos": certos, "errados": errados, "efeito": efeito})
    return linhas
