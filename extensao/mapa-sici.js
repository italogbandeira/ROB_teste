// Liga cada campo do resultado do agente ao RÓTULO do campo no SICI.
// Os rótulos vieram das fotos das telas. Se o SICI mudar um rótulo, ajuste só aqui.
// tipo: texto | lista (select) | marcar (checkbox)
// eslint-disable-next-line no-unused-vars
const MAPA_SICI = {
  // Tela 1: Triagem
  triagem: [
    { chave: "cpf_autor", rotulo: "CPF do Autor", tipo: "texto" },
    { chave: "nome_autor", rotulo: "Nome do Autor", tipo: "texto" },
    { chave: "numero_sei", rotulo: "Nº SEI", tipo: "texto" },
    { chave: "numero_processo_judicial", rotulo: "Nº Processo Judicial", tipo: "texto" },
    { chave: "requerido", rotulo: "Requerido", tipo: "lista" },
    { chave: "data_envio_sei_pge", rotulo: "Data de Envio do SEI (PGE)", tipo: "texto" },
    { chave: "tipo_constricao", rotulo: "Tipo de Constrição", tipo: "lista" },
  ],
  // itens do "Checklist Documental Obrigatório": o rótulo é o próprio nome do item
  checklist: true,

  // Tela 2: Farmacêutico
  farmaceutico: [
    { chave: "cid", rotulo: "CID", tipo: "lista" },
    { chave: "crm", rotulo: "CRM", tipo: "lista" },
  ],
  produtos: {
    botaoAdicionar: "Adicionar Produto",
    // Colunas da tabela "Produtos dispensados e valores", na ordem em que os campos aparecem na
    // linha (sem contar caixas de marcar). Nas fotos: Produto, Objeto, Quantidade, Unidade, Valor, Data.
    colunas: [
      { chave: "produto", tipo: "lista" },
      { chave: "objeto_ressarcimento", tipo: "lista" },
      { chave: "quantidade", tipo: "texto" },
      { chave: "unidade", tipo: "lista" },
      { chave: "valor", tipo: "texto" },
      { chave: "data_custeio", tipo: "texto" },
    ],
    linha: "[data-produto-linha], .produto-linha, tbody tr",
  },

  // Valor que vem da nota fiscal -> texto da opção no SICI
  sinonimos: {
    CX: "Caixa", UN: "Unidade", UND: "Unidade", FR: "Frasco", AMP: "Ampola",
    CP: "Comprimido", COMP: "Comprimido", CAPS: "Cápsula", ESTADO: "Estado", MUNICIPIO: "Município",
  },

  // Campos que o agente NUNCA preenche (decisão do servidor ou fora do SEI)
  manuais: [
    "Assessor(a) Responsável", "Data de Cadastro no CAJU", "Sem Objeto", "Status",
    "Farmacêutico(a) Responsável", "Observação do Motivo", "Incorporado?", "Observações Gerais",
  ],
};
