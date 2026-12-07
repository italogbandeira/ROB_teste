"""Consulta à planilha da RENAME (dados públicos) e a pista para a secretaria."""
import pytest

from app import rename, secretaria
from app.modelos import Campo, Situacao


@pytest.mark.parametrize("produto, esperado", [
    ("ADALIMUMABE 40 MG SOLUCAO INJETAVEL", "adalimumabe: Especializado"),
    ("RITUXIMABE 10 MG/ML FRASCO", "rituximabe:"),
    ("CLORIDRATO DE METFORMINA 500 MG", "cloridrato de metformina:"),
    ("METFORMINA 500MG CPR", "cloridrato de metformina:"),
    ("HIDROXOCOBALAMINA 5000 MCG", "hidroxocoba"),
    ("AMOXICILINA + CLAVULANATO DE POTASSIO 500 MG", "amoxicilina + clavulanato"),
])
def test_acha(produto, esperado):
    campo, _ = rename.consultar(produto)
    assert esperado in campo.valor and campo.situacao == Situacao.REVISAR


@pytest.mark.parametrize("produto", ["KEYTRUDA 100MG", "PEMBROLIZUMABE 100 MG", "SORO SODIO QUALQUER", "FRALDA GERIATRICA"])
def test_nao_acha_nem_afirma_que_nao_e_incorporado(produto):
    campo, categoria = rename.consultar(produto)
    assert campo.valor == "Não encontrado na RENAME 2024" and categoria is None
    assert "NÃO quer dizer" in campo.motivo


def test_concentracao_diferente_avisa():
    assert "ATENÇÃO" in rename.consultar("ADALIMUMABE 999 MG")[0].motivo
    assert "ATENÇÃO" not in rename.consultar("ADALIMUMABE 40 MG")[0].motivo


def test_categoria_so_quando_nao_ha_duvida():
    assert rename.consultar("LATANOPROSTA 50 MCG/ML")[1] == "oftalmológico"
    assert rename.consultar("RITUXIMABE")[1] == "oncológico"
    assert rename.consultar("DEXAMETASONA")[1] is None  # serve a mais de um uso


def test_secretaria_com_a_pista():
    cid = Campo(valor="M05", situacao=Situacao.CONFERIDO)
    assert "ATENÇÃO" in secretaria.sugerir(cid, {"oncológico"}).motivo
    assert secretaria.sugerir(cid, {"oncológico"}).valor == secretaria.SECTICS  # o CID continua mandando
    assert "mesma secretaria" in secretaria.sugerir(cid, {"outro"}).motivo
    assert secretaria.sugerir(Campo(), {"oftalmológico"}).valor == secretaria.SAES
    assert secretaria.sugerir(Campo(), {"oftalmológico", "outro"}).valor is None
    assert secretaria.sugerir(Campo()).valor is None
