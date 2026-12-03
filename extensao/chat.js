// Chat sobre um processo já lido. Página da própria extensão: fala só com o agente em 127.0.0.1.
// Nada da conversa é guardado: fechar a aba apaga.
const $ = (id) => document.getElementById(id);
const parametros = new URLSearchParams(location.search);
const id = parametros.get("id") || "";
if (parametros.get("sei")) $("titulo").textContent = `Processo ${parametros.get("sei")}`;

let anterior = { pergunta: "", resposta: "" };
const respostas = []; // { segundos, nota: true | false | null }

function criar(classe, texto = "") {
  const el = document.createElement("div");
  el.className = classe;
  el.textContent = texto; // sempre texto: a resposta do modelo nunca vira HTML
  return el;
}

function placar() {
  if (!respostas.length) return;
  const media = respostas.reduce((s, r) => s + r.segundos, 0) / respostas.length;
  const avaliadas = respostas.filter((r) => r.nota !== null);
  const certas = avaliadas.filter((r) => r.nota).length;
  $("placar").textContent =
    `${respostas.length} respostas, média de ${media.toFixed(0)} s.` +
    (avaliadas.length ? ` Certas: ${certas} de ${avaliadas.length} avaliadas (${Math.round((100 * certas) / avaliadas.length)}%).` : "");
}

function rodape(balao, segundos, paginas, total) {
  const registro = { segundos, nota: null };
  respostas.push(registro);
  const r = criar("rodape");
  const consultadas = paginas.split(",").length < Number(total) ? `consultou as páginas ${paginas.replace(/,/g, ", ")}` : "leu todas as páginas";
  r.append(criar("", `${segundos.toFixed(0)} s • ${consultadas}`));
  const botoes = [["✔ certa", true], ["✘ errada", false]].map(([texto, nota]) => {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = texto;
    b.onclick = () => {
      registro.nota = nota;
      botoes.forEach((x) => x.classList.toggle("marcado", x === b));
      placar();
    };
    return b;
  });
  r.append(...botoes);
  balao.append(r);
  placar();
}

async function endereco() {
  const c = await chrome.storage.local.get({ servico: "http://127.0.0.1:8765", token: "" });
  if (!/^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/.test(c.servico)) throw new Error("O serviço precisa estar em 127.0.0.1");
  return c;
}

async function perguntar(pergunta) {
  $("conversa").append(criar("msg eu", pergunta));
  const balao = criar("msg agente");
  const texto = criar("", "Pensando… (a primeira pergunta de um processo grande pode levar mais de 1 minuto)");
  balao.append(texto);
  $("conversa").append(balao);
  balao.scrollIntoView({ block: "end" });
  const inicio = performance.now();
  try {
    const c = await endereco();
    const r = await fetch(`${c.servico}/processos/${encodeURIComponent(id)}/perguntar`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...(c.token ? { "X-Agente-Token": c.token } : {}) },
      body: JSON.stringify({ pergunta, pergunta_anterior: anterior.pergunta, resposta_anterior: anterior.resposta.slice(0, 4000) }),
    });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `Agente respondeu ${r.status}`);
    const leitor = r.body.pipeThrough(new TextDecoderStream()).getReader();
    let resposta = "";
    for (;;) {
      const { value, done } = await leitor.read();
      if (done) break;
      resposta += value;
      texto.textContent = resposta;
      window.scrollTo(0, document.body.scrollHeight);
    }
    anterior = { pergunta, resposta };
    rodape(balao, (performance.now() - inicio) / 1000, r.headers.get("x-paginas") || "", r.headers.get("x-total-paginas"));
  } catch (e) {
    balao.classList.add("erro");
    texto.textContent = e.message === "Failed to fetch" ? "Agente desligado. Na pasta ROB, rode .\\iniciar.ps1" : e.message;
  }
  window.scrollTo(0, document.body.scrollHeight);
}

// No topo: a secretaria de destino (regra fixa do programa) e o que ficou sem ler.
(async () => {
  try {
    const c = await endereco();
    const r = await fetch(`${c.servico}/processos/${encodeURIComponent(id)}`, {
      headers: c.token ? { "X-Agente-Token": c.token } : {},
    });
    const resultado = r.ok ? (await r.json()).resultado : null;
    const destino = resultado?.secretaria;
    if (destino?.valor)
      $("conversa").prepend(criar("msg agente", `Destino no Ministério da Saúde: ${destino.valor}. ${destino.motivo}.`));
    const fora = resultado?.ignorados || [];
    if (!fora.length) return;
    const lista = fora.map((d) => `${d.titulo} (pág. ${d.paginas.join(", ")})`).join("; ");
    $("conversa").prepend(criar("msg agente", `Não analisei: ${lista}. Para ler tudo, marque a opção na extensão e envie de novo.`));
  } catch {
    // agente desligado: a primeira pergunta já avisa
  }
})();

$("form").onsubmit = async (ev) => {
  ev.preventDefault();
  const pergunta = $("pergunta").value.trim();
  if (!pergunta || $("enviar").disabled) return;
  $("pergunta").value = "";
  $("enviar").disabled = true;
  await perguntar(pergunta);
  $("enviar").disabled = false;
  $("pergunta").focus();
};
