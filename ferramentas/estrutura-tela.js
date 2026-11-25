// Copia a ESTRUTURA da tela (campos, rótulos, botões) SEM os valores digitados.
// Uso: abra a tela no Chrome, F12 > Console, cole este código e aperte Enter.
// O resultado vai para a área de transferência; cole num arquivo .json.
// Nenhum valor de campo é copiado: CPF, nomes etc. ficam de fora.
(() => {
  const rotuloDe = (el) => {
    if (el.id) {
      const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (l) return l.innerText.trim();
    }
    const pai = el.closest("label, .form-group, .mat-form-field, mat-form-field, div");
    const l = pai && pai.querySelector("label, mat-label, .label");
    return l ? l.innerText.trim().slice(0, 80) : "";
  };
  const caminho = (el) => {
    const partes = [];
    for (let e = el; e && e !== document.body && partes.length < 6; e = e.parentElement) {
      let p = e.tagName.toLowerCase();
      if (e.id) { partes.unshift(`${p}#${e.id}`); break; }
      const cls = [...e.classList].filter((c) => !/ng-|mat-mdc|cdk-/.test(c)).slice(0, 2);
      if (cls.length) p += "." + cls.join(".");
      partes.unshift(p);
    }
    return partes.join(" > ");
  };
  const atributos = (el) => {
    const a = {};
    for (const at of el.attributes) {
      if (/^(value|style)$/i.test(at.name)) continue;
      if (/^(id|name|type|class|placeholder|role|aria-label|formcontrolname|ng-reflect-name|data-.*|href|onclick|title)$/i.test(at.name)) {
        a[at.name] = at.name === "href" || at.name === "onclick" ? at.value.slice(0, 120) : at.value;
      }
    }
    return a;
  };
  const campos = [...document.querySelectorAll("input, select, textarea, mat-select, [contenteditable=true]")]
    .filter((el) => el.type !== "hidden" || el.name)
    .map((el) => ({
      tag: el.tagName.toLowerCase(),
      rotulo: rotuloDe(el),
      atributos: atributos(el),
      caminho: caminho(el),
      opcoes: el.tagName === "SELECT" ? [...el.options].map((o) => o.text.trim()).slice(0, 40) : undefined,
      preenchido: el.type === "checkbox" || el.type === "radio" ? undefined : !!(el.value || el.innerText),
    }));
  const botoes = [...document.querySelectorAll("button, a.btn, [role=button], img[onclick], a[onclick]")]
    .map((el) => ({ texto: (el.innerText || el.title || el.alt || "").trim().slice(0, 60), atributos: atributos(el), caminho: caminho(el) }))
    .filter((b) => b.texto || Object.keys(b.atributos).length);
  const titulos = [...document.querySelectorAll("h1, h2, h3, h4, legend, .card-title, mat-card-title")]
    .map((el) => el.innerText.trim()).filter(Boolean);
  const iframes = [...document.querySelectorAll("iframe")].map((f) => ({ id: f.id, name: f.name, src: (f.getAttribute("src") || "").split("?")[0] }));
  const saida = { url: location.origin + location.pathname.replace(/[0-9a-f-]{36}/g, "{id}"), titulos, campos, botoes, iframes };
  copy(JSON.stringify(saida, null, 2));
  console.log(`Copiado: ${campos.length} campos, ${botoes.length} botões. Cole num arquivo .json.`);
})();
