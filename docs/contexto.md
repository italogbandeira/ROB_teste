# Contexto do projeto (para continuar em outra sessão do Claude Code)

**Objetivo:** agente de IA local (Ollama) que lê os processos do SEI (PDFs escaneados, notas fiscais,
ofícios PGE, laudos, prescrições) e preenche o módulo Ressarcimentos do SICI
(sici.saude.pe.gov.br) como **rascunho**. O servidor só valida e salva.

## Decisões já tomadas

- Tudo local: Ollama e serviço só em `127.0.0.1`; PDF só em memória; nada vai para a internet.
- O SEI tem o botão "Gerar Arquivo PDF do Processo": a extensão usa ele (não há API do SEI).
- Extensão Manifest V3 para Chrome (e Edge). Nunca clica em salvar/avançar/assinar no SICI.
- Campos de formato fixo saem por regra + conferência por código; o modelo só lê texto livre
  (nomes, itens da NF). Totais calculados por código.
- Data de cadastro no CAJU e "Incorporado?" ficam manuais por enquanto.
- Sem processos reais para desenvolver: usar `ficticios/gerar.py`. Teste real só na máquina do setor.
- Máquina: i5-13500, 16 GB RAM, sem GPU dedicada → `qwen2.5:7b` em CPU + Tesseract;
  modelo de visão só em casos pontuais. Para o setor todo (~1000 processos), recomendado 32 GB.

## Plano

1. ✓ Mapa de campos SICI ← SEI e desenho da extensão.
2. ✓ Serviço local de extração (`servico/`), 16 testes (PR #1). Testado com o Ollama real na
   máquina do setor em 25/11/2026: 17/17 campos no processo fictício, 80 a 110 s por processo
   (`ficticios/avaliar.py`). Nessa máquina o instalador do Python é bloqueado: usa-se o Python
   portátil do NuGet em `%LOCALAPPDATA%\Programs\PythonPortable` e o Tesseract em
   `%LOCALAPPDATA%\Programs\Tesseract-OCR` (ver README).
3. Em andamento (25/11/2026): extensão em `extensao/` feita e testada na página simulada do SICI
   (`ferramentas/sici-simulado/`, teste `servico/tests/test_extensao_sici.py`). Ainda sem acesso
   ao SICI e ao SEI reais: quando houver, conferir rótulos/opções em `extensao/mapa-sici.js` com
   `ferramentas/estrutura-tela.js`. Não usar o SEI de outra instituição com dados reais.
   Plano original: extensão no SEI (gera PDF e envia ao serviço) e no SICI (preenche rascunho com
   destaque verde/amarelo e origem de cada campo). Precisa do HTML das telas do SEI e do SICI,
   salvo **sem dados pessoais**.
4. Depois: tela "Documentos/valores" do SICI e dossiê de segurança para TI/DPO (`docs/seguranca.md`).

## Telas do SICI (Ressarcimentos)

- Triagem: CPF/nome do autor, nº SEI, nº processo judicial, requerido, data de envio SEI (PGE),
  status; análise do assessor (tipo de constrição, data CAJU, sem objeto, checklist de 12 documentos).
- Farmacêutico: farmacêutico responsável, CID, CRM, observação; produtos (produto, objeto do
  ressarcimento, incorporado?, quantidade, unidade, valor, data do custeio).
- Documentos/valores: data de envio ao MS, valor solicitado, valores por ano, soma; protocolos
  (GOV.BR, NUP, InvestSUS), data do ofício à PGE, reembolso FNS; ressarcimento (data, valor), observações.
