const $ = (id) => document.getElementById(id);
const pedir = (msg) => chrome.runtime.sendMessage(msg);

async function atualizar() {
  chrome.action.setBadgeText({ text: "" });
  const s = await pedir({ tipo: "saude" });
  const st = $("status");
  if (!s.ok) {
    st.className = "status erro";
    st.textContent = "Serviço local desligado. Rode: python -m app (pasta servico).";
    return;
  }
  st.className = "status ok";
  st.textContent = s.dados.modelo_disponivel
    ? `Serviço ligado • modelo pronto • ${s.dados.na_fila} na fila`
    : "Serviço ligado, mas o Ollama não respondeu (só regras, sem nomes/itens da NF).";

  const l = await pedir({ tipo: "listar" });
  const fila = $("fila");
  fila.innerHTML = "";
  for (const p of (l.ok ? l.dados : []).slice(0, 15)) {
    const li = document.createElement("li");
    const nome = document.createElement("span");
    nome.textContent = p.numero_sei || "(lendo…)";
    const sit = document.createElement("span");
    sit.className = "sit " + p.situacao;
    sit.textContent = p.situacao.replace("_", " ");
    li.append(nome, sit);
    fila.append(li);
  }
  if (!fila.children.length) fila.innerHTML = "<li><small>Vazia</small></li>";
}

$("enviar").onclick = () => $("arquivo").click();
$("arquivo").onchange = async (ev) => {
  const f = ev.target.files[0];
  if (!f) return;
  const bytes = Array.from(new Uint8Array(await f.arrayBuffer()));
  const r = await pedir({ tipo: "enviarPdf", bytes, nome: f.name });
  $("status").className = "status " + (r.ok ? "ok" : "erro");
  $("status").textContent = r.ok ? `Enviado. Posição na fila: ${r.dados.posicao}` : r.erro;
  setTimeout(atualizar, 1500);
};

chrome.storage.local.get({ capturarDownloadsSei: true }).then((c) => ($("capturar").checked = c.capturarDownloadsSei));
$("capturar").onchange = (e) => chrome.storage.local.set({ capturarDownloadsSei: e.target.checked });
chrome.storage.local.get({ seiModoTeste: false }).then((c) => ($("modoTeste").checked = c.seiModoTeste));
$("modoTeste").onchange = (e) => chrome.storage.local.set({ seiModoTeste: e.target.checked });

atualizar();
setInterval(atualizar, 3000);
