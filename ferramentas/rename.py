"""Transforma o PDF oficial da RENAME numa planilha (dados públicos do Ministério da Saúde).

Uso:  python ferramentas/rename.py caminho/da/rename.pdf [saida.csv]

Lê o Apêndice A (lista por código ATC) e, do Anexo III, o grupo de financiamento do Componente
Especializado. No fim confere se cada código ATC escrito nas páginas virou uma linha.
"""
from __future__ import annotations

import csv
import re
import sys
from collections import Counter
from pathlib import Path

import pymupdf as fitz

RE_CODIGO = re.compile(r"[A-Z]\d{2}(?:[A-Z]{1,2}(?:\d{2})?)?\*?")
COLUNAS = ["denominacao", "concentracao", "forma", "componente", "atc", "grupo_especializado", "pagina"]
RE_ATC = re.compile(r"^[A-Z]\d{2}(?:[A-Z]{1,2}(?:\d{2})?)?\*?$")
SAIDA = Path(__file__).resolve().parent.parent / "servico" / "app" / "dados" / "rename.csv"


# Erros que estão impressos na própria publicação (conferidos na página). Cada troca é exata e
# visível aqui, para quem quiser comparar com o original. Rever a cada edição nova.
ERROS_DA_PUBLICACAO = {
    "terrifcus": "terrificus",
    "imonoglobulinas": "imunoglobulinas",
    "alfa-alglicosidade": "alfa-alglicosidase",
    "monidratado": "monoidratado",
    "liófilizado": "liofilizado",
    "butolínica": "botulínica",
    "toxinabotulínica": "toxina botulínica",
    "sofosbovir": "sofosbuvir",
}


def expoentes(pagina: "fitz.Page", celula, texto: str) -> str:
    """Número sobrescrito (10¹³) sai colado como 1013: marca com ^."""
    for bloco in pagina.get_text("dict", clip=celula)["blocks"]:
        for linha in bloco.get("lines", []):
            antes = ""
            for trecho in linha["spans"]:
                if trecho["flags"] & fitz.TEXT_FONT_SUPERSCRIPT and trecho["text"].strip().isdigit() and antes.endswith("10"):
                    expoente = trecho["text"].strip()
                    texto = texto.replace(f"10{expoente}", f"10^{expoente}")
                antes = (antes + trecho["text"]).rstrip()
    return texto


def limpar(texto: str) -> str:
    # o hífen invisível marca palavra partida no fim da linha: junta sem espaço
    texto = re.sub("\u00ad\\s*", "", texto.replace("\u200b", ""))
    texto = re.sub(r"(\w)-\n(\w)", r"\1-\2", texto)
    texto = " ".join(texto.split()).replace("/ ", "/")  # "mg/ mL" é só quebra de linha
    for errado, certo in ERROS_DA_PUBLICACAO.items():
        texto = texto.replace(errado, certo)
    return texto


def paginas_entre(doc, inicio: str, fim: str) -> list[int]:
    """Índices das páginas desde o título `inicio` até antes do título `fim` (ignora o sumário)."""
    def achar(titulo: str, a_partir: int) -> int:
        for i in range(a_partir, doc.page_count):
            if re.search(rf"^\s*{titulo}", doc[i].get_text(), re.M):
                return i
        raise SystemExit(f"Não achei a seção {titulo!r}: o PDF mudou de formato?")

    comeco = achar(inicio, 20)
    return list(range(comeco, achar(fim, comeco + 1)))


def linhas_das_tabelas(doc, paginas: list[int]):
    """(página, [células]) de cada linha; a denominação mesclada vale para as linhas de baixo."""
    nome = ""
    for i in paginas:
        pagina = doc[i]
        for tabela in pagina.find_tables().tables:
            for linha in tabela.rows:
                celulas = [expoentes(pagina, c, limpar(pagina.get_text("text", clip=c))) if c else "" for c in linha.cells]
                if len(celulas) < 5 or "Denomina" in celulas[0] or not any(celulas[1:]):
                    continue
                nome = celulas[0] or nome
                yield i + 1, [nome, *celulas[1:]]


def extrair(caminho: Path) -> tuple[list[dict], list[str]]:
    doc = fitz.open(caminho)
    apendice = paginas_entre(doc, "APÊNDICE A\\s*\\n\\s*RENAME POR", "APÊNDICE B\\s*\\n\\s*RENAME POR")
    anexo3 = paginas_entre(doc, "ANEXO III", "ANEXO IV")

    grupos = {}
    for _p, c in linhas_das_tabelas(doc, anexo3):
        if re.fullmatch(r"(1A|1B|2|3)\d?", c[3]):
            grupos[(c[0].rstrip("*¹²³ ").lower(), c[1].lower(), c[2].lower())] = c[3]

    itens = []
    for pagina, c in linhas_das_tabelas(doc, apendice):
        nome, concentracao, forma, componente, atc = c[:5]
        # há remédio com dois códigos ("X;Y" ou "X e Y") e insumo sem código ("NC")
        atc = ";".join(RE_CODIGO.findall(atc)) or atc
        nome = nome.rstrip("*¹²³ ")  # marca de nota de rodapé
        componente = componente.replace(" E ", " e ")
        itens.append({"denominacao": nome, "concentracao": concentracao, "forma": forma,
                      "componente": componente, "atc": atc,
                      "grupo_especializado": grupos.get((nome.lower(), concentracao.lower(), forma.lower()), ""),
                      "pagina": pagina})

    # conferência: todo código ATC solto no texto das páginas precisa estar numa linha
    escritos = Counter(x.strip() for i in apendice for x in doc[i].get_text().splitlines() if RE_ATC.match(x.strip()))
    lidos = Counter(c for x in itens for c in x["atc"].split(";"))
    problemas = [f"código {k}: {n} no texto, {lidos[k]} na planilha" for k, n in escritos.items() if lidos[k] < n]
    problemas += [f"pág. {x['pagina']}: linha incompleta ({x['denominacao']!r}, ATC {x['atc']!r})"
                  for x in itens if not x["denominacao"] or not all(RE_ATC.match(c) or c == "NC" for c in x["atc"].split(";"))]
    return itens, problemas


def principal() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    saida = Path(sys.argv[2]) if len(sys.argv) > 2 else SAIDA
    itens, problemas = extrair(Path(sys.argv[1]))
    saida.parent.mkdir(parents=True, exist_ok=True)
    with saida.open("w", encoding="utf-8-sig", newline="") as f:  # BOM: o Excel abre com os acentos certos
        escritor = csv.DictWriter(f, COLUNAS, delimiter=";")
        escritor.writeheader()
        escritor.writerows(itens)
    print(f"{len(itens)} linhas, {len({x['denominacao'].lower() for x in itens})} medicamentos -> {saida}")
    print("componentes:", dict(Counter(x["componente"] for x in itens).most_common()))
    print("com grupo do Especializado:", sum(bool(x["grupo_especializado"]) for x in itens))
    print(f"problemas: {len(problemas)}")
    for p in problemas[:25]:
        print("  -", p)


if __name__ == "__main__":
    principal()
