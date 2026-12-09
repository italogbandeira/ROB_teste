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
let campos = [];    // { situacao, linha } para a faixa de pendências
let relogio = null;
let avaliacoes = {}; // campo -> { veredito, motivo } marcados neste processo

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

// Certo ou errado, para saber onde o agente falha. Vai só o nome do campo, nunca o valor.
// `lista`: pergunta sobre a lista de produtos, com textos próprios e um só motivo.
function marcacao(campoId, situacao, documento, lista = false) {
  const caixa = criar("div", "avaliar");
  const gravar = async (veredito, motivo = null) => {
    try {
      await chamar(`/processos/${encodeURIComponent(atual)}/avaliar`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ campo: campoId, situacao, documento, veredito, motivo }),
      });
      if (veredito) avaliacoes[campoId] = { veredito, motivo };
      else delete avaliacoes[campoId];
      $("estado").textContent = "";
      desenhar();
    } catch (e) {
      $("estado").textContent = `Não consegui gravar a avaliação: ${e.message}`;
    }
  };
  const botao = (texto, marcado, classe, veredito, motivo) => {
    const b = criar("button", classe, texto);
    b.setAttribute("aria-pressed", String(marcado));
    b.onclick = () => gravar(marcado ? null : veredito, motivo); // clicar de novo desfaz
    caixa.append(b);
  };
  const desenhar = () => {
    const feita = avaliacoes[campoId] || {};
    const vazio = situacao === "vazio";
    caixa.textContent = "";
    const [certo, errado, porque] = lista ? ["✓ Completa", "✗ Faltou produto", "faltou_item"]
      : vazio ? ["Não tem mesmo", "✗ Está no processo", "nao_achou"]
        : ["✓ Certo", "✗ Errado", "valor_errado"];
    botao(certo, feita.veredito === "certo", "sim", "certo", null);
    botao(errado, feita.veredito === "errado", "nao", "errado", porque);
    if (!vazio && !lista && feita.veredito === "errado") {
      for (const [motivo, texto] of [["valor_errado", "valor errado"], ["documento_errado", "documento errado"]]) {
        const b = criar("button", "motivo", texto);
        b.setAttribute("aria-pressed", String(feita.motivo === motivo));
        b.onclick = () => gravar("errado", motivo);
        caixa.append(b);
      }
    }
  };
  desenhar();
  return caixa;
}

// O placar junta todos os processos já avaliados; não tem nenhum dado deles.
function quadroPlacar() {
  const quadro = criar("details", "placar");
  const texto = criar("pre");
  const copiar = criar("button", "", "Copiar placar");
  copiar.onclick = async () => {
    await navigator.clipboard.writeText(texto.textContent);
    copiar.textContent = "Copiado";
  };
  const aprendido = criar("pre", "aprendido");
  const esquecer = criar("button", "", "Esquecer o que aprendeu");
  let esquecerTimer;
  esquecer.onclick = async () => {
    if (!esquecer.dataset.confirmar) { // dois cliques, como nos outros botões que apagam
      esquecer.dataset.confirmar = "1";
      esquecer.textContent = "Clique de novo para apagar a memória";
      esquecerTimer = setTimeout(() => { delete esquecer.dataset.confirmar; esquecer.textContent = "Esquecer o que aprendeu"; }, 5000);
      return;
    }
    clearTimeout(esquecerTimer);
    delete esquecer.dataset.confirmar;
    esquecer.textContent = "Esquecer o que aprendeu";
    try { await chamar("/memoria", { method: "DELETE" }); } catch (e) { aprendido.textContent = e.message; return; }
    quadro.ontoggle();
  };
  const exportar = criar("button", "", "Exportar fichas para a melhoria");
  exportar.onclick = async () => {
    try {
      const dados = await chamar("/fichas/exportar");
      const arquivo = new Blob([JSON.stringify(dados, null, 2)], { type: "application/json" });
      const a = criar("a");
      a.href = URL.createObjectURL(arquivo);
      a.download = `fichas-agente-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      exportar.textContent = `Exportado (${dados.fichas.length} fichas)`;
    } catch (e) {
      exportar.textContent = e.message;
    }
  };
  const apagarFichas = criar("button", "", "Apagar fichas");
  let apagarTimer;
  apagarFichas.onclick = async () => {
    if (!apagarFichas.dataset.confirmar) {
      apagarFichas.dataset.confirmar = "1";
      apagarFichas.textContent = "Clique de novo para apagar as fichas";
      apagarTimer = setTimeout(() => { delete apagarFichas.dataset.confirmar; apagarFichas.textContent = "Apagar fichas"; }, 5000);
      return;
    }
    clearTimeout(apagarTimer);
    delete apagarFichas.dataset.confirmar;
    try {
      const r = await chamar("/fichas", { method: "DELETE" });
      apagarFichas.textContent = `Apagadas (${r.apagados})`;
    } catch (e) {
      apagarFichas.textContent = e.message;
    }
  };
  quadro.append(criar("summary", "", "Placar de acertos (todos os processos)"), texto, copiar,
    criar("h3", "", "O que o agente aprendeu com os seus certo/errado"), aprendido, esquecer,
    criar("h3", "", "Fichas para o ciclo de melhoria (sem dado pessoal)"), exportar, apagarFichas);
  quadro.ontoggle = async () => {
    if (!quadro.open) return;
    try {
      const p = await chamar("/avaliacoes/placar");
      copiar.textContent = "Copiar placar";
      texto.textContent = !p.certos && !p.errados ? "Nada avaliado ainda." : [
        `Avaliados: ${p.certos + p.errados} · certos ${p.certos} · errados ${p.errados}`,
        `Marcados "conferido" que estavam errados: ${p.conferidos_errados} de ${p.conferidos}`,
        "",
        ...p.campos.map((c) => `${c.campo}: ${c.certos} certo(s), ${c.errados} errado(s)` +
          Object.entries(c.detalhes).map(([d, n]) => `\n   - ${d}: ${n}`).join("")),
      ].join("\n");
    } catch (e) {
      texto.textContent = e.message;
    }
    try {
      const regras = await chamar("/memoria");
      aprendido.textContent = regras.length
        ? regras.map((r) => `${r.campo}, ${r.regra}: ${r.certos} certo(s), ${r.errados} errado(s) → ${r.efeito}`).join("\n")
        : "Nada ainda. Só guarda contagens, nunca os dados do processo. Vale a partir de 3 marcações iguais.";
    } catch (e) {
      aprendido.textContent = e.message;
    }
  };
  return quadro;
}

// Uma linha por campo. Clicar no nome mostra o documento de origem e o motivo.
function linha(bloco, rotulo, campo, { copia, manual, chave = rotulo, contar = true, forte, avaliar } = {}) {
  const achado = campo?.valor != null && campo.valor !== "";
  const situacao = manual || !achado ? "vazio" : campo.situacao;
  const l = criar("div", `linha ${situacao}${forte && achado ? " forte" : ""}`);
  const abrir = criar("button", "abrir");
  const valor = criar("span", "valor", achado ? campo.valor : "preencher manualmente");
  const selo = criar("span", `sit ${situacao}`, manual || SITUACOES[situacao]);
  const corpo = criar("span");
  corpo.append(valor, selo);
  abrir.append(criar("span", "rotulo", rotulo), corpo);

  const detalhes = [];
  if (campo?.origem?.documento === "carimbo_sei") detalhes.push("carimbo do rodapé do SEI");
  else if (campo?.origem) {
    corpo.append(criar("span", "pag", `pág. ${campo.origem.pagina}`));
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
  if (avaliar) l.append(marcacao(avaliar, situacao, campo?.origem?.documento || null));
  bloco.append(l);
  if (contar && !manual) campos.push({ situacao, linha: l });
}

function secao(painel, titulo) {
  const bloco = criar("div", "grupo");
  if (titulo) bloco.append(criar("h3", "", titulo));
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
  ]) linha(t, rotulo, triagem[chave], { avaliar: chave });

  const itens = Object.entries(triagem.checklist || {});
  const achados = itens.filter(([, c]) => c.valor === "sim").length;
  // fechado por padrão: só abre quem for marcar o checklist no SICI (POP 3.2.2)
  const recolhido = criar("details");
  const lista = criar("div", "grupo");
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
  linha(f, "CID", farmaceutico.cid, { avaliar: "cid" });
  linha(f, "CRM", farmaceutico.crm, { avaliar: "crm" });
  linha(f, "Medicamento incorporado", null, { manual: "farmacêutico" });
  farmaceutico.produtos.forEach((prod, i) => {
    const b = secao(p, `Produto ${i + 1}`);
    for (const [rotulo, chave] of [["Produto", "produto"], ["Quantidade", "quantidade"], ["Unidade", "unidade"],
      ["Valor", "valor"], ["Data do custeio", "data_custeio"]])
      linha(b, rotulo, prod[chave], { chave: `${i}.${chave}`, avaliar: `produto${i + 1}.${chave}`, ...(chave === "valor" ? dinheiro(prod.valor) : {}) });
    // consulta à planilha: informa, não é campo do SICI nem conta como pendência
    if (prod.rename?.valor) linha(b, "RENAME", prod.rename, { chave: `${i}.rename`, contar: false, avaliar: `produto${i + 1}.rename` });
  });
  if (!farmaceutico.produtos.length)
    p.append(criar("div", "caixa", "Nenhum item de nota fiscal foi lido: preencha os produtos manualmente."));
  const faltou = criar("div", "grupo");
  faltou.append(criar("div", "linha"));
  faltou.firstChild.append(criar("span", "rotulo", "A lista de produtos está completa?"),
    criar("span"), marcacao("produto_faltando", "revisar", "nota_fiscal", true));
  p.append(faltou);
}

function abaValores(p) {
  const { valores } = resultado;
  const v = secao(p);
  const soma = valores.soma_valor_despendido;
  for (const [ano, valor] of Object.entries(valores.consolidado_por_ano || {}))
    linha(v, `Despendido em ${ano}`, { valor, situacao: soma.situacao }, { copia: semCifrao(valor), contar: false });
  linha(v, "Soma do valor despendido", soma, { ...dinheiro(soma), forte: true, avaliar: "soma_valor_despendido" });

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
    linha(solicitado, "Valor a solicitar ao MS", campo,
      { chave: "solicitado", contar: false, forte: true, ...dinheiro(campo) });
  };
  select.onchange = calcular;
  calcular();

  linha(secao(p, "Envio ao Ministério da Saúde (POP 3.3.1)"), "Secretaria de destino", resultado.secretaria,
    { contar: false, avaliar: "secretaria" });
}

const ETAPAS = [["Triagem", abaTriagem], ["Farmacêutico", abaFarmaceutico], ["Valores", abaValores]];

function contadores() {
  const caixa = $("contadores");
  caixa.textContent = "";
  for (const [situacao, nome] of [["revisar", "para revisar"], ["vazio", "não achados"], ["conferido", "conferidos"]]) {
    const dessa = campos.filter((c) => c.situacao === situacao);
    const b = criar("button", situacao, `${dessa.length} ${nome}`);
    let proximo = 0;
    // cada clique leva à pendência seguinte
    b.disabled = situacao === "conferido" || !dessa.length;
    b.onclick = () => {
      const alvo = dessa[proximo++ % dessa.length];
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
  for (const [nome, montar] of ETAPAS) {
    const painel = criar("section");
    painel.setAttribute("aria-label", nome);
    painel.append(criar("h2", "", nome));
    $("conteudo").append(painel);
    montar(painel);
  }
  if (resultado.ignorados?.length) {
    const texto = resultado.ignorados.map((x) => `${x.titulo} (pág. ${x.paginas.join(", ")})`).join("; ");
    $("conteudo").append(criar("div", "caixa", `Documentos não analisados: ${texto}`));
  }
  const t = resultado.tempos;
  if (t?.total_s) {
    const ia = (t.ia_notas_s || 0) + (t.ia_autor_s || 0) + (t.ia_medico_s || 0);
    $("conteudo").append(criar("div", "tempo",
      `Tempo: ${Math.round(t.total_s)} s no total · leitura ${Math.round(t.leitura_s)} s (${t.paginas_ocr} de ${t.paginas} páginas com OCR) · ` +
      `IA ${Math.round(ia)} s em ${t.chamadas_ia} chamadas, sendo ${Math.round(t.ia_notas_s || 0)} s nas notas`));
  }
  $("conteudo").append(quadroPlacar());
  contadores();
  $("contadores").hidden = $("rodape").hidden = false;
  scrollTo(0, 0);
}

function esvaziar(mensagem) {
  resultado = null;
  campos = [];
  copiados = new Set();
  avaliacoes = {};
  $("conteudo").textContent = $("processo").textContent = "";
  $("contadores").hidden = $("rodape").hidden = true;
  $("estado").textContent = mensagem;
  mostrarAndamento($("trabalho"), null);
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
          avaliacoes = item.avaliacoes || {};
          $("estado").textContent = "";
          mostrarAndamento($("trabalho"), null);
          mostrar();
        }
        espera = 10000;
      } else if (item.situacao === "erro") {
        esvaziar(`O agente não conseguiu ler o PDF: ${item.erro || "erro"}`);
      } else {
        esvaziar("");
        mostrarAndamento($("trabalho"), item);
        espera = 2000;
      }
    }
  } catch (e) {
    if (minha !== geracao) return;
    if (e.status === 404) {
      atual = null;
      esvaziar("Os dados deste processo foram apagados do agente.");
      return; // espera um novo envio
    }
    mostrarAndamento($("trabalho"), null);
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

// Dois cliques: salva a ficha de aprendizado (sem dado pessoal) e apaga de vez o resultado no agente.
let confirmar;
$("salvei").onclick = async () => {
  const b = $("salvei");
  const voltar = () => {
    clearTimeout(confirmar);
    delete b.dataset.confirmar;
    b.textContent = "Salvar aprendizado";
  };
  if (!b.dataset.confirmar) {
    b.dataset.confirmar = "1";
    b.textContent = "Clique de novo: salva o aprendizado e apaga os dados do agente";
    confirmar = setTimeout(voltar, 5000);
    return;
  }
  voltar();
  try {
    const r = await chamar(`/processos/${encodeURIComponent(atual)}/validado`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ copiados: copiados.size }),
    });
    atual = null;
    geracao++;
    clearTimeout(relogio);
    esvaziar(r.aprendizado ? `Aprendizado salvo (${r.aprendizado}) e dados do processo apagados do agente.`
      : "Dados do processo apagados do agente. Não havia ficha para salvar.");
  } catch (e) {
    $("estado").textContent = e.message;
  }
};

// Um novo envio (ou "painel" na fila) troca o processo mostrado.
chrome.storage.session.onChanged.addListener((m) => {
  if (m.painelId?.newValue) abrirProcesso(m.painelId.newValue);
});
chrome.storage.session.get({ painelId: null }).then(({ painelId }) => abrirProcesso(new URLSearchParams(location.search).get("id") || painelId));
