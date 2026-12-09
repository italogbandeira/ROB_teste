"""Memória de certo/errado: só contadores, sem valores (dados fictícios)."""
import pytest
from fastapi.testclient import TestClient

from app import memoria
from app.armazenamento import Armazenamento
from app.extrator import _cnj_escolhido
from app.main import criar_app
from app.modelos import Campo, Origem, Situacao

EXT = {"origin": "chrome-extension://abcdefghijklmnop"}
A = "0814846-70.2022.4.05.8300"   # tribunal 405, petição
B = "5022175-84.2019.4.04.0000"   # tribunal 404, decisão


def resultado(numero, doc, pagina=3):
    return {"triagem": {"numero_processo_judicial": {"valor": numero, "origem": {"documento": doc, "pagina": pagina}}},
            "farmaceutico": {"crm": {"valor": "1", "origem": {"documento": "laudo", "pagina": 1}},
                             "produtos": [{"produto": {"valor": "Keytruda 100 mg/4 mL"}}]}}


@pytest.fixture
def api(tmp_path):
    store = Armazenamento(tmp_path / "t.db")
    return TestClient(criar_app(store, modelo=None)), store


def novo(store, num, doc):
    import uuid
    id_ = uuid.uuid4().hex
    store.criar(id_)
    store.atualizar(id_, "pronto", numero_sei=f"S{id_[:6]}", resultado=resultado(num, doc))
    return id_


def votar(c, id_, campo, veredito, doc="decisao_judicial"):
    r = c.post(f"/processos/{id_}/avaliar", headers=EXT, json={"campo": campo, "situacao": "conferido",
               "documento": doc, "veredito": veredito})
    assert r.status_code == 200, r.text


def test_tracos_sem_valor():
    t = memoria.tracos("numero_processo_judicial", resultado(B, "decisao_judicial"))
    assert t == ["doc:decisao_judicial", "tr:404"] and B not in " ".join(t)
    assert memoria.tracos("cpf_autor", resultado(B, "x")) == []
    assert memoria.tracos("produto1.rename", resultado(B, "x")) == ["prod:keytruda mg"]


def test_aprende_e_desfaz(api):
    c, store = api
    ids = [novo(store, B, "decisao_judicial") for _ in range(4)]
    for i in ids:
        votar(c, i, "numero_processo_judicial", "errado")
    base = {(a, b): (x, y) for a, b, x, y in store.memoria_lista()}
    assert base[("numero_processo_judicial", "tr:404")] == (0, 4)
    votar(c, ids[0], "numero_processo_judicial", "certo")            # troca de opinião
    votar(c, ids[1], "numero_processo_judicial", None)               # desfaz
    base = {(a, b): (x, y) for a, b, x, y in store.memoria_lista()}
    assert base[("numero_processo_judicial", "tr:404")] == (1, 2)
    # nenhum valor foi gravado
    assert A not in str(store.memoria_lista()) and B not in str(store.memoria_lista())
    regras = c.get("/memoria", headers=EXT).json()
    assert any("tribunal 4.04" in r["regra"] for r in regras)
    assert c.delete("/memoria", headers=EXT).json()["apagados"] >= 1 and c.get("/memoria", headers=EXT).json() == []


def test_memoria_desempata_so_com_votos_suficientes(api):
    c, store = api
    memoria.usar(store)
    # os dois de tribunais diferentes de PE: sem memória vence o de PE (A); decisão (doc) vs petição
    a = Campo(valor=A, situacao=Situacao.CONFERIDO, origem=Origem(documento="peticao_inicial", pagina=2))
    b = Campo(valor=B, situacao=Situacao.CONFERIDO, origem=Origem(documento="decisao_judicial", pagina=1))
    assert _cnj_escolhido([b, a]).valor == A
    for _ in range(2):  # poucos votos não pesam
        store.memoria_somar("numero_processo_judicial", "tr:405", 0, 1)
    assert _cnj_escolhido([b, a]).valor == A
    store.memoria_somar("numero_processo_judicial", "tr:405", 0, 2)   # 4 errados no tribunal 405
    store.memoria_somar("numero_processo_judicial", "doc:peticao_inicial", 0, 4)
    escolhido = _cnj_escolhido([b, a])
    assert escolhido.valor == B and "marcou antes" in escolhido.motivo
    store.memoria_apagar()
    assert _cnj_escolhido([b, a]).valor == A
