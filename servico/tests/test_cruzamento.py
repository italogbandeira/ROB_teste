"""Cruzamento nota fiscal x depósito x SISBAJUD (valores inventados)."""
from app.classificador import DocumentoSeparado
from app.cruzamento import SOMA_NAO_FECHA, Nota, cruzar
from app.modelos import Campo, Produto, Situacao
from app.pdf import Pagina

OK, REVISAR = Situacao.CONFERIDO, Situacao.REVISAR


def doc(tipo, pagina, texto):
    return DocumentoSeparado(tipo, [Pagina(pagina, texto, True)])


def nota(pagina, *valores, total=None, situacao=REVISAR, motivo=SOMA_NAO_FECHA):
    produtos = [Produto(valor=Campo(valor=x, situacao=situacao, motivo=motivo),
                        quantidade=Campo(valor="2", situacao=situacao, motivo=motivo)) for x in valores]
    return Nota(pagina, produtos, total)


def test_valor_igual_no_deposito_confirma_valor_e_quantidade():
    n = nota(10, "R$ 2.200,00")  # total da nota não foi lido
    assert cruzar([n], [doc("comprovante_gastos", 8, "Depósito RS 2.200,00")]) == []
    assert n.produtos[0].valor.situacao == OK and "pág. 8" in n.produtos[0].valor.motivo
    assert n.produtos[0].quantidade.situacao == OK


def test_quantidade_com_conta_errada_continua_para_revisar():
    n = nota(10, "R$ 2.200,00", total=2200.0, motivo="Quantidade × valor unitário não bate")
    cruzar([n], [doc("comprovante_gastos", 8, "R$ 2.200,00")])
    assert n.produtos[0].valor.situacao == OK and n.produtos[0].quantidade.situacao == REVISAR


def test_diferenca_vai_para_revisar_mesmo_que_a_nota_feche_sozinha():
    n = nota(10, "R$ 2.280,00", total=2280.0, situacao=OK, motivo=None)
    avisos = cruzar([n], [doc("comprovante_gastos", 8, "R$ 2.200,00")])
    assert n.produtos[0].valor.situacao == REVISAR
    assert any("Nota de R$ 2.280,00" in a for a in avisos)
    assert any("Depósito de R$ 2.200,00 (pág. 8)" in a for a in avisos)


def test_um_comprovante_confirma_uma_compra_so():
    a, b = nota(10, "R$ 500,00", total=500.0), nota(12, "R$ 500,00", total=500.0)
    cruzar([a, b], [doc("comprovante_gastos", 8, "R$ 500,00")])
    assert [a.produtos[0].valor.situacao, b.produtos[0].valor.situacao] == [OK, REVISAR]


def test_deposito_unico_para_duas_notas_e_sisbajud_como_reserva():
    a, b = nota(10, "R$ 1.100,00"), nota(12, "R$ 1.100,00")
    c = nota(14, "R$ 3.000,00", total=3000.0)
    docs = [doc("comprovante_gastos", 8, "Valor R$ 2.200,00"), doc("sisbajud", 5, "Bloqueado 3.000,00 Saldo 9.999,99")]
    assert cruzar([a, b, c], docs) == []
    assert all(n.produtos[0].valor.situacao == OK for n in (a, b, c))
    assert "somando duas notas" in a.produtos[0].valor.motivo and "SISBAJUD" in c.produtos[0].valor.motivo


def test_itens_que_nao_somam_o_total_confirmado():
    n = nota(10, "R$ 100,00", "R$ 100,00", total=300.0)
    cruzar([n], [doc("comprovante_gastos", 8, "R$ 300,00")])
    assert all(p.valor.situacao == REVISAR and "não somam" in p.valor.motivo for p in n.produtos)


def test_sem_comprovante_nao_muda_nada():
    n = nota(10, "R$ 100,00", total=100.0, situacao=OK, motivo=None)
    assert cruzar([n], []) == [] and n.produtos[0].valor.situacao == OK
