"""Testa o preenchimento da extensão na página simulada do SICI, usando o Chrome instalado.

Os scripts da extensão (mapa-sici.js, sici.js) são injetados na página e o serviço local é
substituído pelo resultado do processo fictício. Pulado se não houver Playwright ou Chrome.
"""
import json
from pathlib import Path

import pytest

from app.main import processar_pdf

pytestmark = pytest.skip("SICI fora do fluxo por enquanto (content script removido do manifest)", allow_module_level=True)

RAIZ = Path(__file__).resolve().parents[2]
EXT = RAIZ / "extensao"
PAGINA = RAIZ / "ferramentas" / "sici-simulado" / "index.html"

sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def navegador():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch(channel="chrome", headless=True)
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"Chrome indisponível: {e}")
        yield b
        b.close()


def abrir_com_extensao(navegador, resultado):
    pagina = navegador.new_page()
    pagina.goto(PAGINA.as_uri())
    resposta = {"ok": True, "dados": {"situacao": "pronto", "resultado": resultado}}
    pagina.evaluate(
        """(resp) => {
            window.__pedidos = [];
            window.chrome = window.chrome || {};
            window.chrome.runtime = { sendMessage: async (m) => { window.__pedidos.push(m); return resp; } };
        }""",
        resposta,
    )
    pagina.add_style_tag(path=str(EXT / "sici.css"))
    pagina.add_script_tag(path=str(EXT / "mapa-sici.js"))
    pagina.add_script_tag(path=str(EXT / "sici.js"))
    return pagina


def valor(pagina, seletor):
    return pagina.eval_on_selector(
        seletor, "el => el.tagName === 'SELECT' ? el.options[el.selectedIndex].text : el.value"
    )


def test_preenche_sici_simulado(navegador, pdf_digital, caso, modelo):
    resultado = processar_pdf(pdf_digital, modelo)
    pagina = abrir_com_extensao(navegador, resultado)
    pagina.click("#agente-barra button >> nth=0")
    # espera o fim ("ok" ou "erro"); "info" é a mensagem de "Buscando…"
    pagina.wait_for_function("['ok', 'erro'].includes(document.querySelector('#agente-barra .agente-msg').dataset.tipo)")
    msg = pagina.inner_text("#agente-barra .agente-msg")

    assert pagina.evaluate("window.__pedidos[0]") == {"tipo": "buscar", "chave": caso.numero_sei}
    assert valor(pagina, "#cpf") == caso.cpf_autor
    assert valor(pagina, "#nome") == caso.nome_autor
    assert valor(pagina, "#judicial") == caso.numero_processo_judicial
    assert valor(pagina, "#requerido") == "UNIÃO"
    assert valor(pagina, "#envio") == caso.data_oficio_pge
    assert valor(pagina, "#constricao") == "BLOQUEIO"
    assert valor(pagina, "#cid").startswith("C71")
    assert valor(pagina, "#crm") == f"{caso.medico} - {caso.crm}"

    marcados = pagina.eval_on_selector_all(
        ".checks label", "ls => ls.filter(l => l.querySelector('input').checked).map(l => l.textContent.trim())"
    )
    assert set(marcados) == {"Ofício PGE", "Laudo Médico", "SISBAJUD", "Petição Inicial",
                             "Prescrição Médica", "Decisão Liminar", "Nota Fiscal"}

    linhas = pagina.eval_on_selector_all(
        "#produtos tr",
        """trs => trs.map(tr => [...tr.querySelectorAll('select, input:not([type=checkbox])')]
              .map(el => el.tagName === 'SELECT' ? el.options[el.selectedIndex].text : el.value))""",
    )
    assert linhas == [
        ["TEMOZOLOMIDA", "Selecione", "8", "Caixa(s)", "R$ 4.790,00", "20/04/2018"],
        ["ONDANSETRONA", "Selecione", "2", "Caixa(s)", "R$ 75,00", "20/04/2018"],
    ]

    # campos manuais ficam como estavam, e nada foi salvo
    assert valor(pagina, "#assessor") == "Selecione"
    assert valor(pagina, "#caju") == ""
    assert pagina.inner_text("#salvo") == ""
    assert pagina.eval_on_selector("#cpf", "el => el.classList.contains('agente-conferido')")
    assert pagina.eval_on_selector("#constricao", "el => el.classList.contains('agente-conferido')")
    assert "não encaixaram" not in msg, msg

    # "Já salvei no SICI" pede dois cliques e só envia contagens
    pagina.fill("#nome", "NOME CORRIGIDO")
    pagina.click("#agente-salvei")
    assert len(pagina.evaluate("window.__pedidos")) == 1
    pagina.click("#agente-salvei")
    pagina.wait_for_selector("#agente-salvei", state="hidden")
    pedido = pagina.evaluate("window.__pedidos[1]")
    assert pedido["tipo"] == "validado" and pedido["chave"] == caso.numero_sei
    assert pedido["resumo"]["corrigidos"] == 1
    assert all(isinstance(v, int) for v in pedido["resumo"].values())
    pagina.close()


def test_sem_resultado_avisa(navegador):
    pagina = navegador.new_page()
    pagina.goto(PAGINA.as_uri())
    pagina.evaluate("""() => { window.chrome = window.chrome || {};
        window.chrome.runtime = { sendMessage: async () => ({ ok: false, erro: 'Processo não encontrado' }) }; }""")
    pagina.add_script_tag(path=str(EXT / "mapa-sici.js"))
    pagina.add_script_tag(path=str(EXT / "sici.js"))
    pagina.click("#agente-barra button >> nth=0")
    pagina.wait_for_function("document.querySelector('#agente-barra .agente-msg').dataset.tipo === 'erro'")
    assert "Envie o PDF" in pagina.inner_text("#agente-barra .agente-msg")
    assert valor(pagina, "#cpf") == ""
    pagina.close()
