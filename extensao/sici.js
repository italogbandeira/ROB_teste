/* global MAPA_SICI */
// Preenche a tela do SICI com o resultado do agente. Só PREENCHE: nunca clica em salvar,
// avançar, assinar ou enviar. Cada campo fica destacado com a origem e o motivo.
(() => {
  const BOTOES_PROIBIDOS = /salvar|enviar|avan[cç]ar|assinar|concluir|finalizar|confirmar/i;

  const normalizar = (t) =>
    (t || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").replace(/\s+/g, " ").trim().toLowerCase();

  const pedir = (msg) => chrome.runtime.sendMessage(msg);

  // ---------- achar campos pelo rótulo ----------

  function elementosComTexto(texto) {
    const alvo = normalizar(texto);
    const achados = [];
    const andar = document.createTreeWalker(document.body, NodeFilter.SHOW_ELEMENT);
    for (let el = andar.currentNode; el; el = andar.nextNode()) {
      if (el.closest("#agente-barra")) continue;
      // só elementos cujo próprio texto (sem filhos com campos) é o rótulo
      if (el.querySelector("input, select, textarea")) continue;
      if (normalizar(el.textContent) === alvo) achados.push(el);
    }
    return achados;
  }

  function campoDoRotulo(rotulo, seletor = "input:not([type=hidden]), select, textarea") {
    // <label><input type=checkbox> Nota Fiscal</label>
    for (const l of document.querySelectorAll("label")) {
      if (normalizar(l.textContent) === normalizar(rotulo)) {
        const el = l.querySelector(seletor);
        if (el) return el;
      }
    }
    for (const r of elementosComTexto(rotulo)) {
      if (r.htmlFor) {
        const el = document.getElementById(r.htmlFor);
        if (el) return el;
      }
      // sobe até 4 níveis procurando o campo que acompanha o rótulo
      for (let c = r.parentElement, i = 0; c && i < 4; c = c.parentElement, i++) {
        const el = c.querySelector(seletor);
        if (el) return el;
      }
    }
    return null;
  }

  // ---------- escrever nos campos (funciona com Angular/React) ----------

  function escreverTexto(el, valor) {
    const data = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(valor);
    if (el.type === "date" && data) valor = `${data[3]}-${data[2]}-${data[1]}`;
    const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, valor);
    for (const ev of ["input", "change", "blur"]) el.dispatchEvent(new Event(ev, { bubbles: true }));
    return true;
  }

  function escolherOpcao(el, valor) {
    if (!(el instanceof HTMLSelectElement)) return escreverTexto(el, valor);
    const bruto = normalizar(valor);
    const alvo = normalizar(MAPA_SICI.sinonimos[bruto.toUpperCase()] || bruto);
    const opcoes = [...el.options].filter((o) => o.value !== "");
    const op =
      opcoes.find((o) => normalizar(o.text) === alvo) ||
      opcoes.find((o) => normalizar(o.text).startsWith(alvo)) ||
      opcoes.find((o) => alvo && normalizar(o.text).includes(alvo)) ||
      opcoes.find((o) => alvo.includes(normalizar(o.text)) && normalizar(o.text).length > 2);
    if (!op) return false;
    el.value = op.value;
    el.dispatchEvent(new Event("change", { bubbles: true }));
    return true;
  }

  function marcar(el, ligado) {
    if (el.checked !== ligado) el.click(); // click dispara os eventos do framework
    return true;
  }

  // ---------- destaque ----------

  function destacar(el, campo, extra) {
    el.classList.remove("agente-conferido", "agente-revisar", "agente-falhou");
    const classe = extra === "falhou" ? "agente-falhou" : campo.situacao === "conferido" ? "agente-conferido" : "agente-revisar";
    el.classList.add(classe);
    const partes = [];
    if (campo.origem) partes.push(`Origem: ${campo.origem.documento.replace(/_/g, " ")}, pág. ${campo.origem.pagina}`);
    if (campo.motivo) partes.push(campo.motivo);
    if (extra === "falhou") partes.push(`Valor do agente: "${campo.valor}" (não encontrei essa opção na lista)`);
    el.title = "Agente: " + (partes.join(" • ") || "conferido");
  }

  function aplicar(el, campo, tipo, contagem) {
    if (!el || !campo || campo.valor == null || campo.situacao === "vazio") return;
    const ok =
      tipo === "marcar" ? marcar(el, campo.valor === "sim")
      : tipo === "lista" ? escolherOpcao(el, campo.valor)
      : escreverTexto(el, campo.valor);
    destacar(el, campo, ok ? null : "falhou");
    if (ok) preenchidos.set(el, valorAtual(el));
    contagem[ok ? (campo.situacao === "conferido" ? "conferidos" : "revisar") : "falhou"]++;
  }

  // ---------- preenchimento ----------

  const preenchidos = new Map(); // campo -> valor deixado pelo agente (para contar correções)
  const valorAtual = (el) => (el.type === "checkbox" ? String(el.checked) : el.value);
  let ultimo = null; // { sei, conferidos, revisar, falhou }

  function numeroSeiDaTela() {
    const el = campoDoRotulo("Nº SEI");
    const texto = el ? el.value : (elementosComTexto("Nº SEI")[0]?.parentElement?.textContent || "");
    const m = (texto || document.body.innerText).match(/\d{10}\.\d{6}\/\d{4}-\d{2}/);
    return m ? m[0] : null;
  }

  async function preencher() {
    const sei = numeroSeiDaTela();
    if (!sei) return mostrar("Não achei o Nº SEI nesta tela.", "erro");
    mostrar(`Buscando o resultado do processo ${sei}…`);
    const r = await pedir({ tipo: "buscar", chave: sei });
    if (!r.ok) return mostrar(`${r.erro}. Envie o PDF deste processo pela extensão primeiro.`, "erro");
    if (r.dados.situacao !== "pronto") return mostrar(`O agente ainda está ${r.dados.situacao.replace("_", " ")}. Tente em instantes.`);

    const res = r.dados.resultado;
    const c = { conferidos: 0, revisar: 0, falhou: 0 };
    preenchidos.clear();

    for (const m of MAPA_SICI.triagem) aplicar(campoDoRotulo(m.rotulo), res.triagem[m.chave], m.tipo, c);
    for (const m of MAPA_SICI.farmaceutico) aplicar(campoDoRotulo(m.rotulo), res.farmaceutico[m.chave], m.tipo, c);
    for (const [rotulo, campo] of Object.entries(res.triagem.checklist || {})) {
      if (campo.valor === "sim") aplicar(campoDoRotulo(rotulo, "input[type=checkbox]"), campo, "marcar", c);
    }
    await preencherProdutos(res.farmaceutico.produtos || [], c);

    const avisos = (res.avisos || []).length ? ` Avisos: ${res.avisos.join(" | ")}` : "";
    const destino = res.secretaria?.valor ? ` Destino no MS: ${res.secretaria.valor}. ${res.secretaria.motivo}.` : "";
    mostrar(
      `Preenchido: ${c.conferidos} conferidos (verde), ${c.revisar} para revisar (amarelo)` +
        (c.falhou ? `, ${c.falhou} não encaixaram (vermelho)` : "") +
        `. Passe o mouse sobre um campo para ver a origem. Confira e salve você mesmo.${destino}${avisos}`,
      c.falhou ? "erro" : "ok"
    );
    ultimo = { sei, ...c };
    botaoSalvei(true);
  }

  // Depois que o servidor salvou no SICI: apaga o resultado do agente e registra só contagens.
  async function validar() {
    const b = document.getElementById("agente-salvei");
    if (!b.dataset.confirmar) {
      b.dataset.confirmar = "1";
      b.textContent = "Clique de novo para apagar os dados do agente";
      setTimeout(() => b.dataset.confirmar && botaoSalvei(true), 5000);
      return;
    }
    const { sei, ...contagem } = ultimo;
    const corrigidos = [...preenchidos].filter(([el, v]) => el.isConnected && valorAtual(el) !== v).length;
    const r = await pedir({ tipo: "validado", chave: sei, resumo: { ...contagem, corrigidos } });
    if (!r.ok) return mostrar(r.erro, "erro");
    botaoSalvei(false);
    mostrar(`Pronto: os dados do processo ${sei} foram apagados do agente.`, "ok");
  }

  function botaoSalvei(visivel) {
    const b = document.getElementById("agente-salvei");
    b.hidden = !visivel;
    delete b.dataset.confirmar;
    b.textContent = "Já salvei no SICI";
  }

  async function preencherProdutos(produtos, c) {
    const P = MAPA_SICI.produtos;
    const linhas = () => [...document.querySelectorAll(P.linha)].filter((l) => l.querySelector("input, select"));
    for (let i = 0; i < produtos.length; i++) {
      if (linhas().length <= i) {
        const botao = [...document.querySelectorAll("button")].find((b) => normalizar(b.textContent).includes(normalizar(P.botaoAdicionar)));
        if (!botao || BOTOES_PROIBIDOS.test(botao.textContent)) break;
        botao.click();
        await new Promise((ok) => setTimeout(ok, 300));
      }
      const linha = linhas()[i];
      if (!linha) break;
      const campos = [...linha.querySelectorAll("input:not([type=checkbox]):not([type=hidden]), select, textarea")];
      P.colunas.forEach((col, j) => {
        const el = linha.querySelector(`[data-coluna="${col.chave}"]`) || campos[j];
        aplicar(el, produtos[i][col.chave], col.tipo, c);
      });
    }
  }

  // ---------- barra do agente ----------

  function mostrar(texto, tipo = "info") {
    const msg = document.querySelector("#agente-barra .agente-msg");
    msg.textContent = texto;
    msg.dataset.tipo = tipo;
  }

  function criarBarra() {
    if (document.getElementById("agente-barra")) return;
    const barra = document.createElement("div");
    barra.id = "agente-barra";
    const botao = document.createElement("button");
    botao.type = "button";
    botao.textContent = "Preencher com o agente";
    botao.onclick = () => preencher().catch((e) => mostrar(e.message, "erro"));
    const msg = document.createElement("span");
    msg.className = "agente-msg";
    msg.textContent = "Rascunho: o agente só preenche. Quem confere e salva é você.";
    const salvei = document.createElement("button");
    salvei.type = "button";
    salvei.id = "agente-salvei";
    salvei.hidden = true;
    salvei.textContent = "Já salvei no SICI";
    salvei.onclick = () => validar().catch((e) => mostrar(e.message, "erro"));
    barra.append(botao, salvei, msg);
    document.body.append(barra);
  }

  criarBarra();
})();
