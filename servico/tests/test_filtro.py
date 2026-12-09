"""Filtro de documentos dispensáveis (nomes e conteúdos fictícios)."""
import pymupdf
import pytest

from app import classificador, filtro, pdf
from app.main import ler, processar_pdf


@pytest.mark.parametrize("titulo", [
    "Contestação (11111111)", "Anexo CONTESTACAO_UNIAO (11111111)", "Apelação (11111111)",
    "Agravo de Instrumento (11111111)", "Anexo Contrarrazões (11111111)", "Procuração (11111111)",
    "Certidão de Intimação (11111111)",
])
def test_dispensaveis(titulo):
    assert filtro.dispensavel(titulo)


@pytest.mark.parametrize("titulo", [
    "Petição Inicial (1)", "Decisão sobre embargos (1)", "Sentença (1)", "PGE - Ofício 12 (1)",
    "Certidão de Bloqueio (1)", "Documentos pessoais e procuração (1)", "Anexo (1)",
    "Procuradoria Geral - Ofício 3 (1)", "Receita médica (1)", "Nota Fiscal (1)", "Anexo Alvará (1)",
])
def test_pertinentes_e_duvidosos_sao_lidos(titulo):
    assert not filtro.dispensavel(titulo)


def _processo(documentos, rodape_trocado=()):
    """documentos: [(titulo, [texto de cada página; None = página só com imagem])]"""
    doc, indice = pymupdf.open(), []
    for titulo, paginas in documentos:
        indice.append([1, titulo, doc.page_count + 1])
        for texto in paginas:
            p = doc.new_page()
            if texto is None:
                pix = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 50, 50))
                pix.clear_with(200)
                p.insert_image(pymupdf.Rect(50, 50, 500, 700), pixmap=pix)
            else:
                p.insert_text((50, 80), texto)
            nome = "Laudo (99999999)" if doc.page_count in rodape_trocado else titulo
            p.insert_text((40, p.rect.height - 20), f"{nome}  SEI 1111111111.000001/2025-11 / pg. {doc.page_count}", fontsize=7)
    doc.set_toc(indice)
    return doc.tobytes()


DOCUMENTOS = [
    ("PGE - Ofício 1 (10000001)", ["OFICIO PGE - ressarcimento"]),
    ("Contestação (10000002)", [None, None]),
    ("Anexo (10000003)", ["LAUDO MÉDICO\nPaciente fictício. CID-10: C71. Texto suficiente para ser texto."]),
]


def test_pagina_dispensavel_nao_passa_pelo_ocr(monkeypatch):
    chamadas = []
    monkeypatch.setattr(pdf, "_renderizar", lambda pagina: chamadas.append(pagina.number) or b"")
    monkeypatch.setattr(pdf, "_ocr_png", lambda png: "CONTESTAÇÃO")
    conteudo = _processo(DOCUMENTOS)
    paginas, fora = ler(conteudo)
    assert [p.numero for p in paginas] == [1, 4] and not chamadas
    assert fora == [{"titulo": "Contestação (10000002)", "paginas": [2, 3]}]
    resultado = processar_pdf(conteudo, None, (paginas, fora))
    assert resultado["ignorados"] == fora
    assert any("Não analisados (1 documento(s), 2 página(s))" in a for a in resultado["avisos"])


def test_opcao_ler_tudo(monkeypatch):
    monkeypatch.setattr(pdf, "_renderizar", lambda pagina: b"")
    monkeypatch.setattr(pdf, "_ocr_png", lambda png: "CONTESTAÇÃO")
    paginas, fora = ler(_processo(DOCUMENTOS), tudo=True)
    assert len(paginas) == 4 and not fora


def test_rodape_de_outro_documento_impede_pular():
    """Se o índice não marcar um documento, o rodapé evita que ele seja pulado junto."""
    conteudo = _processo(DOCUMENTOS, rodape_trocado={3})
    assert filtro.ignorados(conteudo)[0]["paginas"] == [2]


def test_anexo_com_nome_generico_e_reconhecido_pelo_conteudo():
    conteudo = _processo(DOCUMENTOS)
    paginas, _ = ler(conteudo)
    docs = classificador.separar(paginas, pdf.sumario(conteudo))
    assert [d.tipo for d in docs] == ["oficio_pge", "laudo"]


def test_numero_do_processo_vem_do_carimbo_e_nao_do_texto():
    conteudo = _processo([("PGE - Ofício 1 (10000001)", ["OFICIO PGE. Ref. SEI 2222222222.000002/2022-22"])])
    resultado = processar_pdf(conteudo, None)
    assert resultado["numero_sei"] == "1111111111.000001/2025-11"
    assert resultado["triagem"]["numero_sei"]["valor"] == "1111111111.000001/2025-11"


@pytest.mark.parametrize("titulo,tipo", [
    ("Nota Fiscal (1)", "nota_fiscal"), ("Anexo NF-e farmácia (1)", "nota_fiscal"), ("Receita médica (1)", "prescricao"),
    ("Anexo RG e CPF (1)", "documentos_pessoais"), ("Despacho sobre nota fiscal (1)", None), ("Laudo (1)", "laudo"),
])
def test_tipo_pelo_nome_na_arvore_do_sei(titulo, tipo):
    assert classificador.tipo_do_nome(titulo) == tipo


def test_anexo_com_nome_livre_que_e_nota_fiscal():
    conteudo = _processo([("Compra farmácia (10000001)", ["DANFE - NOTA FISCAL ELETRÔNICA"])])
    paginas, _ = ler(conteudo)
    assert [d.tipo for d in classificador.separar(paginas, pdf.sumario(conteudo))] == ["nota_fiscal"]


def test_dado_em_documento_nao_reconhecido_vai_para_revisar():
    conteudo = _processo([("Peça 7 (10000001)", ["Paciente fictício, CPF 301.661.318-22. CID-10: C71. CRM-PE 12345"])])
    r = processar_pdf(conteudo, None)
    for campo, valor in ((r["triagem"]["cpf_autor"], "301.661.318-22"), (r["farmaceutico"]["cid"], "C71"),
                         (r["farmaceutico"]["crm"], "12345")):
        assert campo["valor"] == valor and campo["situacao"] == "revisar"
        assert "fora dos documentos esperados" in campo["motivo"]


# nomes como aparecem na árvore do SEI de ressarcimento (números inventados)
@pytest.mark.parametrize("titulo,tipo", [
    ("Anexo Petição Inicial (1)", "peticao_inicial"), ("Anexo Documentos pessoais (1)", "documentos_pessoais"),
    ("Anexo Relatório/Laudo médico (1)", "laudo"), ("Anexo Decisão Liminar (1)", "decisao_liminar"),
    ("Anexo Decisão de Bloqueio (1)", "decisao_judicial"), ("Anexo Sentença (1)", "decisao_judicial"),
    ("Anexo Comprovante de gastos (SISBAJUD) (1)", "sisbajud"),
    ("Anexo Comprovante de gastos (Comprovante de depósito) (1)", "comprovante_gastos"),
    ("Anexo Comprovante de gastos (nota fiscal) (1)", "nota_fiscal"),
])
def test_nomes_da_arvore_de_ressarcimento(titulo, tipo):
    assert classificador.tipo_do_nome(titulo) == tipo


@pytest.mark.parametrize("texto,tipo", [
    ("PROCURADORIA GERAL DO ESTADO\nSolicita o ressarcimento de valores.", "oficio_pge"),
    ("Convite para o lançamento de um edital.", "outro"),
])
def test_oficio_da_pge_com_nome_govpe(texto, tipo):
    conteudo = _processo([("GOVPE - Ofício 1 (10000001)", [texto])])
    paginas, _ = ler(conteudo)
    assert [d.tipo for d in classificador.separar(paginas, pdf.sumario(conteudo))] == [tipo]
