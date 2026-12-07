// Mostra o robô e o progresso de um processo que ainda não ficou pronto. Atualiza o que já está
// na tela em vez de recriar, para a animação não recomeçar a cada consulta.
function mostrarAndamento(caixa, item) {
  caixa.hidden = !item;
  if (!item) return;
  if (!caixa.firstChild) {
    const el = (tag, classe) => Object.assign(document.createElement(tag), { className: classe });
    const robo = el("img", "");
    robo.src = "robo-lendo.svg";
    robo.alt = "";
    const texto = el("div", "");
    const barra = el("div", "barra");
    barra.setAttribute("role", "progressbar");
    barra.setAttribute("aria-label", "Progresso da leitura");
    barra.append(el("div", ""));
    texto.append(el("div", "fase"), barra, el("div", "detalhes"));
    caixa.append(robo, texto);
  }
  const a = item.andamento;
  const barra = caixa.querySelector(".barra");
  let fase = "O agente está trabalhando";
  let detalhes = "Pode levar alguns minutos.";
  if (item.situacao === "na_fila") {
    fase = "Aguardando na fila";
    detalhes = "O agente lê um processo de cada vez.";
  } else if (a) {
    const tempo = a.segundos < 60 ? `${a.segundos} s` : `${Math.floor(a.segundos / 60)} min`;
    fase = `${a.etapa === "leitura" ? "Lendo as páginas" : "A IA está interpretando"} · ${a.percentual}%`;
    detalhes = a.etapa === "leitura"
      ? `${a.feito} de ${a.total} páginas lidas · há ${tempo}`
      : `${a.feito} de ${a.total} consultas feitas · há ${tempo}. Notas fiscais demoram mais.`;
  }
  caixa.querySelector(".fase").textContent = fase;
  caixa.querySelector(".detalhes").textContent = detalhes;
  barra.classList.toggle("sem-medida", !a);
  barra.firstChild.style.width = a ? `${a.percentual}%` : "30%";
  if (a) barra.setAttribute("aria-valuenow", a.percentual);
  else barra.removeAttribute("aria-valuenow");
}
