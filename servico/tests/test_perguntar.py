from app.pdf import Pagina
from app.perguntar import escolher_paginas


def test_processo_pequeno_vai_inteiro():
    paginas = [Pagina(1, "ofício", False), Pagina(2, "laudo médico", False)]
    assert escolher_paginas(paginas, "qual o CID?") == paginas


def test_processo_grande_escolhe_pela_pergunta():
    paginas = [Pagina(n, "despacho de encaminhamento " * 20, False) for n in range(1, 11)]
    paginas[6] = Pagina(7, "NOTA FISCAL valor total da medicação " * 10, False)
    usadas = escolher_paginas(paginas, "Qual o valor total da nota fiscal?", limite=1500)
    assert 7 in [p.numero for p in usadas]
    assert sum(len(p.texto) for p in usadas) <= 1500
