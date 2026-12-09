"""Planilha de saída e conclusão automática (dados fictícios, sempre em pasta temporária)."""
import uuid

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app import autoconferencia, ficha, planilha_saida
from app.armazenamento import Armazenamento
from app.main import criar_app
from app.modelos import Campo, Farmaceutico, Origem, Produto, Resultado, Situacao, Triagem, Valores

EXT = {"origin": "chrome-extension://abcdefghijklmnop"}


def campo(valor, sit=Situacao.CONFERIDO, doc="laudo", pagina=2):
    return Campo(valor=valor, situacao=sit, origem=Origem(documento=doc, pagina=pagina))


def resultado(numero="3500000001.000001/2024-11", nome="MARIA TESTE"):
    return Resultado(
        numero_sei=numero, documentos=[],
        triagem=Triagem(cpf_autor=campo("111.444.777-35"), nome_autor=campo(nome, Situacao.REVISAR),
                        numero_processo_judicial=campo("0814846-70.2022.4.05.8300")),
        farmaceutico=Farmaceutico(cid=campo("J44"), crm=campo("=HYPERLINK(1) - 123"),
                                  produtos=[Produto(produto=campo("Losartana 50 mg"), valor=campo("R$ 10,00", Situacao.REVISAR))]),
        valores=Valores(soma_valor_despendido=campo("R$ 10,00")))


def test_cria_e_acrescenta(tmp_path):
    pasta = tmp_path / "dados"
    planilha_saida.acrescentar(resultado().model_dump(mode="json"), pasta)
    planilha_saida.acrescentar(resultado("3500000002.000001/2024-11", "JOAO TESTE").model_dump(mode="json"), pasta)
    wb = load_workbook(pasta / "processos.xlsx")
    ws = wb["Processos"]
    assert ws.max_row == 3 and ws["A2"].value.startswith("3500000001") and ws["D3"].value == "JOAO TESTE"
    assert ws["D2"].fill.start_color.rgb.endswith("FFF2CC")             # revisar em amarelo
    assert "Nome do autor" in ws["L2"].value and "laudo pág. 2" in ws["M2"].value
    assert ws["I2"].value.startswith("'=")                              # nunca vira fórmula
    assert wb["Produtos"].max_row == 3 and wb["Produtos"]["C2"].value == "Losartana 50 mg"


def test_arquivo_aberto_no_excel_nao_perde_dados(tmp_path, monkeypatch):
    pasta = tmp_path / "dados"
    planilha_saida.acrescentar(resultado().model_dump(mode="json"), pasta)
    from openpyxl import Workbook
    original = Workbook.save
    chamadas = []

    def trava(self, caminho):
        chamadas.append(str(caminho))
        if len(chamadas) == 1:
            raise PermissionError("aberto no Excel")
        return original(self, caminho)
    monkeypatch.setattr(Workbook, "save", trava)
    destino = planilha_saida.acrescentar(resultado("3500000003.000001/2024-11").model_dump(mode="json"), pasta)
    assert destino.name.startswith("processos_") and destino.exists()


def test_concluir_grava_planilha_ficha_e_apaga(tmp_path):
    store = Armazenamento(tmp_path / "t.db")
    c = TestClient(criar_app(store, modelo=None))
    r = resultado()
    r.checagens = autoconferencia.conferir(r)
    dados = r.model_dump(mode="json")
    id_ = uuid.uuid4().hex
    store.criar(id_)
    assert c.post(f"/processos/{id_}/concluir", headers=EXT).status_code == 409   # ainda não está pronto
    store.atualizar(id_, "pronto", numero_sei=r.numero_sei, resultado=dados)
    store.fichar(id_, ficha.montar(dados))
    resposta = c.post(f"/processos/{id_}/concluir", headers=EXT)
    assert resposta.status_code == 200 and resposta.json()["aprendizado"]
    assert (tmp_path / "dados" / "processos.xlsx").exists()
    assert len(list((tmp_path / "aprendizado").glob("*.json"))) == 1
    assert c.get(f"/processos/{id_}", headers=EXT).status_code == 404


def test_relatorio_com_link_para_a_pagina_do_pdf(tmp_path):
    pasta = tmp_path / "dados"
    r = resultado().model_dump(mode="json")
    nome = planilha_saida.nome_do_arquivo(r["numero_sei"], "abc12345")
    assert nome == "3500000001.000001-2024-11" and planilha_saida.nome_do_arquivo(None, "abc12345xyz") == "sem-numero-abc12345"
    planilha_saida.guardar_pdf(b"%PDF-teste", nome, pasta)
    html = planilha_saida.relatorio_html(r, nome, True, pasta).read_text(encoding="utf-8")
    assert f"../pdfs/{nome}.pdf#page=2" in html and "J44" in html and 'class="rev"' in html and "<script" not in html
    planilha_saida.acrescentar(r, pasta, relatorio=nome)
    ws = load_workbook(pasta / "processos.xlsx")["Processos"]
    assert ws["O2"].hyperlink.target == f"relatorios/{nome}.html"


def test_concluir_guarda_pdf_e_relatorio(tmp_path):
    store = Armazenamento(tmp_path / "t.db")
    app = criar_app(store, modelo=None)
    c = TestClient(app)
    r = resultado()
    id_ = uuid.uuid4().hex
    store.criar(id_)
    store.atualizar(id_, "pronto", numero_sei=r.numero_sei, resultado=r.model_dump(mode="json"))
    app.state.pdfs[id_] = b"%PDF-1.4 ficticio"   # o que o agente guardou na memória ao ler
    assert c.post(f"/processos/{id_}/concluir", headers=EXT).status_code == 200
    nome = "3500000001.000001-2024-11"
    assert (tmp_path / "dados" / "pdfs" / f"{nome}.pdf").read_bytes() == b"%PDF-1.4 ficticio"
    assert f"../pdfs/{nome}.pdf#page=2" in (tmp_path / "dados" / "relatorios" / f"{nome}.html").read_text(encoding="utf-8")
