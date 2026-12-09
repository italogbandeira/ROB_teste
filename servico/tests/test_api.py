import time

import pytest
from fastapi.testclient import TestClient

from app.armazenamento import Armazenamento
from app.llm import Ollama
from app.main import criar_app

EXT = {"origin": "chrome-extension://abcdefghijklmnop"}


@pytest.fixture
def cliente(tmp_path, modelo):
    app = criar_app(Armazenamento(tmp_path / "t.db"), modelo=modelo)
    return TestClient(app), app


def esperar(c, id_):
    for _ in range(100):
        r = c.get(f"/processos/{id_}", headers=EXT).json()
        if r["situacao"] in {"pronto", "erro"}:
            return r
        time.sleep(0.05)
    raise AssertionError("não terminou")


def test_bloqueia_sites(cliente):
    c, _ = cliente
    assert c.get("/saude", headers={"origin": "https://site-qualquer.com"}).status_code == 403
    assert c.get("/saude", headers=EXT).status_code == 200


def test_rejeita_nao_pdf(cliente):
    c, _ = cliente
    r = c.post("/processos", headers=EXT, files={"arquivo": ("x.pdf", b"nao sou pdf", "application/pdf")})
    assert r.status_code == 415


def test_fluxo_completo(cliente, pdf_digital, caso):
    c, app = cliente
    r = c.post("/processos", headers=EXT, files={"arquivo": ("p.pdf", pdf_digital, "application/pdf")})
    assert r.status_code == 202
    item = esperar(c, r.json()["id"])
    assert item["situacao"] == "pronto"
    # a extensão do SICI busca pelo nº SEI
    pelo_sei = c.get(f"/processos/{caso.numero_sei}", headers=EXT).json()
    assert pelo_sei["resultado"]["triagem"]["cpf_autor"]["valor"] == caso.cpf_autor
    # depois de salvo no SICI, o resultado é apagado e fica só a auditoria
    assert c.post(f"/processos/{caso.numero_sei}/validado", headers=EXT, json={"corrigidos": 1}).status_code == 200
    assert c.get(f"/processos/{caso.numero_sei}", headers=EXT).status_code == 404
    acoes = [a for (a,) in app.state.store._db.execute("SELECT acao FROM auditoria")]
    assert acoes == ["extraido", "validado"]


def test_limpar_fila_e_historico(cliente, pdf_digital):
    c, app = cliente
    for _ in range(3):
        c.post("/processos", headers=EXT, files={"arquivo": ("p.pdf", pdf_digital, "application/pdf")})
    assert c.delete("/processos", headers={"origin": "https://site-qualquer.com"}).status_code == 403
    r = c.delete("/processos", headers=EXT)
    assert r.status_code == 200 and r.json()["apagados"] == 3
    time.sleep(0.5)  # o que estava sendo lido termina, mas não volta para a lista
    assert c.get("/processos", headers=EXT).json() == []
    assert app.state.fila.qsize() == 0
    acoes = [a for (a,) in app.state.store._db.execute("SELECT acao FROM auditoria")]
    assert "limpeza" in acoes


def test_vencidos_somem_sem_reiniciar(cliente):
    c, app = cliente
    app.state.store.criar("velho")
    with app.state.store._db as db:
        db.execute("UPDATE processos SET criado_em = '2020-01-01T00:00:00+00:00'")
    assert c.get("/processos", headers=EXT).json() == []


def test_validado_apaga_envios_repetidos(cliente, pdf_digital, caso):
    c, _ = cliente
    for _ in range(2):
        r = c.post("/processos", headers=EXT, files={"arquivo": ("p.pdf", pdf_digital, "application/pdf")})
        esperar(c, r.json()["id"])
    assert c.post(f"/processos/{caso.numero_sei}/validado", headers=EXT, json={}).status_code == 200
    assert c.get("/processos", headers=EXT).json() == []


def test_pdf_grande_fica_na_memoria(cliente, monkeypatch):
    import tempfile

    def proibido(self):
        raise AssertionError("o envio foi gravado em disco")

    monkeypatch.setattr(tempfile.SpooledTemporaryFile, "rollover", proibido)
    c, _ = cliente
    grande = b"x" * (3 * 1024 * 1024)
    r = c.post("/processos", headers=EXT, files={"arquivo": ("x.pdf", grande, "application/pdf")})
    assert r.status_code == 415


def test_chat_sobre_processo_lido(cliente, pdf_digital, caso, monkeypatch):
    from app import perguntar

    monkeypatch.setattr(Ollama, "disponivel", lambda self: True)
    monkeypatch.setattr(perguntar, "gerar_resposta", lambda m, paginas, q, ant: iter(["CID ", "C71 (pág. 5)"]))
    c, app = cliente
    r = c.post("/processos", headers=EXT, files={"arquivo": ("p.pdf", pdf_digital, "application/pdf")})
    esperar(c, r.json()["id"])
    url = f"/processos/{caso.numero_sei}/perguntar"
    assert c.post(url, headers={"origin": "https://site.com"}, json={"pergunta": "CID?"}).status_code == 403
    r = c.post(url, headers=EXT, json={"pergunta": "Qual o CID?"})
    assert r.status_code == 200 and r.text == "CID C71 (pág. 5)" and r.headers["x-paginas"].startswith("1,2")
    # validar apaga também o texto da memória
    c.post(f"/processos/{caso.numero_sei}/validado", headers=EXT, json={})
    assert app.state.textos == {}
    assert c.post(url, headers=EXT, json={"pergunta": "CID?"}).status_code == 404


def test_ollama_so_local():
    with pytest.raises(ValueError):
        Ollama(url="http://10.0.0.5:11434")
    Ollama(url="http://127.0.0.1:11434")


def test_barra_dns_rebinding(cliente):
    c, _ = cliente
    assert c.get("/saude", headers={"host": "site-mau.com"}).status_code == 403
    assert c.get("/saude", headers={"host": "127.0.0.1:8765"}).status_code == 200
    assert c.get("/saude", headers={"host": "localhost:8765"}).status_code == 200


def test_token_obrigatorio_quando_configurado(tmp_path, modelo):
    c = TestClient(criar_app(Armazenamento(tmp_path / "t.db"), modelo=modelo, token="segredo-de-teste"))
    assert c.get("/saude", headers=EXT).status_code == 401
    assert c.get("/saude", headers={**EXT, "x-agente-token": "errado"}).status_code == 401
    assert c.get("/saude", headers={**EXT, "x-agente-token": "segredo-de-teste"}).status_code == 200
    assert c.get("/fichas/exportar", headers=EXT).status_code == 401 and c.delete("/memoria", headers=EXT).status_code == 401


def test_token_gerado_na_primeira_vez(tmp_path, monkeypatch):
    from app import main as principal
    monkeypatch.setattr(principal, "PASTA_DADOS", tmp_path)
    monkeypatch.setattr(principal, "TOKEN", "")
    primeiro = principal.carregar_token()
    assert len(primeiro) >= 32 and (tmp_path / "token.txt").read_text(encoding="utf-8") == primeiro
    assert principal.carregar_token() == primeiro   # estável nas próximas vezes
