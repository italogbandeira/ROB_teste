"""Resumo de uma planilha de processos: quantos por ano e totais de valor despendido e solicitado.

Lê .xlsx ou .csv só na memória (nada é gravado). As colunas são achadas pelo nome do cabeçalho,
e quem usa pode trocar a escolha quando houver mais de uma parecida.
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

CABECALHO_ATE_LINHA = 30   # o cabeçalho pode ter título e linhas em branco acima
ANO_MIN, ANO_MAX = 1990, 2100


class ErroPlanilha(ValueError):
    pass


def _norm(texto: object) -> str:
    sem_acento = unicodedata.normalize("NFKD", str(texto or "").lower()).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", sem_acento).split())


# ---------- leitura ----------

def _linhas_xlsx(conteudo: bytes) -> list[list]:
    from openpyxl import load_workbook
    try:
        livro = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True)
    except Exception as e:  # arquivo corrompido, senha, formato antigo .xls...
        raise ErroPlanilha("Não consegui abrir o arquivo. Use .xlsx ou .csv (um .xls antigo precisa ser salvo como .xlsx)") from e
    folha = livro.active
    return [list(l) for l in folha.iter_rows(values_only=True)]


def _linhas_csv(conteudo: bytes) -> list[list]:
    for codificacao in ("utf-8-sig", "cp1252"):
        try:
            texto = conteudo.decode(codificacao)
            break
        except UnicodeDecodeError:
            continue
    amostra = texto[:5000]
    delimitador = max(";,\t|", key=amostra.count)
    return [list(l) for l in csv.reader(io.StringIO(texto), delimiter=delimitador)]


def ler_linhas(conteudo: bytes, nome: str = "") -> list[list]:
    if conteudo[:2] == b"PK":
        return _linhas_xlsx(conteudo)
    if conteudo[:4] == b"\xd0\xcf\x11\xe0":
        raise ErroPlanilha(".xls antigo não é lido: salve como .xlsx no Excel")
    if nome.lower().endswith(".xlsx"):
        raise ErroPlanilha("O arquivo não parece ser um .xlsx válido")
    return _linhas_csv(conteudo)


# ---------- conversões ----------

def _valor(x: object) -> Decimal | None:
    """Número ou texto em reais ('R$ 1.234,56', '1234.5', '1.234,56') -> Decimal."""
    if x is None or isinstance(x, bool):
        return None
    if isinstance(x, (int, float, Decimal)):
        return Decimal(str(x))
    t = re.sub(r"[^\d,.\-]", "", str(x))
    if not re.search(r"\d", t):
        return None
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif t.count(".") > 1 or re.search(r"\.\d{3}$", t):
        t = t.replace(".", "")  # 1.234 ou 1.234.567: milhar
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def _ano(x: object) -> int | None:
    if isinstance(x, (datetime, date)):
        return x.year
    if x is None:
        return None
    t = str(x).strip()
    m = re.search(r"\b(\d{4})-\d{2}-\d{2}\b", t) or re.search(r"\d{1,2}[/.-]\d{1,2}[/.-](\d{4})\b", t) \
        or re.search(r"^(\d{4})$", t) or re.search(r"\d{1,2}[/.-](\d{4})\b", t)
    if not m:
        return None
    ano = int(m.group(1))
    return ano if ANO_MIN <= ano <= ANO_MAX else None


# ---------- escolha das colunas ----------

def _cabecalho(linhas: list[list]) -> int:
    """Índice da linha do cabeçalho: a primeira com vários textos que se parecem com nome de coluna."""
    melhor, nota_melhor = 0, -1
    for i, l in enumerate(linhas[:CABECALHO_ATE_LINHA]):
        textos = [c for c in l if isinstance(c, str) and c.strip()]
        nota = len(textos) + 5 * sum(bool(re.search(r"despend|solicit|data|ano|valor|process", _norm(c))) for c in textos)
        if nota > nota_melhor:
            melhor, nota_melhor = i, nota
    return melhor


def _sugerir(nomes: list[str]) -> dict[str, int | None]:
    def achar(*padroes: str) -> int | None:
        for p in padroes:
            for i, n in enumerate(nomes):
                if re.search(p, _norm(n)):
                    return i
        return None
    return {
        "data": achar(r"envio.*sei|sei.*envio|data.*envio|envio.*pge|envio", r"ajuiz|distribu", r"\bdata\b.*(process|entrada|abertura|cadastro|inicio)", r"\bdata\b", r"\bano\b"),
        "despendido": achar(r"despend"),
        "solicitado": achar(r"solicit.*(ms|ministerio|uniao|federal)", r"(ms|ministerio).*solicit", r"solicit"),
        "processo": achar(r"n.*sei|sei", r"\bprocesso\b", r"\bnumero\b"),
    }


def _indice(pedido: str | None, nomes: list[str], sugerido: int | None) -> int | None:
    if pedido in (None, ""):
        return sugerido
    if pedido == "-":
        return None
    if pedido.isdigit() and int(pedido) < len(nomes):
        return int(pedido)
    raise ErroPlanilha("Coluna escolhida não existe na planilha")


# ---------- resumo ----------

def _vazio(x: object) -> bool:
    return x is None or (isinstance(x, str) and not x.strip())


def _tem_total(linha: list) -> bool:
    return any(isinstance(c, str) and _norm(c) in {"total", "totais", "total geral", "soma"} for c in linha[:3])


def resumir(linhas: list[list], data: str | None = None, despendido: str | None = None,
            solicitado: str | None = None, ano_filtro: int | None = None) -> dict:
    if not linhas:
        raise ErroPlanilha("A planilha está vazia")
    topo = _cabecalho(linhas)
    largura = max(len(l) for l in linhas[topo:topo + 200])
    nomes = [str(c).strip() if c not in (None, "") else f"Coluna {i + 1}" for i, c in enumerate(linhas[topo])]
    nomes += [f"Coluna {i + 1}" for i in range(len(nomes), largura)]
    sug = _sugerir(nomes)
    i_data, i_des, i_sol = (_indice(data, nomes, sug["data"]), _indice(despendido, nomes, sug["despendido"]),
                            _indice(solicitado, nomes, sug["solicitado"]))
    i_proc = sug["processo"]

    def pega(linha: list, i: int | None):
        return linha[i] if i is not None and i < len(linha) else None

    anos: dict[str, dict] = defaultdict(lambda: {"processos": 0, "despendido": Decimal(0), "solicitado": Decimal(0)})
    total = {"processos": 0, "despendido": Decimal(0), "solicitado": Decimal(0)}
    sem_data = sem_valor_des = sem_valor_sol = 0
    numeros: list[str] = []
    disponiveis: set[int] = set()
    fora_do_ano = sem_data_fora = 0
    for linha in linhas[topo + 1:]:
        if _tem_total(linha):
            continue  # linha de total da própria planilha
        chaves = [pega(linha, i) for i in (i_proc, i_data, i_des, i_sol)]
        if all(_vazio(c) for c in chaves):
            continue  # linha em branco (ou só com anotação solta): não é processo
        ano = _ano(pega(linha, i_data))
        if ano:
            disponiveis.add(ano)
        if ano_filtro and ano != ano_filtro:
            fora_do_ano += 1
            sem_data_fora += ano is None
            continue
        des, sol = _valor(pega(linha, i_des)), _valor(pega(linha, i_sol))
        chave = str(ano) if ano else "Sem data"
        sem_data += ano is None
        sem_valor_des += i_des is not None and des is None
        sem_valor_sol += i_sol is not None and sol is None
        for destino in (anos[chave], total):
            destino["processos"] += 1
            destino["despendido"] += des or 0
            destino["solicitado"] += sol or 0
        if i_proc is not None and not _vazio(n := pega(linha, i_proc)):
            numeros.append(str(n).strip())

    if total["processos"] == 0 and not fora_do_ano:
        raise ErroPlanilha("Não achei linhas de dados abaixo do cabeçalho")
    avisos = []
    if i_data is None:
        avisos.append("Não achei coluna de data/ano: escolha uma abaixo para contar por ano")
    if i_des is None:
        avisos.append("Não achei a coluna de valor despendido: escolha uma abaixo")
    if i_sol is None:
        avisos.append("Não achei a coluna de valor solicitado ao MS: escolha uma abaixo")
    if ano_filtro:
        if total["processos"] == 0:
            avisos.append(f"Nenhum processo com data em {ano_filtro}. Anos que existem na planilha: "
                          + (", ".join(map(str, sorted(disponiveis))) or "nenhum"))
        if sem_data_fora:
            avisos.append(f"{sem_data_fora} linha(s) sem data válida ficaram de fora porque o filtro é {ano_filtro}")
    if sem_data and i_data is not None and not ano_filtro:
        avisos.append(f"{sem_data} linha(s) sem data válida ficaram em 'Sem data'")
    if sem_valor_des:
        avisos.append(f"{sem_valor_des} linha(s) sem valor despendido legível (contadas como zero)")
    if sem_valor_sol:
        avisos.append(f"{sem_valor_sol} linha(s) sem valor solicitado legível (contadas como zero)")
    repetidos = len(numeros) - len(set(numeros))
    if repetidos > 0:
        avisos.append(f"{repetidos} linha(s) repetem número de processo: confira se são o mesmo processo em duplicidade")

    def fora(d: dict) -> dict:
        return {"processos": d["processos"], "despendido": f"{d['despendido']:.2f}", "solicitado": f"{d['solicitado']:.2f}"}

    return {
        "colunas": nomes,
        "usadas": {"data": i_data, "despendido": i_des, "solicitado": i_sol},
        "anos": [{"ano": a, **fora(anos[a])} for a in sorted(anos, key=lambda x: (x == "Sem data", x))],
        "total": fora(total),
        "ano": ano_filtro,
        "anos_disponiveis": sorted(disponiveis),
        "avisos": avisos,
    }


def analisar(conteudo: bytes, nome: str = "", **colunas) -> dict:
    return resumir(ler_linhas(conteudo, nome), **colunas)
