"""Conferências determinísticas. Nenhuma delas usa o modelo de IA."""
from __future__ import annotations

import re
from datetime import date, datetime

_SO_DIGITOS = re.compile(r"\D")


def digitos(texto: str) -> str:
    return _SO_DIGITOS.sub("", texto or "")


def cpf_valido(cpf: str) -> bool:
    d = digitos(cpf)
    if len(d) != 11 or d == d[0] * 11:
        return False
    for tam in (9, 10):
        soma = sum(int(d[i]) * (tam + 1 - i) for i in range(tam))
        dv = (soma * 10) % 11 % 10
        if dv != int(d[tam]):
            return False
    return True


def formatar_cpf(cpf: str) -> str:
    d = digitos(cpf)
    return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}" if len(d) == 11 else cpf


def cnpj_valido(cnpj: str) -> bool:
    d = digitos(cnpj)
    if len(d) != 14 or d == d[0] * 14:
        return False
    pesos1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    pesos2 = [6] + pesos1
    for pesos, pos in ((pesos1, 12), (pesos2, 13)):
        resto = sum(int(d[i]) * pesos[i] for i in range(pos)) % 11
        dv = 0 if resto < 2 else 11 - resto
        if dv != int(d[pos]):
            return False
    return True


def cnj_valido(numero: str) -> bool:
    """Número único de processo (Resolução CNJ 65/2008): NNNNNNN-DD.AAAA.J.TR.OOOO."""
    d = digitos(numero)
    if len(d) != 20:
        return False
    n, dv, resto = d[:7], d[7:9], d[9:]
    return 98 - int(n + resto + "00") % 97 == int(dv)


def chave_nfe_valida(chave: str) -> bool:
    d = digitos(chave)
    if len(d) != 44:
        return False
    pesos = [2, 3, 4, 5, 6, 7, 8, 9]
    soma = sum(int(c) * pesos[i % 8] for i, c in enumerate(reversed(d[:43])))
    resto = soma % 11
    dv = 0 if resto < 2 else 11 - resto
    return dv == int(d[43])


_RE_SEI = re.compile(r"^\d{10}\.\d{6}/\d{4}-\d{2}$")
_RE_CID = re.compile(r"^[A-Z]\d{2}(\.\d)?$")


def numero_sei_valido(numero: str) -> bool:
    return bool(_RE_SEI.match((numero or "").strip()))


def cid_valido(cid: str) -> bool:
    return bool(_RE_CID.match((cid or "").strip().upper()))


def ler_data(texto: str) -> date | None:
    try:
        return datetime.strptime((texto or "").strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


def data_valida(texto: str, hoje: date | None = None) -> bool:
    d = ler_data(texto)
    if d is None:
        return False
    hoje = hoje or date.today()
    return date(2000, 1, 1) <= d <= hoje


def ler_valor(texto: str | float | int | None) -> float | None:
    """Converte 'R$ 1.234,56' ou '1234.56' em float."""
    if texto is None:
        return None
    if isinstance(texto, (int, float)):
        return float(texto)
    t = texto.replace("R$", "").replace(" ", "").strip()
    if not t:
        return None
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def formatar_valor(v: float) -> str:
    inteiro, centavos = f"{v:,.2f}".split(".")
    return f"R$ {inteiro.replace(',', '.')},{centavos}"
