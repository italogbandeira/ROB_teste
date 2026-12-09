"""Resumo de planilha por ano (dados inventados)."""
import io
from datetime import datetime

import pytest
from openpyxl import Workbook

from app import planilha

CAB = ["Nº SEI", "Data de ajuizamento", "Valor despendido", "Valor solicitado ao MS", "Autor"]


def xlsx(linhas, topo=()):
    wb = Workbook()
    ws = wb.active
    for l in [*topo, *linhas]:
        ws.append(l)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_conta_por_ano_e_soma():
    dados = xlsx([
        CAB,
        ["1", datetime(2021, 3, 1), 1000.5, 500.25, "A"],
        ["2", datetime(2021, 7, 9), "R$ 1.000,00", "R$ 100,00", "B"],
        ["3", "15/01/2022", 200, 100, "C"],
        ["4", None, 50, 25, "D"],
        ["Total", None, 9999, 9999, None],
    ], topo=[["Relatório de ressarcimentos"], []])
    r = planilha.analisar(dados, "x.xlsx")
    por_ano = {a["ano"]: a for a in r["anos"]}
    assert por_ano["2021"]["processos"] == 2 and por_ano["2021"]["despendido"] == "2000.50"
    assert por_ano["2022"]["processos"] == 1 and por_ano["Sem data"]["processos"] == 1
    assert r["total"] == {"processos": 4, "despendido": "2250.50", "solicitado": "725.25"}
    assert r["anos"][-1]["ano"] == "Sem data" and any("sem data" in a for a in r["avisos"])


def test_csv_ponto_e_virgula_e_escolha_de_coluna():
    csv = "Processo;Ano;Despendido (R$);Solicitado MS\n1;2020;1.234,56;1.000,00\n2;2020;10,00;5,00\n".encode("cp1252")
    r = planilha.analisar(csv, "x.csv")
    assert r["anos"][0]["ano"] == "2020" and r["total"]["despendido"] == "1244.56"
    r = planilha.analisar(csv, "x.csv", despendido="3")  # troca despendido por "Solicitado MS"
    assert r["total"]["despendido"] == "1005.00"


def test_avisa_coluna_que_falta_e_repetido():
    r = planilha.analisar(b"Processo;Valor\n1;10\n1;20\n", "x.csv")
    assert any("data/ano" in a for a in r["avisos"]) and any("repetem" in a for a in r["avisos"])


def test_erros():
    with pytest.raises(planilha.ErroPlanilha):
        planilha.analisar(b"", "x.csv")
    with pytest.raises(planilha.ErroPlanilha):
        planilha.analisar(b"\xd0\xcf\x11\xe0abc", "x.xls")
    with pytest.raises(planilha.ErroPlanilha):
        planilha.analisar(b"A;B\n1;2\n", "x.csv", data="9")


def test_endpoint(tmp_path):
    from fastapi.testclient import TestClient
    from app.armazenamento import Armazenamento
    from app.main import criar_app
    ext = {"origin": "chrome-extension://abcdefghijklmnop"}
    c = TestClient(criar_app(Armazenamento(tmp_path / "t.db"), modelo=None))
    csv = "Processo;Data;Despendido;Solicitado MS\n1;01/02/2021;10,00;5,00\n".encode()
    r = c.post("/planilha", files={"arquivo": ("p.csv", csv)}, headers=ext)
    assert r.status_code == 200 and r.json()["total"]["processos"] == 1
    assert c.post("/planilha", files={"arquivo": ("p.csv", csv)}, headers={"origin": "https://x.com"}).status_code == 403
    assert c.post("/planilha", files={"arquivo": ("p.csv", b"")}, headers=ext).status_code == 422


def test_usa_data_de_envio_do_sei_e_nao_conta_linha_vazia():
    cab = ["Nº SEI", "Data de ajuizamento", "Data de envio do SEI (PGE)", "Valor despendido", "Valor solicitado ao MS", "Obs"]
    dados = xlsx([
        cab,
        ["1", datetime(2019, 1, 1), datetime(2021, 5, 1), 10, 5, ""],
        ["2", datetime(2019, 1, 1), datetime(2022, 5, 1), 10, 5, ""],
        [None, None, None, None, None, None],
        ["   ", None, "  ", None, None, "só uma anotação solta"],
        [None, None, None, None, None, "x"],
    ])
    r = planilha.analisar(dados, "x.xlsx")
    assert [a["ano"] for a in r["anos"]] == ["2021", "2022"]
    assert r["total"]["processos"] == 2 and r["usadas"]["data"] == 2


def test_filtra_so_um_ano():
    csv = ("Processo;Data de envio do SEI;Despendido;Solicitado MS\n"
           "1;01/02/2025;10,00;5,00\n2;03/04/2025;20,00;8,00\n3;05/06/2024;99,00;99,00\n4;;7,00;7,00\n").encode()
    r = planilha.analisar(csv, "x.csv", ano_filtro=2025)
    assert r["total"] == {"processos": 2, "despendido": "30.00", "solicitado": "13.00"}
    assert [a["ano"] for a in r["anos"]] == ["2025"] and r["anos_disponiveis"] == [2024, 2025]
    assert any("sem data" in a for a in r["avisos"])
    vazio = planilha.analisar(csv, "x.csv", ano_filtro=2030)
    assert vazio["total"]["processos"] == 0 and any("Nenhum processo" in a for a in vazio["avisos"])
