// Envia a planilha ao agente local (127.0.0.1) e mostra o resumo por ano. Só textContent, nada de HTML.
const $ = (id) => document.getElementById(id);
const reais = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const inteiro = new Intl.NumberFormat("pt-BR");
let arquivo = null;
let ultimo = null;
const ANO_PADRAO = "2025"; // a análise pedida é do ano de 2025; dá para trocar na tela

function mensagem(texto, erro = false) {
  const alvo = $("mensagem");
  alvo.replaceChildren();
  for (const t of [].concat(texto || [])) {
    const d = document.createElement("div");
    d.className = "aviso" + (erro ? " erro" : "");
    d.textContent = t;
    alvo.append(d);
  }
}

async function analisar() {
  const c = await chrome.storage.local.get({ servico: "http://127.0.0.1:8765", token: "" });
  if (!/^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/.test(c.servico)) throw new Error("O serviço precisa estar em 127.0.0.1");
  const q = new URLSearchParams();
  for (const [param, id] of [["data", "colData"], ["despendido", "colDespendido"], ["solicitado", "colSolicitado"]]) {
    if (ultimo && $(id).value !== "") q.set(param, $(id).value);
  }
  q.set("ano", ultimo ? $("filtroAno").value : ANO_PADRAO);
  if (q.get("ano") === "") q.delete("ano");
  const form = new FormData();
  form.append("arquivo", arquivo, arquivo.name);
  const r = await fetch(`${c.servico}/planilha?${q}`, { method: "POST", headers: c.token ? { "X-Agente-Token": c.token } : {}, body: form });
  const corpo = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(corpo.detail || `Agente respondeu ${r.status}`);
  return corpo;
}

function opcoes(select, nomes, escolhida) {
  select.replaceChildren();
  const nenhuma = new Option("(nenhuma)", "-");
  select.append(nenhuma);
  nomes.forEach((nome, i) => select.append(new Option(nome, String(i))));
  select.value = escolhida === null ? "-" : String(escolhida);
}

function celula(tr, texto) {
  const td = document.createElement("td");
  td.textContent = texto;
  tr.append(td);
  return td;
}

function mostrar(r) {
  ultimo = r;
  $("totProcessos").textContent = inteiro.format(r.total.processos);
  $("totDespendido").textContent = reais.format(Number(r.total.despendido));
  $("totSolicitado").textContent = reais.format(Number(r.total.solicitado));
  const maior = Math.max(1, ...r.anos.map((a) => a.processos));
  $("filtroAno").replaceChildren(new Option("Todos os anos", ""));
  const anosLista = new Set(r.anos_disponiveis);
  if (r.ano) anosLista.add(r.ano);
  for (const a of [...anosLista].sort()) $("filtroAno").append(new Option(String(a), String(a)));
  $("filtroAno").value = r.ano ? String(r.ano) : "";
  $("linhas").replaceChildren();
  for (const a of r.anos) {
    const tr = document.createElement("tr");
    celula(tr, a.ano);
    celula(tr, inteiro.format(a.processos));
    const barra = document.createElement("td");
    const trilho = document.createElement("div");
    trilho.className = "barra";
    const preen = document.createElement("i");
    preen.style.width = `${(100 * a.processos) / maior}%`;
    trilho.append(preen);
    barra.append(trilho);
    tr.append(barra);
    celula(tr, reais.format(Number(a.despendido)));
    celula(tr, reais.format(Number(a.solicitado)));
    $("linhas").append(tr);
  }
  const rodape = document.createElement("tr");
  celula(rodape, "Total");
  celula(rodape, inteiro.format(r.total.processos));
  celula(rodape, "");
  celula(rodape, reais.format(Number(r.total.despendido)));
  celula(rodape, reais.format(Number(r.total.solicitado)));
  $("rodape").replaceChildren(rodape);
  opcoes($("colData"), r.colunas, r.usadas.data);
  opcoes($("colDespendido"), r.colunas, r.usadas.despendido);
  opcoes($("colSolicitado"), r.colunas, r.usadas.solicitado);
  $("resultado").hidden = false;
  mensagem(r.avisos);
}

async function rodar() {
  mensagem("Lendo a planilha…");
  try {
    mostrar(await analisar());
  } catch (e) {
    $("resultado").hidden = true;
    mensagem(e.message.includes("Failed to fetch") ? "O agente local não está respondendo. Abra o agente e tente de novo." : e.message, true);
  }
}

function escolher(f) {
  if (!f) return;
  arquivo = f;
  ultimo = null;
  rodar();
}

$("soltar").onclick = () => $("arquivo").click();
$("soltar").onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") $("arquivo").click(); };
$("arquivo").onchange = (e) => { escolher(e.target.files[0]); e.target.value = ""; };
$("soltar").ondragover = (e) => { e.preventDefault(); $("soltar").classList.add("sobre"); };
$("soltar").ondragleave = () => $("soltar").classList.remove("sobre");
$("soltar").ondrop = (e) => { e.preventDefault(); $("soltar").classList.remove("sobre"); escolher(e.dataTransfer.files[0]); };
for (const id of ["filtroAno", "colData", "colDespendido", "colSolicitado"]) $(id).onchange = () => arquivo && rodar();

$("copiar").onclick = async () => {
  if (!ultimo) return;
  const linhas = [["Ano", "Processos", "Despendido", "Solicitado ao MS"]];
  for (const a of ultimo.anos) linhas.push([a.ano, a.processos, a.despendido.replace(".", ","), a.solicitado.replace(".", ",")]);
  const t = ultimo.total;
  linhas.push(["Total", t.processos, t.despendido.replace(".", ","), t.solicitado.replace(".", ",")]);
  await navigator.clipboard.writeText(linhas.map((l) => l.join("\t")).join("\n"));
  $("copiar").textContent = "Copiado ✓";
  setTimeout(() => ($("copiar").textContent = "Copiar tabela"), 1800);
};
