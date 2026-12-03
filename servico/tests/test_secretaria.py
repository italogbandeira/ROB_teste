import pytest

from app import secretaria
from app.main import processar_pdf
from app.modelos import Campo, Situacao


@pytest.mark.parametrize("cid,destino", [
    ("C71", secretaria.SAES), ("D45", secretaria.SAES), ("H35.3", secretaria.SAES),
    ("D50", secretaria.SECTICS), ("H66", secretaria.SECTICS), ("G12.0", secretaria.SECTICS),
])
def test_destino_pelo_cid_e_sempre_para_revisar(cid, destino):
    campo = secretaria.sugerir(Campo(valor=cid, situacao=Situacao.CONFERIDO))
    assert campo.valor == destino and campo.situacao == Situacao.REVISAR


def test_sem_cid_nao_presume_secretaria():
    assert secretaria.sugerir(Campo()).valor is None


def test_resultado_do_processo_traz_o_destino(pdf_digital, modelo):
    r = processar_pdf(pdf_digital, modelo)
    assert r["secretaria"]["valor"] == secretaria.SAES
