"""Busca dos trechos que respondem a pergunta (conteúdo fictício)."""
import pytest

from app.busca import escolher_paginas, paginas_citadas
from app.extrator import RE_CID
from app.pdf import Pagina

# páginas que repetem as palavras da pergunta sem ter a resposta
ISCA = "O laudo médico informado pelo médico segue anexo ao laudo médico. " * 25
CHEIO = "Encaminhem-se os autos para as providências cabíveis no prazo regimental. " * 30


def processo(alvos: dict[int, str]) -> list[Pagina]:
    return [Pagina(n, alvos.get(n, ISCA if n % 2 else CHEIO), False) for n in range(1, 41)]


@pytest.mark.parametrize("pergunta,trecho", [
    ("Qual o CID informado no laudo médico?", "Hipótese: CID:10 C50"),
    ("Qual o CRM do médico?", "Assinado. CRM-PE 12345"),
    ("Qual a recorrência que o paciente aplica?", "Aplicar 1 ampola a cada 21 dias"),
    ("Qual o valor bloqueado?", "Quantia constrita: R$ 1.234,56"),
])
def test_acha_o_trecho_que_tem_a_cara_da_resposta(pergunta, trecho):
    # a resposta fica no fim de uma página longa
    usadas = escolher_paginas(processo({24: CHEIO + "\n" + trecho}), pergunta)
    achada = next(p for p in usadas if p.numero == 24)
    assert trecho in achada.texto
    assert sum(len(p.texto) for p in usadas) <= 9000 + 7 * len(usadas)


def test_pagina_citada_vai_sozinha():
    assert [p.numero for p in escolher_paginas(processo({}), "veja a página 24, acho que o CID está lá")] == [24]
    assert paginas_citadas("pág. 3 e 5, páginas 10, 11") == [3, 5, 10, 11]
    assert paginas_citadas("qual o valor de 2 caixas?") == []


def test_pergunta_de_continuacao_usa_o_assunto_anterior():
    usadas = escolher_paginas(processo({24: CHEIO + "\nCID-10: C50"}), "consulte as outras então",
                              anterior="Qual o CID informado no laudo médico?")
    assert 24 in [p.numero for p in usadas]


@pytest.mark.parametrize("texto", ["CID:10 C50", "CID 10: C50", "CID-10: C50", "CID10 C50", "CID: C50", "CID C50"])
def test_extracao_reconhece_formas_de_escrever_o_cid(texto):
    assert RE_CID.search(texto).group(1) == "C50"
