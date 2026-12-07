"""Importação direta: orçamento em reais e fatura em dólar (tudo fictício)."""
from app import classificador, filtro
from app.extrator import extrair
from app.pdf import Pagina

ORCAMENTO = """EMPRESA FICTICIA DE IMPORTACAO
PROPOSTA COMERCIAL  No 00001  DATA: 15/07/2024
QTDE DESCRICAO MEDICAMENTO FABRICANTE VALOR UNITARIO FRETE VALOR TOTAL
06 REMEDIOMABE FICTIZUMAB 100MG LAB R$ 1.000,00 R$ 0,00 R$ 6.000,00
TOTAL R$ 6.000,00
A traducao de invoice e nota fiscal ou fatura. Taxa do dolar no dia do fechamento de cambio."""

FATURA = """FICTITIOUS EXPORT LTD
DATE : 26.08.2024  COMMERCIAL NO : 000
No Description Manufacturer Packs Unit Price Total Price
1 FICTIZUMAB 100 MG IV LAB 5 200,00 USD 1.000,00 USD
SHIPMENT COSTS : 50,00 USD
TOTAL BRASIL : 1.050,00 USD"""

CAMBIO = "COMPROVANTE DE PAGAMENTO - CONTRATO DE CAMBIO  valor em moeda nacional R$ 5.800,00"


class Modelo:
    def extrair(self, instrucao, texto, esquema):
        orcamento = "FRETE VALOR TOTAL" in texto
        qtd, unit = (6, 1000.0) if orcamento else (5, 200.0)
        return {"itens": [{"produto": "FICTIZUMAB 100 MG", "quantidade": qtd, "unidade": "CX",
                           "valor_unitario": unit, "valor_total": qtd * unit}]}


def processo(*textos):
    return classificador.separar([Pagina(i, t, ocr=False) for i, t in enumerate(textos, 1)])


def test_tipos():
    assert [d.tipo for d in processo(ORCAMENTO, FATURA)] == ["orcamento", "nota_fiscal"]
    # o nome na árvore dizendo "nota fiscal" não faz da proposta uma compra
    paginas = [Pagina(1, ORCAMENTO, ocr=False)]
    assert classificador.separar(paginas, [("Nota Fiscal (123456)", 1)])[0].tipo == "orcamento"
    assert not filtro.dispensavel("Recurso Invoice (123456)")


def test_dolar_fica_fora_da_soma_e_o_orcamento_nao_vira_produto():
    r = extrair(processo(ORCAMENTO, FATURA, CAMBIO), Modelo())
    [produto] = r.farmaceutico.produtos
    assert produto.valor.valor == "US$ 1.000,00" and produto.valor.situacao.value == "revisar"
    assert produto.data_custeio.valor == "26/08/2024"
    assert r.valores.soma_valor_despendido.valor is None and r.valores.consolidado_por_ano == {}
    avisos = " ".join(r.avisos)
    assert "orçamento traz 6" not in avisos and "traz 6 e a fatura em dólar, 5" in avisos
    assert "total R$ 6.000,00" in avisos and "frete" in avisos and "R$ 5.800,00 (pág. 3)" in avisos


def test_sem_comprovante_avisa():
    r = extrair(processo(FATURA), Modelo())
    assert any("Não achei contrato de câmbio" in a for a in r.avisos)
