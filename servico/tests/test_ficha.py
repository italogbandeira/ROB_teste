"""Ficha por campo, autoconferência e exportação, sem dado pessoal (dados fictícios)."""
import json
import uuid

from fastapi.testclient import TestClient

from app import autoconferencia, ficha
from app.armazenamento import Armazenamento
from app.main import criar_app
from app.modelos import Campo, Farmaceutico, Origem, Produto, Resultado, Situacao, Triagem, Valores

EXT = {"origin": "chrome-extension://abcdefghijklmnop"}
CNJ_FORA = "5022175-84.2019.4.04.0000"
CPF = "301.661.318-22"


def campo(valor, doc="laudo", pagina=4, sit=Situacao.CONFERIDO, motivo=None):
    return Campo(valor=valor, situacao=sit, origem=Origem(documento=doc, pagina=pagina), motivo=motivo)


def resultado():
    return Resultado(
        numero_sei="1234567890.000001/2024-11", documentos=[],
        triagem=Triagem(cpf_autor=campo(CPF), nome_autor=campo("JOSE DA SILVA"),
                        numero_processo_judicial=campo(CNJ_FORA, "decisao_judicial", 10),
                        requerido=campo("ESTADO")),
        farmaceutico=Farmaceutico(cid=campo("J44"), crm=campo("123456", sit=Situacao.CONFERIDO),
                                  produtos=[Produto(produto=campo("Keytruda 100 mg"), valor=campo("R$ 1.000,00"),
                                                    data_custeio=Campo())]),
        valores=Valores())


def test_autoconferencia_rebaixa_e_avisa():
    r = resultado()
    achados = autoconferencia.conferir(r)
    assert "numero_processo_judicial" in achados and r.triagem.numero_processo_judicial.situacao == Situacao.REVISAR
    assert "crm" in achados and "produto1.quantidade" in achados and "produto1.data_custeio" in achados
    assert any("fora de Pernambuco" in a for a in r.avisos)
    assert CNJ_FORA not in json.dumps(achados) + " ".join(r.avisos)  # nada de valor nas mensagens


def test_ficha_so_tem_molde():
    r = resultado()
    r.checagens = autoconferencia.conferir(r)
    r.triagem.cpf_autor.motivo = f"CPF {CPF} diferente"
    fichas = ficha.montar(r.model_dump(mode="json"))
    tudo = json.dumps(fichas, ensure_ascii=False)
    assert CPF not in tudo and CNJ_FORA not in tudo and "JOSE" not in tudo and "DA SILVA" not in tudo
    por = {f["campo"]: f for f in fichas}
    assert por["cpf_autor"]["molde"] == "###.###.###-##" and por["nome_autor"]["molde"] == "XXXX XX XXXXX"
    assert por["numero_processo_judicial"]["molde"] == "#######-##.####.#.##.####"
    assert por["numero_processo_judicial"]["documento"] == "decisao_judicial" and por["numero_processo_judicial"]["pagina"] == 10
    assert por["produto1.produto"]["molde"] == "Keytruda 100 mg"  # nome de remédio não identifica ninguém
    assert por["cpf_autor"]["motivo_agente"] == "CPF ###.###.###-## diferente"


def test_ciclo_completo_exporta_com_veredito(tmp_path):
    store = Armazenamento(tmp_path / "t.db")
    c = TestClient(criar_app(store, modelo=None))
    r = resultado()
    r.checagens = autoconferencia.conferir(r)
    id_ = uuid.uuid4().hex
    store.criar(id_)
    dados = r.model_dump(mode="json")
    store.atualizar(id_, "pronto", numero_sei="S1", resultado=dados)
    store.fichar(id_, ficha.montar(dados))
    ok = c.post(f"/processos/{id_}/avaliar", headers=EXT, json={
        "campo": "numero_processo_judicial", "situacao": "revisar", "documento": "decisao_judicial",
        "veredito": "errado", "motivo": "documento_errado"})
    assert ok.status_code == 200
    saida = c.get("/fichas/exportar", headers=EXT).json()
    f = next(x for x in saida["fichas"] if x["campo"] == "numero_processo_judicial")
    assert f["veredito"] == "errado" and f["motivo_voto"] == "documento_errado" and f["checagens"]
    assert CNJ_FORA not in json.dumps(saida) and CPF not in json.dumps(saida)
    assert c.delete("/fichas", headers=EXT).json()["apagados"] >= 1
    assert c.get("/fichas/exportar", headers=EXT).json()["fichas"] == []


def test_ao_concluir_grava_json_de_aprendizado(tmp_path):
    store = Armazenamento(tmp_path / "t.db")
    c = TestClient(criar_app(store, modelo=None))
    r = resultado()
    r.checagens = autoconferencia.conferir(r)
    id_ = uuid.uuid4().hex
    store.criar(id_)
    dados = r.model_dump(mode="json")
    store.atualizar(id_, "pronto", numero_sei="1234567890.000001/2024-11", resultado=dados)
    store.fichar(id_, ficha.montar(dados))
    c.post(f"/processos/{id_}/avaliar", headers=EXT, json={
        "campo": "cid", "situacao": "conferido", "documento": "laudo", "veredito": "certo"})
    assert c.post(f"/processos/{id_}/validado", headers=EXT, json={}).status_code == 200
    arquivos = list((tmp_path / "aprendizado").glob("*.json"))
    assert len(arquivos) == 1
    nome, texto = arquivos[0].name, arquivos[0].read_text(encoding="utf-8")
    assert id_[:8] in nome and "1234567890" not in nome + texto and CPF not in texto and CNJ_FORA not in texto
    assert json.loads(texto)["fichas"] and any(f["veredito"] == "certo" for f in json.loads(texto)["fichas"])


def test_nome_de_remedio_sem_numero_longo():
    r = resultado()
    r.farmaceutico.produtos[0].produto.valor = "Losartana 50 mg cod 7891234567"
    por = {f["campo"]: f for f in ficha.montar(r.model_dump(mode="json"))}
    assert por["produto1.produto"]["molde"] == "Losartana 50 mg cod #"
