# Agente SEI → SICI

Lê o PDF de um processo do SEI e prepara o preenchimento do módulo
**Ressarcimentos** do SICI. Tudo roda na máquina do servidor: o PDF não sai do
computador e o modelo de IA (Ollama) roda localmente. O agente **só preenche
rascunho**; quem salva no SICI é sempre o servidor, depois de conferir.

## Como funciona

1. A extensão (em construção) gera o PDF do processo no SEI e envia para o serviço local.
2. O serviço (`servico/`) lê o texto das páginas digitais e faz OCR (Tesseract) nas escaneadas.
3. Separa os documentos (petição, liminar, SISBAJUD, ofício PGE, laudo, prescrição, nota fiscal...).
4. Campos com formato fixo (CPF, nº CNJ, nº SEI, datas, CID, CRM, chave da NF) saem por regra e são
   conferidos por código (dígitos verificadores, datas válidas, soma da NF).
5. O modelo local só lê texto livre: nomes e itens da nota fiscal. O que ele lê e nenhuma regra
   confirma vai marcado como **revisar**.
6. Totais por ano são calculados por código, nunca pelo modelo.

Cada campo volta com `valor`, `situacao` (`conferido`, `revisar`, `vazio`), `origem`
(documento e página) e `motivo`.

## Instalação (Windows)

1. **Python 3.11+**: <https://www.python.org/downloads/> (marque "Add Python to PATH").
   Se o instalador for bloqueado pela TI ("acesso negado"), use o Python portátil do NuGet,
   que não precisa de instalador:
   ```powershell
   $d = "$env:LOCALAPPDATA\Programs\PythonPortable"
   Invoke-WebRequest https://www.nuget.org/api/v2/package/python/3.12.10 -OutFile "$env:TEMP\py.zip" -UseBasicParsing
   Expand-Archive "$env:TEMP\py.zip" $d -Force
   & "$d\tools\python.exe" -m venv servico\.venv
   ```
2. **Tesseract** com português: `winget install --id UB-Mannheim.TesseractOCR --source winget`
   (ou o instalador do <https://github.com/UB-Mannheim/tesseract/wiki>). A instalação silenciosa
   vem só com inglês; baixe o português para a pasta `tessdata`:
   ```powershell
   $t = "$env:LOCALAPPDATA\Programs\Tesseract-OCR"   # ou C:\Program Files\Tesseract-OCR
   Invoke-WebRequest https://github.com/tesseract-ocr/tessdata/raw/main/por.traineddata -OutFile "$t\tessdata\por.traineddata" -UseBasicParsing
   ```
   E coloque essa pasta no PATH. Confira com `tesseract --list-langs` (tem que aparecer `por`).
3. **Ollama**: <https://ollama.com/download>. Depois, no terminal:
   ```
   ollama pull qwen2.5:7b
   ```
   Não defina `OLLAMA_HOST=0.0.0.0`: o Ollama deve ficar só em `127.0.0.1`.
4. Serviço:
   ```
   cd servico
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   python -m app
   ```
   Ele escuta em `http://127.0.0.1:8765`.

Configuração por variável de ambiente (opcional):

| Variável | Padrão | Para quê |
| --- | --- | --- |
| `AGENTE_OLLAMA_MODELO` | `qwen2.5:7b` | Modelo do Ollama |
| `AGENTE_OLLAMA_URL` | `http://127.0.0.1:11434` | Só aceita endereço local |
| `AGENTE_PORTA` | `8765` | Porta do serviço |
| `AGENTE_TOKEN` | vazio | Token que a extensão envia em `X-Agente-Token` |
| `AGENTE_DADOS` | `~/.agente-sei-sici` | Onde fica o banco SQLite |

## Extensão (Chrome/Edge)

1. Abra `chrome://extensions`, ligue o **Modo do desenvolvedor**, clique em **Carregar sem compactação**
   e escolha a pasta `extensao`.
2. Com o serviço ligado (`python -m app`), clique no ícone da extensão: ele mostra se o serviço e o
   modelo estão prontos e a fila de processos.
3. **Enviar o processo:** com o processo aberto no SEI, clique em **Ler processo com o agente** (barra
   no canto inferior esquerdo). A extensão abre "Gerar Arquivo PDF do Processo", marca todos os
   documentos e clica em **Gerar**; quando o download termina, envia o PDF ao serviço local. Também
   funciona se você mesmo baixar o PDF pelo SEI, ou usar **Enviar PDF do processo…** no ícone.
4. **Preencher:** abra o ressarcimento no SICI e clique em **Preencher com o agente** (barra no canto
   inferior esquerdo). Verde = conferido, amarelo = revisar, vermelho = não encaixou na lista.
   Passe o mouse sobre um campo para ver a origem. A extensão nunca salva: você confere e salva.

Os campos são achados pelo **texto do rótulo** na tela. Se o SICI mudar algum rótulo ou opção,
ajuste só `extensao/mapa-sici.js`.

### Testar sem acesso ao SICI

Existe uma página **simulada** do SICI com dados fictícios em `ferramentas/sici-simulado/`:

```
python -m http.server 8080 --bind 127.0.0.1 --directory ferramentas
```

E um **SEI simulado** em <http://127.0.0.1:8080/sei-simulado/sei/> (mesmo servidor), com árvore de
documentos, ícone de PDF e tela "Gerar PDF". Copie um PDF fictício para
`ferramentas/sei-simulado/sei/SEI_3503055453.953893_2025-74.pdf` (por exemplo o
`ficticios/saida/processo_grande.pdf`). O teste ponta a ponta, com a extensão carregada no Chromium
do Playwright e download de verdade, é `python ferramentas/testar_extensao.py --esperar`.

Envie `ficticios/saida/processo_digital.pdf` (gerado por `python ficticios/gerar.py`) pelo ícone da
extensão, espere ficar "pronto" e abra <http://127.0.0.1:8080/sici-simulado/>.

## API local

| Método | Caminho | O que faz |
| --- | --- | --- |
| `GET` | `/saude` | Serviço no ar e se o modelo está disponível |
| `POST` | `/processos` | Envia o PDF (`arquivo`), entra na fila |
| `GET` | `/processos` | Lista a fila (sem dados pessoais) |
| `DELETE` | `/processos` | Esvazia a fila e apaga os resultados |
| `GET` | `/processos/{id ou nº SEI}` | Situação e resultado |
| `POST` | `/processos/{id ou nº SEI}/validado` | Servidor salvou no SICI: apaga o resultado e registra auditoria |

## Testes e dados fictícios

```
pip install -r servico/requirements-dev.txt
python ficticios/gerar.py      # gera processo fictício digital e escaneado + gabarito
cd servico && python -m pytest
```

Para testar com o **Ollama de verdade** e ver a taxa de acerto e o tempo:

```
cd servico
python ../ficticios/avaliar.py
```

Resultado na máquina do setor (i5-13500, 16 GB, sem GPU, `qwen2.5:7b`), em 25/11/2026:
17/17 campos corretos no PDF digital e no escaneado, cerca de 80 a 110 s por processo.

Os testes usam um processo **fictício** (nomes e números inventados) e um modelo falso no lugar
do Ollama. **Nunca coloque documentos reais neste repositório.** O `.gitignore` bloqueia `*.pdf`.

## Segurança

Veja [docs/seguranca.md](docs/seguranca.md).
