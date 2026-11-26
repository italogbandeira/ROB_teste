const $ = (id) => document.getElementById(id);
const pedir = (msg) => chrome.runtime.sendMessage(msg);

async function atualizar() {
  chrome.action.setBadgeText({ text: "" });
  const s = await pedir({ tipo: "saude" });
  const st = $("status");
  if (!s.ok) {
    st.className = "status erro";
    st.textContent = "Agente desligado. Na pasta ROB, rode .\\iniciar.ps1";
    $("ultimo").disabled = true;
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
    const dir = document.createElement("span");
    dir.className = "dir";
    dir.append(sit);
    if (p.situacao === "pronto" && SICI) {
      const a = document.createElement("a");
      a.href = "#";
      a.textContent = "abrir SICI";
      a.onclick = () => chrome.tabs.create({ url: SICI });
      dir.append(a);
    }
    li.append(nome, dir);
    fila.append(li);
  }
  if (!fila.children.length) fila.innerHTML = "<li><small>Vazia</small></li>";
}

// Enquanto não temos acesso ao SICI real, o link abre o SICI simulado.
const SICI = "http://127.0.0.1:8080/sici-simulado/";

async function mostrarUltimo() {
  const r = await pedir({ tipo: "ultimoPdf" });
  $("ultimoNome").textContent = r.ok
    ? `${r.dados.nome} (baixado ${new Date(r.dados.quando).toLocaleString("pt-BR")})`
    : r.erro;
  if (!r.ok) $("ultimo").disabled = true;
}

$("ultimo").onclick = async () => {
  $("ultimo").disabled = true;
  $("status").className = "status";
  $("status").textContent = "Enviando…";
  const r = await pedir({ tipo: "ultimoPdf", enviar: true });
  $("status").className = "status " + (r.ok ? "ok" : "erro");
  $("status").textContent = r.ok ? `Enviado. Posição na fila: ${r.dados.posicao}. Acompanhe abaixo.` : r.erro;
  setTimeout(() => ($("ultimo").disabled = false), 3000);
  setTimeout(atualizar, 1500);
};

// Pede um segundo clique para confirmar (o confirm() pode fechar o popup).
let limparTimer;
$("limpar").onclick = async () => {
  const b = $("limpar");
  if (!b.classList.contains("confirmar")) {
    b.classList.add("confirmar");
    b.textContent = "Clique de novo para apagar tudo";
    limparTimer = setTimeout(() => {
      b.classList.remove("confirmar");
      b.textContent = "Limpar fila e histórico";
    }, 4000);
    return;
  }
  clearTimeout(limparTimer);
  b.classList.remove("confirmar");
  b.textContent = "Limpar fila e histórico";
  const r = await pedir({ tipo: "limpar" });
  $("status").className = "status " + (r.ok ? "ok" : "erro");
  $("status").textContent = r.ok ? `Fila e histórico apagados (${r.dados.apagados} itens).` : r.erro;
  setTimeout(atualizar, 2500);
};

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

chrome.storage.local.get({ apagarPdfBaixado: true }).then((c) => ($("apagarPdf").checked = c.apagarPdfBaixado));
$("apagarPdf").onchange = (e) => chrome.storage.local.set({ apagarPdfBaixado: e.target.checked });

mostrarUltimo();
atualizar();
setInterval(atualizar, 3000);
