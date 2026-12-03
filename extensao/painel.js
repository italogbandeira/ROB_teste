// Painel lateral: os dados do processo lido, na ordem das telas do SICI, para conferir e copiar à mão.
// Fica ao lado da aba do SICI sem entrar nela. Fala só com o agente em 127.0.0.1, não grava nada
// e escreve tudo como texto, nunca como HTML.
const $ = (id) => document.getElementById(id);

// POP 3.2.4: quem escolhe é a pessoa; o programa só faz a conta.
const PERCENTUAIS = [
  ["Escolha o percentual…", 0],
  ["80%: oncológico", 80],
  ["100%: incorporado", 100],
  ["100%: não incorporado, 210 salários mínimos/ano ou mais", 100],
  ["65%: não incorporado, mais de 7 e menos de 210 salários mínimos/ano", 65],
];
const SITUACOES = { conferido: "conferido", revisar: "revisar", vazio: "não achei" };

let atual = null;   // id do processo na tela
let geracao = 0;    // muda a cada troca de processo: descarta respostas atrasadas
let resultado = null;
let copiados = new Set();
let campos = [];    // { situacao, aba, linha } para os contadores
let relogio = null;

function criar(tag, classe, texto) {
  const el = document.createElement(tag);
  if (classe) el.className = classe;
  if (texto !== undefined) el.textContent = texto;
  if (tag === "button") el.type = "button";
  return el;
}

async function chamar(caminho, opcoes = {}) {
  const c = await chrome.storage.local.get({ servico: "http://127.0.0.1:8765", token: "" });
  if (!/^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/.test(c.servico)) throw new Error("O serviço precisa estar em 127.0.0.1");
  const r = await fetch(c.servico + caminho, {
    ...opcoes,
    headers: { ...(opcoes.headers || {}), ...(c.token ? { "X-Agente-Token": c.token } : {}) },
  });
  const corpo = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(corpo.detail || `Agente respondeu ${r.status}`), { status: r.status });
  return corpo;
}

// o nome é o da árvore do SEI: o PDF baixado é apagado depois da leitura
function onde(pagina) {
  const doc = [...(resultado.indice || [])].reverse().find((d) => d.inicio <= pagina);
  return doc ? `pág. ${pagina} do PDF · ${doc.titulo}, pág. ${pagina - doc.inicio + 1} dele` : `pág. ${pagina} do PDF`;
}

function botaoCopiar(chave, rotulo, texto) {
  const b = criar("button", "copiar", "⧉");
  const marcar = () => {
    b.classList.add("copiado");
    b.textContent = "✓";
  };
  b.title = "Copiar";
  b.setAttribute("aria-label", `Copiar ${rotulo}`);
  if (copiados.has(chave)) marcar();
  b.onclick = async () => {
    await navigator.clipboard.writeText(texto);
    copiados.add(chave);
    marcar();
  };
  return b;
}

// Uma linha por campo. Clicar no nome mostra o documento de origem e o motivo.
function linha(bloco, aba, rotulo, campo, { copia, manual, chave = rotulo, contar = true } = {}) {
  const achado = campo?.valor != null && campo.valor !== "";
  const situacao = manual || !achado ? "vazio" : campo.situacao;
  const l = criar("div", "linha");
  const abrir = criar("button", "abrir");
  const valor = criar("span", "valor", achado ? campo.valor : "preencher manualmente");
  const selo = criar("span", `sit ${situacao}`, manual || SITUACOES[situacao]);
  abrir.append(criar("span", "rotulo", rotulo), valor, selo);

  const detalhes = [];
  if (campo?.origem?.documento === "carimbo_sei") detalhes.push("carimbo do rodapé do SEI");
  else if (campo?.origem) {
    abrir.append(criar("span", "pag", `pág. ${campo.origem.pagina}`));
    detalhes.push(onde(campo.origem.pagina));
  }
  if (campo?.motivo) detalhes.push(campo.motivo);
  l.append(abrir, achado ? botaoCopiar(chave, rotulo, copia ?? campo.valor) : criar("span"));
  if (detalhes.length) {
    const d = criar("div", "detalhe", detalhes.join(" · "));
    d.hidden = true;
    l.append(d);
    abrir.setAttribute("aria-expanded", "false");
    abrir.onclick = () => {
      d.hidden = !d.hidden;
      abrir.setAttribute("aria-expanded", String(!d.hidden));
    };
  }
  bloco.append(l);
  if (contar && !manual) campos.push({ situacao, aba, linha: l });
}

function secao(painel, titulo) {
  const bloco = criar("div", "bloco");
  if (titulo) painel.append(criar("h2", "", titulo));
  painel.append(bloco);
  return bloco;
}

const semCifrao = (v) => (v || "").replace(/^R\$\s*/, "");
const centavos = (v) => Math.round(Number(semCifrao(v).replace(/\./g, "").replace(",", ".")) * 100);
const reais = (c) => (c / 100).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const dinheiro = (campo) => ({ copia: semCifrao(campo?.valor) });

function abaTriagem(p) {
  const { triagem } = resultado;
  const t = secao(p);
  for (const [rotulo, chave] of [
    ["CPF do autor", "cpf_autor"], ["Nome do autor", "nome_autor"], ["Nº SEI", "numero_sei"],
    ["Nº processo judicial", "numero_processo_judicial"], ["Requerido", "requerido"],
    ["Data de envio do SEI (PGE)", "data_envio_sei_pge"], ["Tipo de constrição", "tipo_constricao"],
  ]) linha(t, 0, rotulo, triagem[chave]);

  const itens = Object.entries(triagem.checklist || {});
  const achados = itens.filter(([, c]) => c.valor === "sim").length;
  // fechado por padrão: só abre quem for marcar o checklist no SICI (POP 3.2.2)
  const recolhido = criar("details");
  const lista = criar("div", "bloco");
  recolhido.append(criar("summary", "", `Checklist documental: ${achados} de ${itens.length} encontrados`), lista);
  p.append(recolhido);
  itens.sort((a, b) => (a[1].valor === "sim") - (b[1].valor === "sim")); // ausentes primeiro
  for (const [item, campo] of itens) {
    const tem = campo.valor === "sim";
    const l = criar("div", "linha");
    const texto = criar("div");
    texto.append(criar("span", "valor", `${tem ? "☑" : "☐"} ${item}`),
      criar("span", `sit ${tem ? "revisar" : "vazio"}`, tem ? "conferir" : "não achei"));
    if (tem && campo.origem) texto.append(criar("span", "rotulo", onde(campo.origem.pagina)));
    else texto.append(criar("span", "rotulo", "Confirme na árvore do SEI antes de dar como ausente"));
    l.append(texto, criar("span"));
    lista.append(l);
  }
}

function abaFarmaceutico(p) {
  const { farmaceutico } = resultado;
  const f = secao(p);
  linha(f, 1, "CID", farmaceutico.cid);
  linha(f, 1, "CRM", farmaceutico.crm);
  linha(f, 1, "Medicamento incorporado", null, { manual: "farmacêutico" });
  farmaceutico.produtos.forEach((prod, i) => {
    const b = secao(p, `Produto ${i + 1}`);
    for (const [rotulo, chave] of [["Produto", "produto"], ["Quantidade", "quantidade"], ["Unidade", "unidade"],
      ["Valor", "valor"], ["Data do custeio", "data_custeio"]])
      linha(b, 1, rotulo, prod[chave], { chave: `${i}.${chave}`, ...(chave === "valor" ? dinheiro(prod.valor) : {}) });
  });
  if (!farmaceutico.produtos.length)
    p.append(criar("div", "caixa", "Nenhum item de nota fiscal foi lido: preencha os produtos manualmente."));
}

function abaValores(p) {
  const { valores } = resultado;
  const v = secao(p);
  const soma = valores.soma_valor_despendido;
  for (const [ano, valor] of Object.entries(valores.consolidado_por_ano || {}))
    linha(v, 2, `Despendido em ${ano}`, { valor, situacao: soma.situacao }, { copia: semCifrao(valor), contar: false });
  linha(v, 2, "Soma do valor despendido", soma, dinheiro(soma));

  const select = criar("select");
  select.setAttribute("aria-label", "Percentual (POP 3.2.4)");
  PERCENTUAIS.forEach(([texto], i) => select.append(new Option(texto, i)));
  const solicitado = criar("div");
  v.append(select, solicitado);
  const calcular = () => {
    solicitado.textContent = "";
    copiados.delete("solicitado");
    const pct = PERCENTUAIS[select.value][1];
    const campo = !pct || !soma.valor
      ? { motivo: soma.valor ? "Escolha o percentual" : "Sem valor despendido lido" }
      : { valor: `R$ ${reais(Math.round((centavos(soma.valor) * pct) / 100))}`, situacao: "revisar",
          motivo: `${pct}% de ${soma.valor}, calculado pelo programa` };
    linha(solicitado, 2, "Valor a solicitar ao MS", campo,
      { chave: "solicitado", contar: false, ...dinheiro(campo) });
  };
  select.onchange = calcular;
  calcular();

  linha(secao(p, "Envio ao Ministério da Saúde (POP 3.3.1)"), 2, "Secretaria de destino", resultado.secretaria,
    { contar: false });
}

const ABAS = [["1 Triagem", abaTriagem], ["2 Farmacêutico", abaFarmaceutico], ["3 Valores", abaValores]];

function escolherAba(n) {
  [...$("abas").children].forEach((b, i) => b.setAttribute("aria-selected", String(i === n)));
  [...$("conteudo").querySelectorAll("[role=tabpanel]")].forEach((p, i) => (p.hidden = i !== n));
}

function contadores() {
  const caixa = $("contadores");
  caixa.textContent = "";
  for (const [situacao, nome] of [["conferido", "conferidos"], ["revisar", "para revisar"], ["vazio", "não achados"]]) {
    const dessa = campos.filter((c) => c.situacao === situacao);
    const b = criar("button", situacao);
    b.append(criar("b", "", String(dessa.length)), nome);
    let proximo = 0;
    // cada clique leva à pendência seguinte
    if (situacao !== "conferido" && dessa.length) b.onclick = () => {
      const alvo = dessa[proximo++ % dessa.length];
      escolherAba(alvo.aba);
      alvo.linha.scrollIntoView({ block: "center" });
      alvo.linha.classList.remove("destaque");
      void alvo.linha.offsetWidth; // reinicia a animação
      alvo.linha.classList.add("destaque");
    };
    caixa.append(b);
  }
}

function mostrar() {
  campos = [];
  $("conteudo").textContent = "";
  $("abas").textContent = "";
  $("processo").textContent = resultado.numero_sei || "";

  if (resultado.avisos?.length) {
    const caixa = criar("div", "caixa");
    for (const a of resultado.avisos) caixa.append(criar("div", "", a));
    $("conteudo").append(caixa);
  }
  // sem nenhum item do checklist, os campos vêm vazios: dizer o motivo em vez de parecer falha
  if (!Object.values(resultado.triagem.checklist || {}).some((c) => c.valor === "sim"))
    $("conteudo").append(criar("div", "caixa",
      "Não reconheci nenhum documento de ressarcimento neste PDF, por isso os campos estão vazios. " +
      "Confira se é o processo certo. Se for, os nomes dos documentos na árvore do SEI podem ser diferentes dos que conheço."));
  ABAS.forEach(([nome, montar], i) => {
    const b = criar("button", "", nome);
    b.setAttribute("role", "tab");
    b.onclick = () => escolherAba(i);
    $("abas").append(b);
    const painel = criar("section");
    painel.setAttribute("role", "tabpanel");
    $("conteudo").append(painel);
    montar(painel);
  });
  if (resultado.ignorados?.length) {
    const texto = resultado.ignorados.map((x) => `${x.titulo} (pág. ${x.paginas.join(", ")})`).join("; ");
    $("conteudo").append(criar("div", "caixa", `Documentos não analisados: ${texto}`));
  }
  contadores();
  escolherAba(0);
  $("contadores").hidden = $("abas").hidden = $("rodape").hidden = false;
}

function esvaziar(mensagem) {
  resultado = null;
  campos = [];
  copiados = new Set();
  $("conteudo").textContent = $("processo").textContent = "";
  $("contadores").hidden = $("abas").hidden = $("rodape").hidden = true;
  $("estado").textContent = mensagem;
}

// Acompanha a leitura. Depois de pronto continua olhando: se os dados forem apagados no agente, somem daqui.
async function acompanhar(minha) {
  clearTimeout(relogio);
  let espera = 4000;
  try {
    if (!atual) {
      const [recente] = await chamar("/processos"); // o mais novo vem primeiro
      if (minha !== geracao) return;
      if (recente) atual = recente.id;
      else esvaziar("Nenhum processo. Envie um PDF pelo ícone da extensão.");
    }
    if (atual) {
      const item = await chamar(`/processos/${encodeURIComponent(atual)}`);
      if (minha !== geracao) return;
      if (item.situacao === "pronto") {
        if (!resultado) {
          resultado = item.resultado;
          $("estado").textContent = "";
          mostrar();
        }
        espera = 10000;
      } else if (item.situacao === "erro") {
        esvaziar(`O agente não conseguiu ler o PDF: ${item.erro || "erro"}`);
      } else {
        esvaziar(`O agente está lendo o processo (${item.situacao.replace("_", " ")}). Pode levar alguns minutos.`);
      }
    }
  } catch (e) {
    if (minha !== geracao) return;
    if (e.status === 404) {
      atual = null;
      esvaziar("Os dados deste processo foram apagados do agente.");
      return; // espera um novo envio
    }
    $("estado").textContent = e.message === "Failed to fetch" ? "Agente desligado. Abra o atalho “Ligar agente SEI-SICI”." : e.message;
  }
  relogio = setTimeout(() => acompanhar(minha), espera);
}

function abrirProcesso(id) {
  atual = id || null;
  geracao++;
  esvaziar("Carregando…");
  acompanhar(geracao);
}

// Dois cliques: apaga de vez o resultado no agente.
let confirmar;
$("salvei").onclick = async () => {
  const b = $("salvei");
  const voltar = () => {
    clearTimeout(confirmar);
    delete b.dataset.confirmar;
    b.textContent = "Já salvei no SICI";
  };
  if (!b.dataset.confirmar) {
    b.dataset.confirmar = "1";
    b.textContent = "Clique de novo para apagar os dados do agente";
    confirmar = setTimeout(voltar, 5000);
    return;
  }
  voltar();
  try {
    await chamar(`/processos/${encodeURIComponent(atual)}/validado`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ copiados: copiados.size }),
    });
    atual = null;
    geracao++;
    clearTimeout(relogio);
    esvaziar("Pronto: os dados deste processo foram apagados do agente.");
  } catch (e) {
    $("estado").textContent = e.message;
  }
};

// Um novo envio (ou "painel" na fila) troca o processo mostrado.
chrome.storage.session.onChanged.addListener((m) => {
  if (m.painelId?.newValue) abrirProcesso(m.painelId.newValue);
});
chrome.storage.session.get({ painelId: null }).then(({ painelId }) => abrirProcesso(new URLSearchParams(location.search).get("id") || painelId));
