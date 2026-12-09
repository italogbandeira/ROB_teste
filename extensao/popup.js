const $ = (id) => document.getElementById(id);
const pedir = (msg) => chrome.runtime.sendMessage(msg);

let avisoAte = 0;
function avisar(classe, texto) {
  avisoAte = Date.now() + 8000;
  $("status").className = classe;
  $("status").textContent = texto;
}

// O painel lateral só abre em resposta a um clique; por isso a janela é descoberta de antemão.
let janela;
chrome.windows.getCurrent().then((w) => (janela = w.id));
async function abrirPainel(id) {
  const escolha = id ? chrome.storage.session.set({ painelId: id }) : null;
  try {
    const abertura = chrome.sidePanel.open({ windowId: janela }); // antes de qualquer espera
    await Promise.all([escolha, abertura]);
  } catch {
    await escolha;
    avisar("status ok", 'Enviado. Clique em "Abrir painel lateral".');
  }
}

let desenhada = "";
async function atualizar() {
  chrome.action.setBadgeText({ text: "" });
  const s = await pedir({ tipo: "saude" });
  const st = $("status");
  if (!s.ok) {
    st.className = "status erro";
    st.textContent = /token/i.test(s.erro || "")
      ? "O agente está ligado, mas pede o token. Abra Opções e cole o token do agente."
      : "Agente desligado. Abra o atalho “Ligar agente SEI-SICI”.";
    if (/token/i.test(s.erro || "")) $("opcoes").open = true;
    mostrarAndamento($("trabalho"), null);
    return;
  }
  if (Date.now() >= avisoAte) {
    st.className = "status ok";
    st.textContent = s.dados.modelo_disponivel
      ? `Serviço ligado • modelo pronto • ${s.dados.na_fila} na fila`
      : "Serviço ligado, mas o Ollama não respondeu (só regras, sem nomes/itens da NF).";
  }

  const l = await pedir({ tipo: "listar" });
  const { nomes } = await chrome.storage.session.get({ nomes: {} });
  const fila = $("fila");
  const itens = l.ok ? l.dados : [];
  mostrarAndamento($("trabalho"), itens.find((p) => p.situacao === "processando") || itens.find((p) => p.situacao === "na_fila"));
  const retrato = JSON.stringify([itens.map((p) => [p.id, p.situacao, p.numero_sei]), nomes]);
  if (retrato === desenhada) return;
  desenhada = retrato;
  fila.innerHTML = "";
  for (const p of (l.ok ? l.dados : []).slice(0, 15)) {
    const li = document.createElement("li");
    const nome = document.createElement("span");
    nome.className = "numero";
    nome.textContent = p.numero_sei || nomes[p.id] || "(lendo…)";
    nome.title = nomes[p.id] || "";
    const sit = document.createElement("span");
    sit.className = "sit " + p.situacao;
    sit.textContent = p.situacao.replace("_", " ");
    const cabeca = document.createElement("div");
    cabeca.className = "cabeca";
    cabeca.append(nome, sit);
    li.append(cabeca);
    if (p.situacao === "pronto") {
      const botoes = document.createElement("div");
      botoes.className = "botoes";
      const botao = (texto, acao) => {
        const b = document.createElement("button");
        b.type = "button";
        b.textContent = texto;
        b.onclick = acao;
        botoes.append(b);
      };
      botao("Painel", () => abrirPainel(p.id));
      botao("Conversar", () =>
        chrome.tabs.create({ url: chrome.runtime.getURL(`chat.html?id=${p.id}&sei=${encodeURIComponent(p.numero_sei || "")}`) }));
      li.append(botoes);
    }
    fila.append(li);
  }
  if (!fila.children.length) fila.innerHTML = "<li><small>Vazia</small></li>";
}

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
  avisar("status " + (r.ok ? "ok" : "erro"), r.ok ? `Fila e histórico apagados (${r.dados.apagados} itens).` : r.erro);
  setTimeout(atualizar, 2500);
};

$("painel").onclick = () => abrirPainel();
$("planilha").onclick = () => chrome.tabs.create({ url: chrome.runtime.getURL("planilha.html") });
$("enviar").onclick = () => $("arquivo").click();
// Envia direto da janela: passar o arquivo por mensagem estoura o limite em processos grandes.
async function enviarArquivo(f) {
  const c = await chrome.storage.local.get({ servico: "http://127.0.0.1:8765", token: "", lerTudo: false });
  if (!/^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/.test(c.servico)) throw new Error("O serviço precisa estar em 127.0.0.1");
  const form = new FormData();
  form.append("arquivo", f, f.name);
  const r = await fetch(c.servico + "/processos" + (c.lerTudo ? "?tudo=1" : ""), {
    method: "POST",
    headers: c.token ? { "X-Agente-Token": c.token } : {},
    body: form,
  });
  const corpo = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(corpo.detail || `Agente respondeu ${r.status}`);
  // nome do arquivo só na memória do navegador, para identificar a linha na fila
  const { nomes } = await chrome.storage.session.get({ nomes: {} });
  await chrome.storage.session.set({ nomes: { ...nomes, [corpo.id]: f.name } });
  await pedir({ tipo: "anotarEscolhido", id: corpo.id, nome: f.name, tamanho: f.size });
  return corpo;
}

$("arquivo").onchange = async (ev) => {
  const f = ev.target.files[0];
  if (!f) return;
  ev.target.value = ""; // permite escolher o mesmo arquivo de novo
  avisar("status", `Enviando ${f.name}…`);
  try {
    const env = await enviarArquivo(f);
    avisar("status ok", "Enviado. Os dados aparecem no painel lateral.");
    await abrirPainel(env.id);
  } catch (e) {
    avisar("status erro", e.message === "Failed to fetch" ? "Agente desligado. Abra o atalho “Ligar agente SEI-SICI”." : e.message);
  }
  setTimeout(atualizar, 2500);
};

chrome.storage.local.get({ lerTudo: false }).then((c) => ($("lerTudo").checked = c.lerTudo));
$("lerTudo").onchange = (e) => chrome.storage.local.set({ lerTudo: e.target.checked });
chrome.storage.local.get({ capturarDownloadsSei: false }).then((c) => ($("capturar").checked = c.capturarDownloadsSei));
$("capturar").onchange = (e) => chrome.storage.local.set({ capturarDownloadsSei: e.target.checked });
chrome.storage.local.get({ seiModoTeste: false }).then((c) => {
  $("modoTeste").checked = c.seiModoTeste;
  if (c.seiModoTeste) $("opcoes").open = true;
});
chrome.storage.local.get({ token: "" }).then((c) => ($("token").value = c.token));
$("token").onchange = async (e) => {
  await chrome.storage.local.set({ token: e.target.value.trim() });
  atualizar();
};
$("modoTeste").onchange = (e) => chrome.storage.local.set({ seiModoTeste: e.target.checked });

chrome.storage.local.get({ apagarPdfBaixado: true }).then((c) => ($("apagarPdf").checked = c.apagarPdfBaixado));
$("apagarPdf").onchange = (e) => chrome.storage.local.set({ apagarPdfBaixado: e.target.checked });

atualizar();
setInterval(atualizar, 3000);
