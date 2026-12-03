# Segurança e LGPD (rascunho técnico)

Base para a justificativa a ser enviada à TI e ao encarregado de dados (DPO).

## O que o sistema garante por desenho

- **Processamento local.** O agente recebe e lê o PDF em memória, inclusive no OCR, sem gravar
  cópia. Só o resultado extraído (JSON) fica num SQLite local.
- **Chat sobre o processo.** Para responder perguntas, o texto das páginas fica só na memória do
  agente. Some ao validar, limpar, vencer ou desligar. Perguntas e respostas não são gravadas.
- **PDF baixado.** O navegador salva o PDF do SEI na pasta Downloads. A extensão apaga esse arquivo
  depois que o agente termina de ler (opção ligada por padrão), inclusive quando é escolhido à mão e
  corresponde a um download do SEI. Se a leitura falhar, se o navegador for fechado antes, ou se o
  arquivo não tiver vindo do SEI, ele continua na máquina.
- **Cópia e colagem.** Os dados são copiados do painel lateral para o SICI pela área de transferência.
  Nas máquinas de uso, desligar a sincronização e o histórico da área de transferência do Windows.
- **Sem rede externa.** O serviço e o Ollama escutam só em `127.0.0.1`. O código recusa configurar
  o Ollama em outro endereço (`app/llm.py`). A internet só é usada uma vez, para baixar o modelo.
- **Só a extensão chama o serviço.** Requisições vindas de sites (cabeçalho `Origin` que não seja de
  extensão) são recusadas, para que uma página aberta no navegador não consiga ler os dados.
  Opcionalmente, um token compartilhado (`AGENTE_TOKEN`).
- **Retenção curta.** O resultado é apagado quando o servidor clica em "Já salvei no SICI" ou em
  "Limpar fila e histórico". Sem isso, vence em 7 dias (conferido de hora em hora enquanto o agente
  está ligado, e ao ligar).
- **Auditoria sem dado pessoal.** Registra nº SEI, ação (extraído, validado, limpeza), data e
  contagens de campos.
- **Humano no controle.** A extensão só preenche rascunho. Salvar, avançar etapa e assinar são
  sempre do servidor. Campos não confirmados por regra vão marcados para revisão.
- **Repositório sem dados reais.** Os testes automáticos usam só dados fictícios, e o repositório
  bloqueia PDFs.

## Pontos a tratar com a TI / DPO

- Autorização para instalar Python, Tesseract, Ollama e a extensão.
- Uso de extensão que automatiza o SEI e o SICI com a sessão do próprio servidor.
- Base legal: dados de saúde são dados sensíveis (LGPD art. 11); o tratamento já ocorre hoje de
  forma manual pelo setor. Confirmar com o DPO o registro desta nova ferramenta.
- Criptografia do disco da máquina (BitLocker) e bloqueio de tela.
