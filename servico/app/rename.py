"""Consulta o nome do produto na planilha da RENAME (busca direta, sem IA).

A planilha vem de ferramentas/rename.py. Duas cautelas que valem em todo uso:
não estar na lista NÃO quer dizer "não incorporado" (muito oncológico fica de fora),
e nome comercial não é encontrado, porque a lista usa o princípio ativo.
"""
from __future__ import annotations

import csv
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from . import medicamentos
from .modelos import Campo, Situacao

PLANILHA = Path(__file__).parent / "dados" / "rename.csv"
EDICAO = "RENAME 2024"
# sozinhos não identificam um remédio ("cloreto de sódio" não pode virar "sódio")
IONS = {"sodio", "potassio", "calcio", "magnesio", "zinco", "ferro", "aluminio", "amonio", "litio"}
RE_SAL = re.compile(r"^[a-z]+(?:ato|eto) (?:[a-z]+ico )?de (.+)$")
RE_ADJETIVO = re.compile(r"\s+(?:sodic[ao]|potassic[ao]|calcic[ao]|dissodic[ao]|monoidratad[ao]|di-?hidratad[ao])\b")
RE_DOSE = re.compile(r"(\d+(?:[.,]\d+)*)\s*(mcg|mg|g|ui|%)")


def _normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9%.,+/-]+", " ", sem_acento).split())


def _chave(parte: str) -> str:
    """O princípio ativo sem o sal, como costuma vir na nota; sem espaços."""
    nome = RE_ADJETIVO.sub("", parte).strip()
    m = RE_SAL.match(nome)
    if m and m.group(1) not in IONS and len(m.group(1)) >= 5:
        nome = m.group(1)
    return nome.replace(" ", "")


@lru_cache(maxsize=1)
def _indice() -> list[tuple[list[str], list[dict]]]:
    """[(chaves de cada princípio ativo, linhas da planilha)]; insumos ficam de fora."""
    por_nome: dict[str, list[dict]] = {}
    with PLANILHA.open(encoding="utf-8-sig", newline="") as f:
        for linha in csv.DictReader(f, delimiter=";"):
            if not linha["componente"].startswith("Insumos"):
                por_nome.setdefault(linha["denominacao"], []).append(linha)
    indice = []
    for nome, linhas in por_nome.items():
        chaves = [_chave(p.split("(")[0]) for p in _normalizar(nome.split("(")[0]).split(" + ")]
        if all(len(c) >= 4 for c in chaves):
            indice.append((chaves, linhas))
    return indice


def _trechos(nome: str) -> set[str]:
    """Todas as sequências de palavras do nome, coladas (a planilha tem palavra partida ao meio)."""
    palavras = re.findall(r"[a-z]+", nome)
    return {"".join(palavras[i:j]) for i in range(len(palavras)) for j in range(i + 1, min(i + 6, len(palavras)) + 1)}


def _dose(texto: str) -> tuple[str, str] | None:
    m = RE_DOSE.search(_normalizar(texto))
    return (m.group(1).replace(".", "").replace(",", "."), m.group(2)) if m else None


def categoria_do_atc(codigo: str) -> str:
    """L01 e L02: antineoplásicos e terapia endócrina; S01: oftalmológicos."""
    if codigo.startswith(("L01", "L02")):
        return "oncológico"
    return "oftalmológico" if codigo.startswith("S01") else "outro"


def _juntar(linhas: list[dict], coluna: str, separador: str = " / ") -> str:
    return separador.join(dict.fromkeys(x[coluna] for x in linhas if x[coluna]))


def consultar(produto: str | None) -> tuple[Campo, str | None]:
    """(o que mostrar no painel, categoria pelo ATC quando não há dúvida).
    Nome comercial vira princípio ativo pela lista CMED/Anvisa antes de procurar na RENAME."""
    if not produto:
        return Campo(), None
    campo, categoria = _buscar(produto, produto)
    if campo.valor and campo.valor.startswith("Não encontrado") and (ativo := medicamentos.principio_ativo(produto)):
        marca, substancia = ativo
        campo, categoria = _buscar(substancia, produto)
        origem = f"{marca} é nome comercial de {substancia} ({medicamentos.EDICAO}). "
        if campo.valor.startswith("Não encontrado"):
            campo = Campo(valor=f"Princípio ativo {substancia}: não encontrado na {EDICAO}", situacao=Situacao.REVISAR,
                          motivo=origem + "Estar fora da lista NÃO quer dizer que não é incorporado")
        else:
            campo.motivo = origem + (campo.motivo or "")
    return campo, categoria


def _buscar(nome: str, produto: str) -> tuple[Campo, str | None]:
    """Procura `nome` na planilha; a dose é lida de `produto`."""
    trechos = _trechos(_normalizar(nome))
    achados = [(sum(map(len, chaves)), linhas) for chaves, linhas in _indice() if all(c in trechos for c in chaves)]
    if not achados:
        return Campo(valor=f"Não encontrado na {EDICAO}", situacao=Situacao.REVISAR,
                     motivo="Pode ser nome comercial ou estar fora da lista. Isso NÃO quer dizer que não é incorporado"), None
    linhas = max(achados, key=lambda x: x[0])[1]
    dose, alerta = _dose(produto), ""
    if dose:
        mesma = [x for x in linhas if _dose(x["concentracao"]) == dose]
        if mesma:
            linhas = mesma
        else:
            alerta = "ATENÇÃO: a concentração do documento não está entre as listadas. "

    grupo = _juntar(linhas, "grupo_especializado")
    codigos = [c for x in linhas for c in x["atc"].split(";") if c != "NC"]
    valor = " · ".join(filter(None, [
        f"{linhas[0]['denominacao']}: {_juntar(linhas, 'componente')}",
        f"grupo {grupo}" if grupo else "",
        f"ATC {', '.join(dict.fromkeys(codigos))}" if codigos else "",
    ]))
    motivo = (f"{alerta}Concentrações listadas: {_juntar(linhas, 'concentracao', '; ')}. "
              f"{EDICAO}, pág. {linhas[0]['pagina']} do PDF oficial. Confira a apresentação e o uso")
    categorias = {categoria_do_atc(c) for c in codigos}
    return (Campo(valor=valor, situacao=Situacao.REVISAR, motivo=motivo),
            categorias.pop() if len(categorias) == 1 else None)
