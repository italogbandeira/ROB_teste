// Única parte da extensão que fala com o serviço local (127.0.0.1).
// Os scripts das páginas pedem por mensagem; assim o SICI e o SEI nunca acessam o serviço direto.

const PADRAO = { servico: "http://127.0.0.1:8765", token: "", capturarDownloadsSei: false, apagarPdfBaixado: true };

async function config() {
  const c = await chrome.storage.local.get(PADRAO);
  if (!/^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/.test(c.servico)) {
    throw new Error("O serviço precisa estar em 127.0.0.1");
  }
  return c;
}

async function chamar(caminho, opcoes = {}) {
  const c = await config();
  const r = await fetch(c.servico + caminho, {
    ...opcoes,
    headers: { ...(opcoes.headers || {}), ...(c.token ? { "X-Agente-Token": c.token } : {}) },
  });
  const corpo = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(corpo.detail || `Serviço respondeu ${r.status}`);
  return corpo;
}

async function enviarPdf(bytes, nome) {
  const form = new FormData();
  form.append("arquivo", new Blob([bytes], { type: "application/pdf" }), nome || "processo.pdf");
  const { lerTudo } = await chrome.storage.local.get({ lerTudo: false });
  return chamar("/processos" + (lerTudo ? "?tudo=1" : ""), { method: "POST", body: form });
}

chrome.runtime.onMessage.addListener((msg, _remetente, responder) => {
  (async () => {
    switch (msg.tipo) {
      case "saude":
        return chamar("/saude");
      case "listar":
        await apagarBaixadosLidos();
        return chamar("/processos");
      case "limpar": {
        const r = await chamar("/processos", { method: "DELETE" });
        await apagarBaixadosLidos();
        return r;
      }
      case "buscar":
        await apagarBaixadosLidos();
        return chamar("/processos/" + encodeURIComponent(msg.chave).replace(/%2F/g, "/"));
      case "validado": {
        const r = await chamar("/processos/" + encodeURIComponent(msg.chave).replace(/%2F/g, "/") + "/validado", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(msg.resumo || {}),
        });
        await apagarBaixadosLidos();
        return r;
      }
      case "anotarEscolhido": {
        // arquivo escolhido à mão: se for um PDF baixado do SEI, também é apagado depois da leitura
        const itens = await chrome.downloads.search({ state: "complete", orderBy: ["-endTime"], limit: 100 });
        const item = itens.find(
          (i) => nomeDe(i) === msg.nome && i.fileSize === msg.tamanho && /\/sei\//i.test(i.finalUrl || i.url)
        );
        if (item) await anotarBaixado(msg.id, item.id);
        return { anotado: Boolean(item) };
      }
      case "ultimoPdf": {
        const item = await ultimoPdf();
        if (!item) throw new Error("Nenhum PDF baixado encontrado. Gere o PDF no SEI primeiro.");
        if (!msg.enviar) return { nome: nomeDe(item), quando: item.endTime };
        return enviarItem(item);
      }
      default:
        throw new Error("Mensagem desconhecida");
    }
  })()
    .then((dados) => responder({ ok: true, dados }))
    .catch((e) => responder({ ok: false, erro: e.message }));
  return true; // resposta assíncrona
});

// Quando o servidor baixa o PDF do processo pelo botão do SEI, envia o arquivo ao serviço local.
chrome.downloads.onChanged.addListener(async (delta) => {
  if (delta.state?.current !== "complete") return;
  const c = await chrome.storage.local.get(PADRAO);
  if (!c.capturarDownloadsSei) return;
  const [item] = await chrome.downloads.search({ id: delta.id });
  if (!item) return;
  if (!ehPdf(item) || !/\/sei\//i.test(item.finalUrl || item.url)) return;
  try {
    const env = await enviarItem(item);
    await chrome.storage.session.set({ painelId: env.id }); // o painel lateral, se aberto, passa a mostrar este
    avisar("PDF enviado ao agente", `Na fila (posição ${env.posicao}). Abra o SICI quando terminar.`);
  } catch (e) {
    avisar("Não consegui enviar o PDF", e.message + ". Use o botão da extensão para enviar o arquivo.");
  }
});

// No SEI o endereço pode ser "controlador.php?acao=...&nome_arquivo=SEI_xxx.pdf": vale o tipo do arquivo
const ehPdf = (item) =>
  item.mime === "application/pdf" || /\.pdf$/i.test(item.filename) || /\.pdf(\b|$)/i.test(item.finalUrl || item.url);
function nomeDe(item) {
  const arquivo = item.filename.split(/[\\/]/).pop();
  if (/\.pdf$/i.test(arquivo)) return arquivo;
  const doEndereco = decodeURIComponent((item.finalUrl || item.url).split(/[?#]/)[0].split("/").pop() || "");
  return /\.pdf$/i.test(doEndereco) ? doEndereco : "processo.pdf";
}

async function ultimoPdf() {
  const itens = await chrome.downloads.search({ state: "complete", orderBy: ["-endTime"], limit: 30 });
  return itens.find((i) => ehPdf(i) && i.exists !== false) || null;
}

// Baixa de novo pelo mesmo endereço (com a sessão do SEI) e manda ao serviço local.
async function enviarItem(item) {
  const r = await fetch(item.finalUrl || item.url, { credentials: "include" });
  if (!r.ok) throw new Error(`Não consegui ler o PDF (${r.status}). Envie pelo botão "Enviar PDF do processo…"`);
  const env = await enviarPdf(await r.arrayBuffer(), nomeDe(item));
  if (/\/sei\//i.test(item.finalUrl || item.url)) await anotarBaixado(env.id, item.id);
  return env;
}

// ---------- apagar o PDF que ficou em Downloads ----------
// Só os PDFs vindos do SEI e enviados por aqui, e só depois que o agente terminou de ler
// (se der erro, o arquivo fica para tentar de novo).

let vez = Promise.resolve(); // uma alteração da lista por vez
const emOrdem = (fn) => (vez = vez.then(fn, fn));

function anotarBaixado(idProcesso, idDownload) {
  return emOrdem(async () => {
    const { baixados } = await chrome.storage.local.get({ baixados: {} });
    baixados[idProcesso] = idDownload;
    await chrome.storage.local.set({ baixados });
    chrome.alarms.create("apagar-baixados", { periodInMinutes: 1 });
  });
}

function apagarBaixadosLidos() {
  return emOrdem(async () => {
    const { baixados, apagarPdfBaixado } = await chrome.storage.local.get({ baixados: {}, apagarPdfBaixado: true });
    if (!apagarPdfBaixado || !Object.keys(baixados).length) return;
    const situacoes = new Map((await chamar("/processos")).map((p) => [p.id, p.situacao]));
    const pendente = (id) => ["na_fila", "processando"].includes(situacoes.get(id));
    for (const [idProcesso, idDownload] of Object.entries(baixados)) {
      // ausente na lista = já validado, limpo ou vencido
      if (pendente(idProcesso) || situacoes.get(idProcesso) === "erro") continue;
      // o mesmo arquivo pode ter sido enviado de novo e ainda estar na fila
      if (Object.entries(baixados).some(([outro, d]) => d === idDownload && pendente(outro))) continue;
      await chrome.downloads.removeFile(idDownload).catch(() => {}); // já apagado pelo usuário
      delete baixados[idProcesso];
    }
    await chrome.storage.local.set({ baixados });
    if (!Object.keys(baixados).length) await chrome.alarms.clear("apagar-baixados");
  }).catch(() => {}); // agente desligado: tenta na próxima
}

chrome.alarms.onAlarm.addListener((a) => {
  if (a.name === "apagar-baixados") apagarBaixadosLidos();
});

function avisar(titulo, texto) {
  chrome.action.setBadgeText({ text: "1" });
  chrome.action.setTitle({ title: `${titulo}: ${texto}` });
}
