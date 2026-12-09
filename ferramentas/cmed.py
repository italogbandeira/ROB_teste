"""Reduz a lista de preços CMED/Anvisa (dados públicos) a "nome comercial -> princípio ativo".

Uso:  python ferramentas/cmed.py TA_PRECO_MEDICAMENTO.csv [saida.csv]

Baixe em https://dados.anvisa.gov.br/dados/TA_PRECO_MEDICAMENTO.csv. Só ficam produto e
substância (preços não são usados). Edição da lista: veja a data do arquivo baixado.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

SAIDA = Path(__file__).resolve().parent.parent / "servico" / "app" / "dados" / "medicamentos.csv"


def main(origem: Path, saida: Path) -> None:
    pares: set[tuple[str, str]] = set()
    with origem.open(encoding="utf-8-sig", newline="") as f:
        for linha in csv.DictReader(f, delimiter=";"):
            produto, substancia = linha["PRODUTO"].strip(), linha["SUBSTÂNCIA"].strip()
            if produto and substancia:
                pares.add((produto.upper(), substancia.upper()))
    with saida.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["produto", "substancia"])
        w.writerows(sorted(pares))
    print(f"{len(pares)} pares produto/substância em {saida}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else SAIDA)
