"""Recorte da tabela de produtos (nota fictícia)."""
from app.main import processar_pdf
from app.tabela import trecho_dos_produtos

NOTA = """DANFE
CÁLCULO DO IMPOSTO base de cálculo 10,00
DADOS DOS PRODUTOS
DESCRIÇÃO DO PRODUTO   UN   QUANT   V. UNIT   V. TOTAL
REMEDIO FICTICIO 10 MG  CX  2  50,00  100,00
DADOS ADICIONAIS
""" + "observação sem interesse\n" * 50


def test_recorta_so_a_tabela():
    recorte = trecho_dos_produtos(NOTA)
    assert "REMEDIO FICTICIO" in recorte and "observação" not in recorte
    assert len(recorte) < len(NOTA) / 3


def test_sem_cabecalho_ou_sem_valor_vai_o_texto_inteiro():
    for texto in ("cupom ilegível 10,00", "DADOS DOS PRODUTOS\nnada legível\nDADOS ADICIONAIS\nTOTAL 5,00 depois"):
        assert trecho_dos_produtos(texto) == texto


def test_varias_paginas_de_produtos():
    duas = NOTA + "DADOS DOS PRODUTOS\nOUTRO ITEM 1 UN 5,00 5,00\nDADOS ADICIONAIS\n"
    assert "OUTRO ITEM" in trecho_dos_produtos(duas)


def test_resultado_traz_os_tempos(pdf_digital, modelo):
    t = processar_pdf(pdf_digital, modelo)["tempos"]
    assert t["paginas"] == 7 and t["chamadas_ia"] >= 1 and "leitura_s" in t and "ia_notas_s" in t
