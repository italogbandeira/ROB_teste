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
  const endereco = item.finalUrl || item.url;
  // No SEI o endereço pode ser "controlador.php?acao=...&nome_arquivo=SEI_xxx.pdf": vale o tipo do arquivo
  const ehPdf = item.mime === "application/pdf" || /\.pdf$/i.test(item.filename) || /\.pdf(\b|$)/i.test(endereco);
  if (!ehPdf || !/\/sei\//i.test(endereco)) return;
  try {
    const r = await fetch(item.finalUrl || item.url, { credentials: "include" });
    const bytes = await r.arrayBuffer();
    const env = await enviarPdf(bytes, item.filename.split(/[\\/]/).pop());
    avisar("PDF enviado ao agente", `Na fila (posição ${env.posicao}). Abra o SICI quando terminar.`);
  } catch (e) {
    avisar("Não consegui enviar o PDF", e.message + ". Use o botão da extensão para enviar o arquivo.");
  }
});

function avisar(titulo, texto) {
  chrome.action.setBadgeText({ text: "1" });
  chrome.action.setTitle({ title: `${titulo}: ${texto}` });
}
