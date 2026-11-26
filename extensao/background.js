// Única parte da extensão que fala com o serviço local (127.0.0.1).
// Os scripts das páginas pedem por mensagem; assim o SICI e o SEI nunca acessam o serviço direto.

const PADRAO = { servico: "http://127.0.0.1:8765", token: "", capturarDownloadsSei: true };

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
  return chamar("/processos", { method: "POST", body: form });
}

chrome.runtime.onMessage.addListener((msg, _remetente, responder) => {
  (async () => {
    switch (msg.tipo) {
      case "saude":
        return chamar("/saude");
      case "listar":
        return chamar("/processos");
      case "limpar":
        return chamar("/processos", { method: "DELETE" });
      case "buscar":
        return chamar("/processos/" + encodeURIComponent(msg.chave).replace(/%2F/g, "/"));
      case "validado":
        return chamar("/processos/" + encodeURIComponent(msg.chave).replace(/%2F/g, "/") + "/validado", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(msg.resumo || {}),
        });
      case "enviarPdf":
        return enviarPdf(new Uint8Array(msg.bytes), msg.nome);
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
  return enviarPdf(await r.arrayBuffer(), nomeDe(item));
}

function avisar(titulo, texto) {
  chrome.action.setBadgeText({ text: "1" });
  chrome.action.setTitle({ title: `${titulo}: ${texto}` });
}
