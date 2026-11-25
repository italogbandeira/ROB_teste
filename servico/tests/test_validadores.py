from app import validadores as v


def test_cpf():
    assert v.cpf_valido("529.982.247-25")
    assert not v.cpf_valido("529.982.247-24")
    assert not v.cpf_valido("111.111.111-11")


def test_cnpj():
    assert v.cnpj_valido("11.222.333/0001-81")
    assert not v.cnpj_valido("11.222.333/0001-80")


def test_cnj():
    # número no formato CNJ com dígito correto (mod 97)
    assert v.cnj_valido("0000154-78.2018.8.17.8201")
    assert not v.cnj_valido("0000154-79.2018.8.17.8201")


def test_numero_sei_cid_data():
    assert v.numero_sei_valido("3700001022.003821/2025-24")
    assert not v.numero_sei_valido("3700001022003821/2025")
    assert v.cid_valido("C71") and v.cid_valido("c71.1") and not v.cid_valido("71C")
    assert v.data_valida("20/04/2018") and not v.data_valida("31/02/2020") and not v.data_valida("01/01/2999")


def test_valores():
    assert v.ler_valor("R$ 4.790,00") == 4790.0
    assert v.ler_valor("37.5") == 37.5
    assert v.formatar_valor(4865.0) == "R$ 4.865,00"
