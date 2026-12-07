"""Nota que fala em dólar nunca sai como conferida (dados fictícios)."""
import pytest

from app.extrator import RE_DOLAR, extrair
from app.classificador import DocumentoSeparado
from app.pdf import Pagina


class Modelo:
    def extrair(self, instrucao, texto, esquema):
        return {"itens": [{"produto": "REMEDIO FICTICIO", "quantidade": 2, "unidade": "CX",
                           "valor_unitario": 500.0, "valor_total": 1000.0}]}


def nota(moeda, rodape=""):
    texto = f"""DANFE
DATA DA EMISSAO 20/04/2024
REMEDIO 2 CX {moeda} 500,00
VALOR TOTAL DA NOTA 1.000,00
{rodape}"""
    return extrair([DocumentoSeparado("nota_fiscal", [Pagina(3, texto, ocr=False)])], Modelo())


@pytest.mark.parametrize("rodape, situacao", [("cotacao do dolar do dia", "revisar"), ("", "conferido")])
def test_nota_em_reais(rodape, situacao):
    r = nota("R$", rodape)
    assert r.farmaceutico.produtos[0].valor.valor.startswith("R$")
    assert r.farmaceutico.produtos[0].valor.situacao.value == situacao
    assert r.valores.soma_valor_despendido.situacao.value == situacao
    assert any("dólar" in a for a in r.avisos) == bool(rodape)


def test_nota_em_dolar_nao_soma():
    r = nota("US$")
    assert r.farmaceutico.produtos[0].valor.valor == "US$ 1.000,00"
    assert r.valores.soma_valor_despendido.valor is None
    assert any("dólar" in a for a in r.avisos)


@pytest.mark.parametrize("texto", ["US$ 10", "USD 10", "U$ 10", "U$S 10", "cotação do dólar", "10 dolares"])
def test_formas(texto):
    assert RE_DOLAR.search(texto)


@pytest.mark.parametrize("texto", ["R$ 10", "USUARIO", "STATUS $"])
def test_sem_dolar(texto):
    assert not RE_DOLAR.search(texto)
