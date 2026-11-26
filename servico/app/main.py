"""Serviço local: recebe o PDF do processo da extensão e devolve os campos para o SICI.

Rodar:  python -m app   (dentro da pasta servico)
Escuta só em 127.0.0.1. Não aceita chamadas de páginas web, só da extensão.
"""
from __future__ import annotations

import os
import queue
import threading
import time
import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from starlette.formparsers import MultiPartParser

from . import classificador, pdf
from .armazenamento import Armazenamento
from .extrator import extrair
from .llm import ModeloJSON, Ollama

PASTA_DADOS = Path(os.environ.get("AGENTE_DADOS", Path.home() / ".agente-sei-sici"))
TOKEN = os.environ.get("AGENTE_TOKEN", "")  # mesmo valor configurado na extensão
TAMANHO_MAX = 200 * 1024 * 1024
FOLGA_FORMULARIO = 1024 * 1024  # cabeçalhos do multipart em volta do PDF
INTERVALO_EXPURGO = 3600  # segundos

# Sem isto o Starlette grava em arquivo temporário todo envio maior que 1 MB.
MultiPartParser.spool_max_size = TAMANHO_MAX + FOLGA_FORMULARIO


def origem_permitida(origem: str) -> bool:
    return not origem or origem.startswith(("chrome-extension://", "extension://"))


def processar_pdf(conteudo: bytes, modelo: ModeloJSON | None) -> dict:
    paginas = pdf.ler_paginas(conteudo)
    docs = classificador.separar(paginas, pdf.sumario(conteudo))
    return extrair(docs, modelo).model_dump(mode="json")


def criar_app(armazenamento: Armazenamento | None = None, modelo: ModeloJSON | None = None,
              usar_ollama: bool = True) -> FastAPI:
    app = FastAPI(title="Agente SEI → SICI", docs_url=None, redoc_url=None, openapi_url=None)
    store = armazenamento or Armazenamento(PASTA_DADOS / "agente.db")
    fila: "queue.Queue[tuple[str, bytes]]" = queue.Queue()

    def obter_modelo() -> ModeloJSON | None:
        if modelo is not None:
            return modelo
        if not usar_ollama:
            return None
        o = Ollama()
        return o if o.disponivel() else None

    def trabalhador() -> None:
        # um processo por vez: OCR e modelo já usam todos os núcleos
        while True:
            id_, conteudo = fila.get()
            try:
                if not store.buscar(id_):  # apagado pelo "Limpar fila e histórico"
                    continue
                store.atualizar(id_, "processando")
                resultado = processar_pdf(conteudo, obter_modelo())
                store.atualizar(id_, "pronto", numero_sei=resultado["numero_sei"], resultado=resultado)
                store.auditar(resultado["numero_sei"], "extraido", {"documentos": len(resultado["documentos"])})
            except Exception as e:  # noqa: BLE001 - registrar qualquer falha e seguir a fila
                store.atualizar(id_, "erro", erro=type(e).__name__ + ": " + str(e)[:300])
            finally:
                del conteudo
                fila.task_done()

    threading.Thread(target=trabalhador, daemon=True).start()
    app.state.fila = fila
    app.state.store = store
    store.expurgar()

    def expurgar_sempre() -> None:
        while True:
            time.sleep(INTERVALO_EXPURGO)
            store.expurgar()

    threading.Thread(target=expurgar_sempre, daemon=True).start()

    @app.middleware("http")
    async def barrar_antes_de_ler(request: Request, chamar):
        """Como o envio fica em memória, recusa origem e tamanho antes de ler o corpo."""
        if not origem_permitida(request.headers.get("origin", "")):
            return JSONResponse({"detail": "Origem não permitida"}, 403)
        if request.method == "POST":
            tamanho = request.headers.get("content-length")
            if tamanho is None and "transfer-encoding" in request.headers:
                return JSONResponse({"detail": "Envio sem tamanho declarado"}, 411)
            if tamanho and int(tamanho) > TAMANHO_MAX + FOLGA_FORMULARIO:
                return JSONResponse({"detail": "PDF maior que 200 MB"}, 413)
        return await chamar(request)

    def so_extensao(request: Request) -> None:
        """Bloqueia sites abertos no navegador que tentem chamar o serviço local."""
        if not origem_permitida(request.headers.get("origin", "")):
            raise HTTPException(403, "Origem não permitida")
        if TOKEN and request.headers.get("x-agente-token") != TOKEN:
            raise HTTPException(401, "Token inválido")

    @app.get("/saude", dependencies=[Depends(so_extensao)])
    def saude() -> dict:
        return {"ok": True, "modelo_disponivel": obter_modelo() is not None, "na_fila": fila.qsize()}

    @app.post("/processos", status_code=202, dependencies=[Depends(so_extensao)])
    async def enviar(arquivo: UploadFile = File(...)) -> dict:
        conteudo = await arquivo.read(TAMANHO_MAX + 1)
        if len(conteudo) > TAMANHO_MAX:
            raise HTTPException(413, "PDF maior que 200 MB")
        if not conteudo.startswith(b"%PDF"):
            raise HTTPException(415, "O arquivo não é um PDF")
        id_ = uuid.uuid4().hex
        store.criar(id_)
        fila.put((id_, conteudo))
        return {"id": id_, "situacao": "na_fila", "posicao": fila.qsize()}

    @app.get("/processos", dependencies=[Depends(so_extensao)])
    def listar() -> list[dict]:
        store.expurgar()
        return store.listar()

    @app.delete("/processos", dependencies=[Depends(so_extensao)])
    def limpar() -> dict:
        """Esvazia a fila e apaga todos os resultados. O que já está sendo lido termina, mas é descartado."""
        while True:
            try:
                fila.get_nowait()
                fila.task_done()
            except queue.Empty:
                break
        apagados = store.apagar_tudo()
        store.auditar(None, "limpeza", {"apagados": apagados})
        return {"ok": True, "apagados": apagados}

    @app.get("/processos/{chave:path}", dependencies=[Depends(so_extensao)])
    def buscar(chave: str) -> dict:
        store.expurgar()
        item = store.buscar(chave)
        if not item:
            raise HTTPException(404, "Processo não encontrado")
        return item

    @app.post("/processos/{chave:path}/validado", dependencies=[Depends(so_extensao)])
    def validado(chave: str, resumo: dict | None = None) -> dict:
        """Chamado depois que o servidor salvou no SICI: apaga o resultado e registra a auditoria."""
        item = store.buscar(chave)
        if not item:
            raise HTTPException(404, "Processo não encontrado")
        store.auditar(item["numero_sei"], "validado", resumo)
        store.apagar(item["numero_sei"] or item["id"])  # inclui envios repetidos do mesmo processo
        return {"ok": True}

    return app


def principal() -> None:
    import uvicorn

    porta = int(os.environ.get("AGENTE_PORTA", "8765"))
    uvicorn.run(criar_app(), host="127.0.0.1", port=porta, log_level="info", access_log=False)
