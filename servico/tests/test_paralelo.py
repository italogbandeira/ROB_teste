"""Leitura em paralelo dá o mesmo resultado, na mesma ordem, e uma página ruim não derruba o resto."""
import pytest

from app import pdf
from app.main import processar_pdf


def test_mesmo_resultado_com_1_ou_varios_trabalhadores(pdf_escaneado):
    um = pdf.ler_paginas(pdf_escaneado, trabalhadores=1)
    varios = pdf.ler_paginas(pdf_escaneado, trabalhadores=4)
    assert [(p.numero, p.texto, p.ocr) for p in um] == [(p.numero, p.texto, p.ocr) for p in varios]
    assert [p.numero for p in varios] == sorted(p.numero for p in varios)


def test_progresso_conta_de_um_em_um(pdf_escaneado):
    passos = []
    pdf.ler_paginas(pdf_escaneado, avanco=lambda feitas, total: passos.append((feitas, total)), trabalhadores=3)
    total = passos[0][1]
    assert [f for f, _t in passos] == list(range(total + 1)) and total > 1


def test_pagina_que_falha_vira_aviso_e_o_resto_segue(pdf_escaneado, monkeypatch):
    original = pdf._ocr_png
    chamadas = []

    def falha_na_segunda(png):
        chamadas.append(1)
        if len(chamadas) == 2:
            raise pdf.ErroOCR("imagem enorme")
        return original(png)

    monkeypatch.setattr(pdf, "_ocr_png", falha_na_segunda)
    paginas = pdf.ler_paginas(pdf_escaneado, trabalhadores=1)
    assert sum(p.falhou for p in paginas) == 1 and len(paginas) > 2
    r = processar_pdf(pdf_escaneado, None, (paginas, []))
    assert any("não consegui ler (OCR) as páginas" in a for a in r["avisos"])


def test_numero_de_trabalhadores(monkeypatch):
    monkeypatch.setenv("AGENTE_OCR_PARALELO", "5")
    assert pdf._trabalhadores() == 5
    monkeypatch.delenv("AGENTE_OCR_PARALELO")
    assert 1 <= pdf._trabalhadores() <= pdf.MAX_TRABALHADORES


def test_pagina_gigante_e_reduzida():
    import pymupdf

    doc = pymupdf.open()
    pagina = doc.new_page(width=3000, height=2000)  # pontos: 300 dpi daria 12500 px de lado
    pagina.insert_text((100, 100), "TESTE")
    pix = pymupdf.Pixmap(pdf._renderizar(pagina))
    assert max(pix.width, pix.height) <= pdf.MAX_LADO_PX + 2
