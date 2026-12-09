"""CID pelo nome da doença e princípio ativo pela marca (planilhas locais, dados fictícios)."""
from app import cid, medicamentos, rename
from app.classificador import DocumentoSeparado
from app.extrator import _cid_pela_doenca
from app.modelos import Situacao
from app.pdf import Pagina


def test_descricao_do_codigo():
    assert cid.descricao("J44.9") == "Doença pulmonar obstrutiva crônica não especificada"
    assert cid.descricao("Z99.99") is None and cid.descricao(None) is None


def test_sigla_e_nome_por_extenso():
    assert cid.sugerir("Paciente com DPOC grave, em uso de oxigênio")[0] == "J44"
    assert cid.sugerir("diagnóstico de Doença Pulmonar Obstrutiva Crônica")[0] == "J44"
    assert cid.sugerir("Paciente em bom estado geral") is None


def test_sigla_nao_pega_dentro_de_outra_palavra():
    assert cid.sugerir("Os autos tratam de dpocumento") is None


def _doc(tipo, *textos):
    pags = [Pagina(numero=i + 1, texto=t, ocr=False) for i, t in enumerate(textos)]
    return DocumentoSeparado(tipo=tipo, paginas=pags)


def test_sem_cid_sugere_pela_doenca_com_pagina():
    cand = {"cid": []}
    _cid_pela_doenca([_doc("laudo", "Relatório", "Quadro de DPOC avançado")], cand)
    campo = cand["cid"][0]
    assert campo.valor == "J44" and campo.situacao == Situacao.REVISAR
    assert campo.origem.pagina == 2 and "subdivisão" in campo.motivo


def test_com_cid_escrito_nao_sugere():
    from app.modelos import Campo
    cand = {"cid": [Campo(valor="I10", situacao=Situacao.CONFERIDO)]}
    _cid_pela_doenca([_doc("laudo", "DPOC")], cand)
    assert cand["cid"][0].valor == "I10"


def test_marca_vira_principio_ativo():
    assert medicamentos.principio_ativo("KEYTRUDA 100MG/4ML") == ("KEYTRUDA", "pembrolizumabe")
    assert medicamentos.principio_ativo(None) is None


def test_rename_usa_a_marca():
    campo, _ = rename.consultar("Keytruda 100 mg")
    assert "pembrolizumabe" in campo.valor and "nome comercial" in campo.motivo
    campo, _ = rename.consultar("Cozaar 50 mg")
    assert "losartana" in campo.valor and "Cozaar".upper() in campo.motivo.upper()


def test_cartao_sus_nao_vira_crm():
    from app.extrator import RE_CRM
    assert RE_CRM.search("Cartão Nacional de Saúde: CRM 898 0012 3456 7890") is None
    assert RE_CRM.search("CNS CRM 123456") is None
    assert RE_CRM.search("Dr. Fulano CRM-PE 12345").group(1) == "12345"
