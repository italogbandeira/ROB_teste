"""Transforma a CID-10 do DATASUS (CID10CSV.zip, dados públicos) numa planilha única.

Uso:  python ferramentas/cid10.py pasta/com/os/CSV [saida.csv]

Baixe em http://www2.datasus.gov.br/cid10/V2008/downloads/CID10CSV.zip e extraia.
Usa CID-10-CATEGORIAS.CSV (A00) e CID-10-SUBCATEGORIAS.CSV (A00.0); arquivos em latin-1, ";".
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

SAIDA = Path(__file__).resolve().parent.parent / "servico" / "app" / "dados" / "cid10.csv"


def _ler(arquivo: Path, coluna: str):
    with arquivo.open(encoding="latin-1", newline="") as f:
        for linha in csv.DictReader(f, delimiter=";"):
            codigo = linha[coluna].strip()
            if codigo:
                yield codigo, linha["DESCRICAO"].strip()


def main(pasta: Path, saida: Path) -> None:
    linhas = [(c, d) for c, d in _ler(pasta / "CID-10-CATEGORIAS.CSV", "CAT")]
    linhas += [(f"{c[:3]}.{c[3:]}", d) for c, d in _ler(pasta / "CID-10-SUBCATEGORIAS.CSV", "SUBCAT")]
    with saida.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["codigo", "descricao"])
        w.writerows(sorted(linhas))
    print(f"{len(linhas)} códigos em {saida}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else SAIDA)
