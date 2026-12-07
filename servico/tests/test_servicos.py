"""Assessoria e outros serviços não são produto nem entram na soma (dados fictícios)."""
import pytest

from app.classificador import DocumentoSeparado
from app.extrator import e_servico, extrair
from app.pdf import Pagina


def item(nome, total):
    return {"produto": nome, "quantidade": 1, "unidade": "UN", "valor_unitario": total, "valor_total": total}


class Modelo:
    def __init__(self, *itens):
        self.itens = list(itens)

    def extrair(self, instrucao, texto, esquema):
        return {"itens": self.itens}


def nota(total, *itens):
    texto = f"DANFE\nDATA DA EMISSAO 06/11/2024\nVALOR TOTAL DA NOTA {total}"
    return extrair([DocumentoSeparado("nota_fiscal", [Pagina(31, texto, ocr=False)])], Modelo(*itens))


def test_assessoria_fica_de_fora_e_e_avisada():
    r = nota("1.500,00", item("REMEDIO FICTICIO 10 MG", 1000.0), item("ASSESSORIA", 500.0))
    [p] = r.farmaceutico.produtos
    assert p.produto.valor == "REMEDIO FICTICIO 10 MG"
    assert p.valor.situacao.value == "conferido"  # a nota fecha contando o serviço
    soma = r.valores.soma_valor_despendido
    assert soma.valor == "R$ 1.000,00" and soma.situacao.value == "revisar" and "R$ 500,00" in soma.motivo
    assert any("ASSESSORIA, R$ 500,00" in a and "pág. 31" in a for a in r.avisos)


def test_nota_so_de_servico():
    r = nota("500,00", item("ASSESSORIA", 500.0))
    assert r.farmaceutico.produtos == [] and r.valores.soma_valor_despendido.valor is None
    assert "R$ 500,00" in r.valores.soma_valor_despendido.motivo


@pytest.mark.parametrize("nome", ["ASSESSORIA", "ASSESORIA EM IMPORTACAO", "SERVIÇOS DE CONSULTORIA",
                                  "DESPACHO ADUANEIRO", "Honorários", "FRETE INTERNACIONAL", "TAXA ADMINISTRATIVA"])
def test_e_servico(nome):
    assert e_servico(nome)


@pytest.mark.parametrize("nome", ["PEMBROLIZUMABE 100 MG", "KEYTRUDA 100MG COM FRETE", "SERINGA DE SEGURANCA",
                                  "FRALDA GERIATRICA", "SENSOR DE GLICOSE"])
def test_nao_e_servico(nome):
    assert not e_servico(nome)
