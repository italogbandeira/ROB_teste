"""Roda o agente com o Ollama de verdade no processo fictício e compara com o gabarito.

Uso (na pasta servico, com o venv ativo):
    python ../ficticios/avaliar.py                  # digital e escaneado
    python ../ficticios/avaliar.py --so-escaneado

Mostra campo a campo o que o agente acertou, o tempo gasto e a situação de cada campo.
"""
from __future__ import annotations

import argparse
import io
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "servico"))
sys.path.insert(0, str(RAIZ / "ficticios"))

import gerar  # noqa: E402
from app.llm import Ollama  # noqa: E402
from app.main import processar_pdf  # noqa: E402


def comparar(r: dict, caso: gerar.Caso) -> list[tuple[str, str, str | None, str]]:
    t, f = r["triagem"], r["farmaceutico"]
    esperado = {
        "CPF do autor": (caso.cpf_autor, t["cpf_autor"]),
        "Nome do autor": (caso.nome_autor, t["nome_autor"]),
        "Nº SEI": (caso.numero_sei, t["numero_sei"]),
        "Nº processo judicial": (caso.numero_processo_judicial, t["numero_processo_judicial"]),
        "Requerido": (caso.requerido, t["requerido"]),
        "Data envio PGE": (caso.data_oficio_pge, t["data_envio_sei_pge"]),
        "CID": (caso.cid, f["cid"]),
        "CRM": (f"{caso.medico} - {caso.crm}", f["crm"]),
    }
    linhas = [(nome, esp, campo["valor"], campo["situacao"]) for nome, (esp, campo) in esperado.items()]
    for i, item in enumerate(caso.itens):
        p = f["produtos"][i] if i < len(f["produtos"]) else None
        def g(k):
            return (p[k]["valor"], p[k]["situacao"]) if p else (None, "vazio")
        linhas.append((f"Item {i+1} produto", item.produto, *g("produto")))
        linhas.append((f"Item {i+1} quantidade", str(item.quantidade), *g("quantidade")))
        linhas.append((f"Item {i+1} valor", gerar.brl(item.total), *g("valor")))
        linhas.append((f"Item {i+1} data custeio", caso.data_nf, *g("data_custeio")))
    total = gerar.brl(sum(i.total for i in caso.itens))
    soma = r["valores"]["soma_valor_despendido"]
    linhas.append(("Soma valor despendido", total, soma["valor"], soma["situacao"]))
    return linhas


def rodar(nome: str, pdf: bytes, caso: gerar.Caso, modelo: Ollama) -> int:
    inicio = time.perf_counter()
    r = processar_pdf(pdf, modelo)
    seg = time.perf_counter() - inicio
    linhas = comparar(r, caso)
    acertos = sum(1 for _n, esp, obt, _s in linhas if obt is not None and obt.upper() == esp.upper())
    print(f"\n=== {nome}: {acertos}/{len(linhas)} campos corretos em {seg:.0f} s ===")
    for n, esp, obt, sit in linhas:
        marca = "OK  " if obt is not None and obt.upper() == esp.upper() else "ERRO"
        print(f"  {marca} {n:<24} {sit:<10} obtido={obt!r}" + ("" if marca == "OK  " else f"  esperado={esp!r}"))
    for a in r["avisos"]:
        print(f"  aviso: {a}")
    return len(linhas) - acertos


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--so-escaneado", action="store_true")
    args = ap.parse_args()

    modelo = Ollama()
    if not modelo.disponivel():
        sys.exit("Ollama não está rodando em 127.0.0.1:11434")
    print(f"Modelo: {modelo.modelo}")

    caso = gerar.caso_ficticio()
    buf = io.BytesIO()
    gerar.desenhar(caso, buf)
    digital = buf.getvalue()

    erros = 0
    if not args.so_escaneado:
        erros += rodar("PDF digital", digital, caso, modelo)
    erros += rodar("PDF escaneado (OCR)", gerar.escanear(digital), caso, modelo)
    sys.exit(1 if erros else 0)


if __name__ == "__main__":
    main()
