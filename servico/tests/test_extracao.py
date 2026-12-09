import pytest

from app.main import processar_pdf
from app.modelos import Situacao

TIPOS = ["peticao_inicial", "decisao_liminar", "sisbajud", "oficio_pge", "laudo", "prescricao", "nota_fiscal"]


def conferir(r, caso, com_modelo=True):
    assert [d["tipo"] for d in r["documentos"]] == TIPOS
    t = r["triagem"]
    assert t["cpf_autor"]["valor"] == caso.cpf_autor
    assert t["cpf_autor"]["situacao"] == Situacao.CONFERIDO
    assert t["numero_sei"]["valor"] == caso.numero_sei
    assert t["numero_processo_judicial"]["valor"] == caso.numero_processo_judicial
    assert t["numero_processo_judicial"]["situacao"] == Situacao.CONFERIDO
    assert t["requerido"]["valor"] == "UNIÃO"
    assert t["data_envio_sei_pge"]["valor"] == caso.data_oficio_pge
    assert t["tipo_constricao"]["valor"] == "BLOQUEIO"
    assert t["tipo_constricao"]["situacao"] == Situacao.CONFERIDO  # SISBAJUD é sempre bloqueio
    assert t["checklist"]["Nota Fiscal"]["valor"] == "sim"
    assert t["checklist"]["Orçamento"]["valor"] == "não"
    f = r["farmaceutico"]
    assert f["cid"]["valor"] == caso.cid
    assert f["cid"]["origem"]["documento"] in {"laudo", "prescricao"}
    if not com_modelo:
        return
    assert t["nome_autor"]["valor"] == caso.nome_autor
    assert f["crm"]["valor"] == f"{caso.medico} - {caso.crm}"
    assert len(f["produtos"]) == len(caso.itens)
    p = f["produtos"][0]
    assert p["valor"]["valor"] == "R$ 4.790,00"
    assert p["valor"]["situacao"] == Situacao.CONFERIDO  # qtd × unit e soma = total da NF
    assert p["data_custeio"]["valor"] == caso.data_nf
    assert p["produto"]["situacao"] == Situacao.REVISAR
    assert r["valores"]["consolidado_por_ano"] == {"2018": "R$ 4.865,00"}
    assert r["valores"]["soma_valor_despendido"]["valor"] == "R$ 4.865,00"


def test_pdf_digital_com_modelo(pdf_digital, caso, modelo):
    r = processar_pdf(pdf_digital, modelo)
    conferir(r, caso)
    assert all(not d["ocr"] for d in r["documentos"])
    assert r["avisos"] == []


def test_pdf_digital_sem_modelo(pdf_digital, caso):
    r = processar_pdf(pdf_digital, None)
    conferir(r, caso, com_modelo=False)
    assert r["triagem"]["nome_autor"]["situacao"] == Situacao.VAZIO
    assert any("indisponível" in a for a in r["avisos"])


def test_pdf_escaneado_ocr(pdf_escaneado, caso, modelo):
    r = processar_pdf(pdf_escaneado, modelo)
    assert all(d["ocr"] for d in r["documentos"])
    conferir(r, caso)


def test_nf_que_nao_soma_vai_para_revisar(pdf_digital, caso, modelo):
    class ModeloErrado(type(modelo)):
        def extrair(self, instrucao, texto, esquema):
            r = super().extrair(instrucao, texto, esquema)
            if "itens" in r:
                r["itens"][0]["valor_total"] = 4000.0  # modelo leu errado
            return r

    r = processar_pdf(pdf_digital, ModeloErrado(caso))
    p = r["farmaceutico"]["produtos"][0]
    assert p["valor"]["situacao"] == Situacao.REVISAR
    assert any("diferente do total" in a for a in r["avisos"])
    assert r["valores"]["soma_valor_despendido"]["situacao"] == Situacao.REVISAR


def test_limpar_nome():
    from app.extrator import limpar_nome
    assert limpar_nome("Dr(a). Beltrano  Exemplo") == "BELTRANO EXEMPLO"
    assert limpar_nome("DRA. FULANA") == "FULANA"
    assert limpar_nome("Doutor Ciclano") == "CICLANO"
    assert limpar_nome("DRUMMOND SILVA") == "DRUMMOND SILVA"  # não corta nome que começa com "Dr"


def test_crm_sem_titulo_do_medico(pdf_digital, caso, modelo):
    # o qwen2.5 real devolveu "DR(A). NOME" no teste na máquina do setor
    class ModeloComTitulo(type(modelo)):
        def extrair(self, instrucao, texto, esquema):
            r = super().extrair(instrucao, texto, esquema)
            if "nome_medico" in r:
                r["nome_medico"] = "Dr(a). " + r["nome_medico"]
            return r

    r = processar_pdf(pdf_digital, ModeloComTitulo(caso))
    assert r["farmaceutico"]["crm"]["valor"] == f"{caso.medico} - {caso.crm}"


def test_cpf_divergente_entre_documentos(caso, modelo):
    import io
    import gerar
    from dataclasses import replace
    # ofício com um dígito trocado (como um erro de OCR)
    buf = io.BytesIO()
    gerar.desenhar(caso, buf)
    import pymupdf
    doc = pymupdf.open(stream=buf.getvalue(), filetype="pdf")
    pag = doc[3]
    for r in pag.search_for(caso.cpf_autor):
        pag.add_redact_annot(r, text="111.444.777-35", fontsize=11)
    pag.apply_redactions()
    r = processar_pdf(doc.tobytes(), modelo)
    assert r["triagem"]["cpf_autor"]["situacao"] == Situacao.REVISAR
    assert "diferente entre documentos" in r["triagem"]["cpf_autor"]["motivo"]
