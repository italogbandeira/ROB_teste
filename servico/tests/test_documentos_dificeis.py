"""Casos difíceis encontrados ao testar fotos de celular e cupom fiscal (ficticios/dificeis.py)."""
import io
import shutil

import pymupdf
import pytest

from app import classificador, pdf
from app.extrator import RE_TOTAL_CUPOM, RE_TOTAL_NF, extrair
from app.modelos import Situacao
from app import validadores as v


def test_qualidade_do_ocr():
    assert pdf.qualidade("Nota fiscal eletrônica da farmácia fictícia") > 0.8
    assert pdf.qualidade("< 2 õ E 838 - o . E o õ . < & e B & 3 & S$ :") < 0.2


def test_cupom_fiscal_e_reconhecido():
    assert classificador.tipo_do_texto("FARMACIA X\nCNPJ 1\nCUPOM FISCAL ELETRONICO - SAT") == "nota_fiscal"
    assert classificador.tipo_do_texto("DOCUMENTO AUXILIAR DA NOTA FISCAL DE CONSUMIDOR ELETRÔNICA") == "nota_fiscal"


def test_despacho_nao_e_decisao_judicial():
    assert classificador.tipo_do_texto("DESPACHO Nº 31/2025\nEncaminhem-se os autos") is None


def test_total_com_espaco_do_ocr():
    assert v.ler_valor(RE_TOTAL_CUPOM.search("ITEM\nTOTAL R$ 4865 ,00\nDINHEIRO").group(1)) == 4865.0
    assert v.ler_valor(RE_TOTAL_NF.search("VALOR TOTAL DA NOTA\nR$ 4.865,00").group(1)) == 4865.0


class ModeloQuantidadeIlegivel:
    def extrair(self, instrucao, texto, esquema):
        if "itens" in esquema["properties"]:
            return {"itens": [
                {"produto": "TEMOZOLOMIDA", "quantidade": None, "unidade": "CX", "valor_unitario": 598.75, "valor_total": 4790.0},
                {"produto": "ONDANSETRONA", "quantidade": 3, "unidade": "CX", "valor_unitario": 37.5, "valor_total": 75.0},
            ]}
        return {}


def _doc_cupom():
    texto = ("FARMACIA FICTICIA\nCUPOM FISCAL ELETRONICO - SAT\n001 TEMOZOLOMIDA\nEXx x 598,75 4790,00\n"
             "002 ONDANSETRONA\n20 x 37,50 75,00\nTOTAL R$ 4865,00\n20/04/2018 14:32:07\n")
    return [classificador.DocumentoSeparado("nota_fiscal", [pdf.Pagina(1, texto, ocr=True)])]


def test_quantidade_ilegivel_e_calculada_mas_fica_para_revisar():
    r = extrair(_doc_cupom(), ModeloQuantidadeIlegivel())
    p1, p2 = r.farmaceutico.produtos
    assert p1.quantidade.valor == "8"
    assert p1.quantidade.situacao == Situacao.REVISAR
    assert "calculada" in p1.quantidade.motivo
    assert p1.data_custeio.valor == "20/04/2018"
    # quantidade lida errada: não corrige sozinho, só sugere
    assert p2.quantidade.valor == "3"
    assert p2.quantidade.situacao == Situacao.REVISAR
    assert "= 2" in p2.quantidade.motivo


@pytest.mark.skipif(not shutil.which("tesseract"), reason="Tesseract não instalado")
def test_pagina_deitada_e_endireitada(pdf_escaneado, caso):
    with pymupdf.open(stream=pdf_escaneado, filetype="pdf") as doc:
        pix = doc[-1].get_pixmap(dpi=150)  # nota fiscal
    from PIL import Image
    img = Image.open(io.BytesIO(pix.tobytes("png"))).rotate(90, expand=True)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=70)
    saida = pymupdf.open()
    pagina = saida.new_page(width=842, height=595)
    pagina.insert_image(pagina.rect, stream=buf.getvalue())

    paginas = pdf.ler_paginas(saida.tobytes())
    assert pdf.qualidade(paginas[0].texto) >= pdf.QUALIDADE_MINIMA
    assert classificador.separar(paginas)[0].tipo == "nota_fiscal"
    assert "CHAVE DE ACESSO" in paginas[0].texto.upper()


def test_imagem_com_carimbo_do_sei_passa_pelo_ocr():
    """No SEI real o rodapé é texto, mesmo em página que é só uma imagem."""
    import shutil

    import pymupdf

    from app.pdf import ler_paginas

    if not shutil.which("tesseract"):
        pytest.skip("Tesseract não instalado")
    origem = pymupdf.open()
    folha = origem.new_page()
    folha.insert_text((60, 120), "COMPROVANTE DE PAGAMENTO", fontsize=22)
    folha.insert_text((60, 170), "Valor pago pela farmacia ficticia", fontsize=16)
    png = folha.get_pixmap(dpi=200).tobytes("png")

    doc = pymupdf.open()
    pagina = doc.new_page()
    pagina.insert_image(pymupdf.Rect(30, 30, 560, 500), stream=png)
    pagina.insert_text((40, pagina.rect.height - 20), "Anexo (95911986)   SEI 3100000000.000000/2026-00 / pg. 1", fontsize=8)

    [lida] = ler_paginas(doc.tobytes())
    assert lida.ocr
    assert "COMPROVANTE" in lida.texto.upper()
