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
2. **Tesseract** com português: instalador do UB Mannheim
   (<https://github.com/UB-Mannheim/tesseract/wiki>), marcando o idioma *Portuguese*.
   Adicione `C:\Program Files\Tesseract-OCR` ao PATH.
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

## API local

| Método | Caminho | O que faz |
| --- | --- | --- |
| `GET` | `/saude` | Serviço no ar e se o modelo está disponível |
| `POST` | `/processos` | Envia o PDF (`arquivo`), entra na fila |
| `GET` | `/processos` | Lista a fila (sem dados pessoais) |
| `GET` | `/processos/{id ou nº SEI}` | Situação e resultado |
| `POST` | `/processos/{id ou nº SEI}/validado` | Servidor salvou no SICI: apaga o resultado e registra auditoria |

## Testes e dados fictícios

```
pip install -r servico/requirements-dev.txt
python ficticios/gerar.py      # gera processo fictício digital e escaneado + gabarito
cd servico && python -m pytest
```

Os testes usam um processo **fictício** (nomes e números inventados) e um modelo falso no lugar
do Ollama. **Nunca coloque documentos reais neste repositório.** O `.gitignore` bloqueia `*.pdf`.

## Segurança

Veja [docs/seguranca.md](docs/seguranca.md).
