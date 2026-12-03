// No SEI: botão "Gerar PDF do processo". Só gera o arquivo; quem manda ao agente é o usuário.
// Faz só o que o servidor faria: abre "Gerar Arquivo PDF do Processo", marca todos os documentos
// e clica em "Gerar". (Com a opção de envio automático ligada, o background.js envia o download.)
// Não altera nada no processo: não assina, não envia, não tramita.
(() => {
  if (window.top !== window) return; // só no quadro principal

  const esperar = (ms) => new Promise((ok) => setTimeout(ok, ms));
  const normalizar = (t) =>
    (t || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").replace(/\s+/g, " ").trim().toLowerCase();

  // O SEI mostra a barra de ícones e a tela de gerar PDF dentro do quadro "ifrVisualizacao".
  function documentos() {
    const docs = [document];
    for (const f of document.querySelectorAll("iframe")) {
      try {
        if (f.contentDocument) docs.push(f.contentDocument);
      } catch (_) {
        /* quadro de outro site: ignora */
      }
    }
    return docs;
  }

  function acharLinkPdf() {
    for (const d of documentos()) {
      const link =
        d.querySelector('a[href*="procedimento_gerar_pdf"]') ||
        d.querySelector('img[title*="Gerar Arquivo PDF" i], img[alt*="Gerar Arquivo PDF" i]')?.closest("a") ||
        [...d.querySelectorAll("a[title]")].find((a) => /gerar arquivo pdf/i.test(a.title));
      if (link) return link;
    }
    return null;
  }

  function acharBotaoGerar() {
    for (const d of documentos()) {
      const b = [...d.querySelectorAll('button, input[type="submit"], input[type="button"]')].find(
        (el) => normalizar(el.value || el.textContent) === "gerar"
      );
      if (b) return { doc: d, botao: b };
    }
    return null;
  }

  async function aguardar(fn, segundos = 20) {
    for (let i = 0; i < segundos * 4; i++) {
      const r = fn();
      if (r) return r;
      await esperar(250);
    }
    return null;
  }

  const rotuloDe = (doc, r) =>
    normalizar(r.closest("label")?.textContent || (r.id && doc.querySelector(`label[for="${r.id}"]`)?.textContent) || "");

  // SEI real: opções "Todos os documentos disponíveis" / "Todos exceto selecionados" / "Apenas selecionados"
  function opcaoTodos(doc) {
    const radios = [...doc.querySelectorAll('input[type="radio"]')];
    return (
      radios.find((r) => rotuloDe(doc, r).startsWith("todos os documentos")) ||
      radios.find((r) => rotuloDe(doc, r).includes("todos") && !rotuloDe(doc, r).includes("exceto"))
    );
  }

  function marcarTodos(doc) {
    const todos = opcaoTodos(doc);
    if (todos) {
      todos.click();
      return todos.checked ? "todos" : 0;
    }
    // sem a opção "todos": marca as caixas de cada documento
    let n = 0;
    for (const c of doc.querySelectorAll('table input[type="checkbox"]')) {
      if (!c.disabled && !c.checked) c.click();
      if (c.checked) n++;
    }
    return n;
  }

  async function lerProcesso() {
    const link = acharLinkPdf();
    if (!link) return mostrar('Não achei o ícone "Gerar Arquivo PDF do Processo". Abra um processo primeiro.', "erro");
    mostrar("Abrindo a tela de gerar PDF…");
    link.click();

    const alvo = await aguardar(acharBotaoGerar);
    if (!alvo) return mostrar('A tela "Gerar PDF" não abriu. Clique no ícone de PDF e depois em "Gerar".', "erro");
    const { seiModoTeste } = await chrome.storage.local.get({ seiModoTeste: false });
    if (seiModoTeste) {
      // Só confere a tela: não marca, não gera, não baixa nada.
      const caixas = alvo.doc.querySelectorAll('table input[type="checkbox"]').length;
      const todos = opcaoTodos(alvo.doc);
      mostrar(
        `MODO TESTE (nada foi gerado): achei a tela Gerar PDF e o botão "${(alvo.botao.value || alvo.botao.textContent).trim()}". ` +
          (todos ? `Vou usar a opção "${rotuloDe(alvo.doc, todos)}".` : `Sem opção "todos": marcaria ${caixas} caixas.`) +
          " Pode clicar em Fechar no SEI.",
        todos || caixas ? "ok" : "erro"
      );
      return;
    }
    const n = marcarTodos(alvo.doc);
    if (!n) return mostrar('Não consegui escolher os documentos. Marque "Todos os documentos disponíveis" e clique em Gerar.', "erro");
    mostrar(`Gerando o PDF com ${n === "todos" ? "todos os" : n} documentos… O SEI pode demorar em processos grandes.`);
    alvo.botao.click();
    const { capturarDownloadsSei } = await chrome.storage.local.get({ capturarDownloadsSei: false });
    mostrar(
      capturarDownloadsSei
        ? "PDF solicitado. Quando o download terminar, a extensão envia ao agente (veja a fila no ícone)."
        : 'PDF solicitado. Quando o download terminar, clique no ícone da extensão e em "Enviar PDF ao agente".',
      "ok"
    );
  }

  function mostrar(texto, tipo = "info") {
    const msg = document.querySelector("#agente-barra .agente-msg");
    if (!msg) return;
    msg.textContent = texto;
    msg.dataset.tipo = tipo;
  }

  function criarBarra() {
    if (document.getElementById("agente-barra")) return;
    const barra = document.createElement("div");
    barra.id = "agente-barra";
    const botao = document.createElement("button");
    botao.type = "button";
    botao.textContent = "Gerar PDF do processo";
    botao.onclick = () => lerProcesso().catch((e) => mostrar(e.message, "erro"));
    const msg = document.createElement("span");
    msg.className = "agente-msg";
    msg.textContent = "Junta todos os documentos num PDF e baixa. Depois envie pela extensão.";
    barra.append(botao, msg);
    document.body.append(barra);
  }

  // só aparece em páginas de processo (com a árvore de documentos ou a barra de ícones)
  if (document.querySelector("#ifrArvore, #ifrVisualizacao") || acharLinkPdf()) criarBarra();
})();
