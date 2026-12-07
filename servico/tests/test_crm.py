"""CRM em vários formatos e em carimbo que é imagem (dados fictícios)."""
import io

import pytest
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from app import validadores as v
from app.extrator import RE_CRM
from app.main import processar_pdf


@pytest.mark.parametrize("texto", [
    "CRM 12345", "CRM-PE 12345", "CRM/PE: 12345", "CRM PE nº 12345", "CRM: 12345/PE", "CRM 12.345",
    "CRM-PE 12 345", "CRMPE 12345", "C.R.M. 12345", "CREMEPE 12345", "CRM (PE) 12345", "CRM-PE n.º 12345",
    "CRM N° 12345", "CRM\nPE\n12345",
])
def test_formatos(texto):
    assert v.digitos(RE_CRM.search(texto).group(1)) == "12345"


@pytest.mark.parametrize("texto", ["CRM do médico", "conforme o CRM, em 2024 foi", "CRMV 12345"])
def test_nao_inventa(texto):
    assert not RE_CRM.search(texto)


def test_carimbo_em_imagem_numa_pagina_com_texto():
    carimbo = Image.new("RGB", (900, 200), "white")
    d = ImageDraw.Draw(carimbo)
    fonte = ImageFont.truetype("arial.ttf", 64)
    d.text((30, 20), "DR. BELTRANO EXEMPLO", fill="black", font=fonte)
    d.text((30, 110), "CRM-PE 28528", fill="black", font=fonte)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawString(50, 800, "LAUDO MEDICO")
    for i in range(20):
        c.drawString(50, 770 - 16 * i, "Paciente em acompanhamento, quadro descrito neste relatorio ficticio. CID C71")
    c.drawImage(ImageReader(carimbo), 150, 150, width=225, height=50)
    c.save()
    r = processar_pdf(buf.getvalue(), None)
    assert r["farmaceutico"]["crm"]["valor"] == "28528"
    assert r["farmaceutico"]["crm"]["origem"]["pagina"] == 1
