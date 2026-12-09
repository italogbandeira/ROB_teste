"""Serviço local: recebe o PDF do processo da extensão e devolve os campos para o SICI.

Rodar:  python -m app   (dentro da pasta servico)
Escuta só em 127.0.0.1. Não aceita chamadas de páginas web, só da extensão.
"""
from __future__ import annotations

import os
import queue
import secrets
import threading
import time
from datetime import datetime, timezone
import uuid
from pathlib import Path

from starlette.concurrency import run_in_threadpool
from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from starlette.formparsers import MultiPartParser

from . import avaliacao, classificador, ficha, filtro, memoria, pdf, perguntar, planilha, planilha_saida
from .armazenamento import Armazenamento
from .extrator import consultas_previstas, extrair, paginas_para_reler
from .llm import ModeloJSON, Ollama
from .modelos import Ignorado, Marcador

PASTA_DADOS = Path(os.environ.get("AGENTE_DADOS", Path.home() / ".agente-sei-sici"))
TOKEN = os.environ.get("AGENTE_TOKEN", "")  # mesmo valor configurado na extensão


def carregar_token() -> str:
    """Código secreto que a extensão e o robô enviam em X-Agente-Token. Vem de AGENTE_TOKEN ou do arquivo
    `token.txt` na pasta de dados, criado com um valor aleatório na primeira vez. Sem ele, outra extensão
    instalada no navegador conseguiria ler os dados do agente."""
    if TOKEN:
        return TOKEN
    arquivo = PASTA_DADOS / "token.txt"
    if arquivo.exists() and (valor := arquivo.read_text(encoding="utf-8").strip()):
        return valor
    PASTA_DADOS.mkdir(parents=True, exist_ok=True)
    valor = secrets.token_urlsafe(32)
    arquivo.write_text(valor, encoding="utf-8")
    return valor
TAMANHO_MAX = 200 * 1024 * 1024
PLANILHA_MAX = 50 * 1024 * 1024
FOLGA_FORMULARIO = 1024 * 1024  # cabeçalhos do multipart em volta do PDF
INTERVALO_EXPURGO = 3600  # segundos
MAX_TEXTOS = 20  # processos com o texto das páginas na memória, para o chat
MAX_PDFS_EM_MEMORIA = 2  # PDFs esperando o robô concluir e guardar na pasta de dados

# Sem isto o Starlette grava em arquivo temporário todo envio maior que 1 MB.
MultiPartParser.spool_max_size = TAMANHO_MAX + FOLGA_FORMULARIO


HOSTS_PERMITIDOS = {"127.0.0.1", "localhost", "testserver"}  # testserver: cliente de teste do FastAPI


def host_permitido(host: str) -> bool:
    """Barra "DNS rebinding": site mau que aponta o próprio nome para 127.0.0.1 chega com outro Host."""
    return host.rsplit(":", 1)[0].strip("[]") in HOSTS_PERMITIDOS if host.count(":") <= 1 else False


def origem_permitida(origem: str) -> bool:
    return not origem or origem.startswith(("chrome-extension://", "extension://"))


class Pergunta(BaseModel):
    pergunta: str = Field(min_length=1, max_length=500)
    pergunta_anterior: str = Field("", max_length=500)
    resposta_anterior: str = Field("", max_length=4000)


def ler(conteudo: bytes, tudo: bool = False, avanco=None) -> tuple[list, list[dict]]:
    """Páginas lidas e documentos deixados de fora (com `tudo`, nenhum fica de fora)."""
    fora = [] if tudo else filtro.ignorados(conteudo)
    avisar = (lambda feito, total: avanco("leitura", feito, total)) if avanco else None
    return pdf.ler_paginas(conteudo, {n for d in fora for n in d["paginas"]}, avisar), fora


class Cronometro:
    """Passa as chamadas ao modelo adiante e mede cada uma."""

    def __init__(self, modelo: ModeloJSON, avisar=None):
        self.modelo, self.chamadas, self.segundos = modelo, 0, {}
        self.avisar = avisar  # avisar(consultas já feitas)

    def extrair(self, instrucao: str, texto: str, esquema: dict) -> dict:
        campos = esquema.get("properties", {})
        etapa = "ia_notas_s" if "itens" in campos else "ia_medico_s" if "nome_medico" in campos else "ia_autor_s"
        inicio = time.perf_counter()
        try:
            return self.modelo.extrair(instrucao, texto, esquema)
        finally:
            self.chamadas += 1
            self.segundos[etapa] = self.segundos.get(etapa, 0) + time.perf_counter() - inicio
            if self.avisar:
                self.avisar(self.chamadas)


def processar_pdf(conteudo: bytes, modelo: ModeloJSON | None, lido: tuple[list, list[dict]] | None = None,
                  avanco=None) -> dict:
    inicio = time.perf_counter()
    paginas, fora = lido or ler(conteudo, avanco=avanco)
    leitura = time.perf_counter() - inicio
    docs = classificador.separar(paginas, pdf.sumario(conteudo))
    pdf.reler_com_ocr(conteudo, paginas_para_reler(docs))
    cronometro = None
    if modelo is not None:
        previstas = consultas_previstas(docs)
        avisar = (lambda feitas: avanco("ia", feitas, max(previstas, feitas))) if avanco else None
        if avisar:
            avisar(0)
        cronometro = Cronometro(modelo, avisar)
    resultado = extrair(docs, cronometro, pdf.numero_do_carimbo(conteudo))
    resultado.tempos = {
        "leitura_s": round(leitura, 1), "paginas": len(paginas), "paginas_ocr": sum(p.ocr for p in paginas),
        "chamadas_ia": cronometro.chamadas if cronometro else 0,
        **{k: round(s, 1) for k, s in (cronometro.segundos.items() if cronometro else ())},
    }
    resultado.indice = [Marcador(titulo=t, inicio=p) for t, p in pdf.documentos_do_indice(conteudo)]
    if falhas := [p.numero for p in paginas if p.falhou]:
        resultado.avisos.append("ATENÇÃO: não consegui ler (OCR) as páginas " + ", ".join(map(str, falhas)) +
                                ". O texto delas não foi analisado: confira no processo.")
    if fora:
        total = sum(len(d["paginas"]) for d in fora)
        nomes = "; ".join(d["titulo"] for d in fora)
        resultado.ignorados = [Ignorado(**d) for d in fora]
        resultado.avisos.append(f"Não analisados ({len(fora)} documento(s), {total} página(s)): {nomes}")
    return resultado.model_dump(mode="json")


def criar_app(armazenamento: Armazenamento | None = None, modelo: ModeloJSON | None = None,
              usar_ollama: bool = True, token: str | None = None) -> FastAPI:
    app = FastAPI(title="Agente SEI → SICI", docs_url=None, redoc_url=None, openapi_url=None)
    store = armazenamento or Armazenamento(PASTA_DADOS / "agente.db")
    memoria.usar(store)
    fila: "queue.Queue[tuple[str, bytes, bool]]" = queue.Queue()

    def obter_modelo() -> ModeloJSON | None:
        if modelo is not None:
            return modelo
        if not usar_ollama:
            return None
        o = Ollama()
        return o if o.disponivel() else None

    # texto das páginas, para o chat: só na memória, some ao desligar o agente
    textos: dict[str, list] = {}
    pdfs: dict[str, bytes] = {}

    # progresso do que está sendo lido: só contagens, na memória
    andamento: dict[str, dict] = {}

    def acompanhar(id_: str, inicio: float):
        def avanco(etapa: str, feito: int, total: int) -> None:
            # as páginas valem os primeiros 35% da barra; o modelo, o resto
            base, peso = (0, 35) if etapa == "leitura" else (35, 64)
            andamento[id_] = {"etapa": etapa, "feito": feito, "total": total, "inicio": inicio,
                              "percentual": base + round(peso * feito / max(total, 1))}
        return avanco

    def com_andamento(item: dict) -> dict:
        a = andamento.get(item["id"])
        if a and item["situacao"] == "processando":
            item["andamento"] = {k: v for k, v in a.items() if k != "inicio"}
            item["andamento"]["segundos"] = int(time.perf_counter() - a["inicio"])
        return item

    def esquecer_textos() -> None:
        """Descarta o texto do que já foi validado, limpo ou venceu."""
        vivos = {p["id"] for p in store.listar()}
        for id_ in list(textos):
            if id_ not in vivos:
                textos.pop(id_, None)
        for id_ in list(pdfs):
            if id_ not in vivos:
                pdfs.pop(id_, None)

    def expurgar() -> None:
        store.expurgar()
        esquecer_textos()

    def trabalhador() -> None:
        # um processo por vez: OCR e modelo já usam todos os núcleos
        while True:
            id_, conteudo, tudo = fila.get()
            try:
                if not store.buscar(id_):  # apagado pelo "Limpar fila e histórico"
                    continue
                store.atualizar(id_, "processando")
                inicio = time.perf_counter()
                avanco = acompanhar(id_, inicio)
                lido = ler(conteudo, tudo, avanco)
                leitura = time.perf_counter() - inicio
                resultado = processar_pdf(conteudo, obter_modelo(), lido, avanco)
                resultado["tempos"]["leitura_s"] = round(leitura, 1)  # aqui a leitura foi feita antes
                resultado["tempos"]["total_s"] = round(time.perf_counter() - inicio, 1)
                textos[id_] = lido[0]
                pdfs[id_] = conteudo  # só até concluir/vencer: o robô guarda na pasta `dados`
                while len(pdfs) > MAX_PDFS_EM_MEMORIA:
                    pdfs.pop(next(iter(pdfs)))
                while len(textos) > MAX_TEXTOS:
                    textos.pop(next(iter(textos)))
                store.atualizar(id_, "pronto", numero_sei=resultado["numero_sei"], resultado=resultado)
                store.fichar(id_, ficha.montar(resultado))
                store.auditar(resultado["numero_sei"], "extraido",
                              {"documentos": len(resultado["documentos"]), **resultado["tempos"]})
            except Exception as e:  # noqa: BLE001 - registrar qualquer falha e seguir a fila
                store.atualizar(id_, "erro", erro=type(e).__name__ + ": " + str(e)[:300])
            finally:
                andamento.pop(id_, None)
                esquecer_textos()
                del conteudo
                fila.task_done()

    threading.Thread(target=trabalhador, daemon=True).start()
    app.state.fila = fila
    app.state.store = store
    app.state.textos = textos
    app.state.pdfs = pdfs
    store.expurgar()

    def expurgar_sempre() -> None:
        while True:
            time.sleep(INTERVALO_EXPURGO)
            expurgar()

    threading.Thread(target=expurgar_sempre, daemon=True).start()

    @app.middleware("http")
    async def barrar_antes_de_ler(request: Request, chamar):
        """Como o envio fica em memória, recusa origem e tamanho antes de ler o corpo."""
        if not host_permitido(request.headers.get("host", "")):
            return JSONResponse({"detail": "Host não permitido"}, 403)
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
        esperado = token or TOKEN
        if esperado and not secrets.compare_digest(request.headers.get("x-agente-token", ""), esperado):
            raise HTTPException(401, "Token inválido")

    @app.get("/saude", dependencies=[Depends(so_extensao)])
    def saude() -> dict:
        return {"ok": True, "modelo_disponivel": obter_modelo() is not None, "na_fila": fila.qsize()}

    @app.post("/planilha", dependencies=[Depends(so_extensao)])
    async def planilha_resumo(arquivo: UploadFile = File(...), data: str | None = None,
                              despendido: str | None = None, solicitado: str | None = None,
                              ano: int | None = None) -> dict:
        """Resumo por ano de uma planilha de processos. O arquivo só passa pela memória."""
        conteudo = await arquivo.read(PLANILHA_MAX + 1)
        if len(conteudo) > PLANILHA_MAX:
            raise HTTPException(413, "Planilha maior que 50 MB")
        try:
            return await run_in_threadpool(planilha.analisar, conteudo, arquivo.filename or "",
                                           data=data, despendido=despendido, solicitado=solicitado, ano_filtro=ano)
        except planilha.ErroPlanilha as e:
            raise HTTPException(422, str(e)) from e

    @app.post("/processos", status_code=202, dependencies=[Depends(so_extensao)])
    async def enviar(arquivo: UploadFile = File(...), tudo: bool = False) -> dict:
        conteudo = await arquivo.read(TAMANHO_MAX + 1)
        if len(conteudo) > TAMANHO_MAX:
            raise HTTPException(413, "PDF maior que 200 MB")
        if not conteudo.startswith(b"%PDF"):
            raise HTTPException(415, "O arquivo não é um PDF")
        id_ = uuid.uuid4().hex
        store.criar(id_)
        fila.put((id_, conteudo, tudo))
        return {"id": id_, "situacao": "na_fila", "posicao": fila.qsize()}

    @app.get("/processos", dependencies=[Depends(so_extensao)])
    def listar() -> list[dict]:
        expurgar()
        return [com_andamento(p) for p in store.listar()]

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
        textos.clear()
        store.auditar(None, "limpeza", {"apagados": apagados})
        return {"ok": True, "apagados": apagados}

    @app.get("/processos/{chave:path}", dependencies=[Depends(so_extensao)])
    def buscar(chave: str) -> dict:
        expurgar()
        item = store.buscar(chave)
        if not item:
            raise HTTPException(404, "Processo não encontrado")
        item["avaliacoes"] = store.avaliacoes_de(item["id"])
        return com_andamento(item)

    @app.post("/processos/{chave:path}/avaliar", dependencies=[Depends(so_extensao)])
    def avaliar(chave: str, a: avaliacao.Avaliacao) -> dict:
        item = store.buscar(chave)
        if not item:
            raise HTTPException(404, "Processo não encontrado")
        documento = a.documento if a.documento in avaliacao.DOCUMENTOS else None
        anterior = store.avaliar(item["id"], a.campo, a.situacao, documento, a.veredito, a.motivo)
        store.ficha_votar(item["id"], a.campo, a.veredito, a.motivo)
        for chave in memoria.tracos(a.campo, item.get("resultado")):  # só contadores, nunca valores
            base = memoria.campo_base(a.campo)
            if anterior:
                store.memoria_somar(base, chave, -(anterior == "certo"), -(anterior == "errado"))
            if a.veredito:
                store.memoria_somar(base, chave, a.veredito == "certo", a.veredito == "errado")
        return {"ok": True}

    @app.get("/fichas/exportar", dependencies=[Depends(so_extensao)])
    def exportar_fichas() -> dict:
        """Tudo que serve ao ciclo de melhoria, sem dado pessoal: fichas, placar e memória."""
        return {"gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "fichas": store.fichas_todas(), "placar": avaliacao.placar(store.avaliacoes()),
                "memoria": memoria.descrever(memoria.contagens())}

    @app.delete("/fichas", dependencies=[Depends(so_extensao)])
    def apagar_fichas() -> dict:
        return {"ok": True, "apagados": store.fichas_apagar()}

    @app.get("/memoria", dependencies=[Depends(so_extensao)])
    def ver_memoria() -> list[dict]:
        return memoria.descrever(memoria.contagens())

    @app.delete("/memoria", dependencies=[Depends(so_extensao)])
    def esquecer_memoria() -> dict:
        return {"ok": True, "apagados": store.memoria_apagar()}

    @app.get("/avaliacoes/placar", dependencies=[Depends(so_extensao)])
    def placar() -> dict:
        return avaliacao.placar(store.avaliacoes())

    @app.post("/processos/{chave:path}/concluir", dependencies=[Depends(so_extensao)])
    def concluir(chave: str) -> dict:
        """Modo automático (robô): grava a ficha de aprendizado e a linha na planilha da Área de Trabalho
        (com dado pessoal, só local) e apaga o resultado do agente."""
        item = store.buscar(chave)
        if not item:
            raise HTTPException(404, "Processo não encontrado")
        if item["situacao"] != "pronto" or not item.get("resultado"):
            raise HTTPException(409, "O processo ainda não está pronto")
        try:
            nome = planilha_saida.nome_do_arquivo(item["numero_sei"], item["id"])
            com_pdf = item["id"] in pdfs
            if com_pdf:
                planilha_saida.guardar_pdf(pdfs[item["id"]], nome)
            planilha_saida.relatorio_html(item["resultado"], nome, com_pdf)
            planilha_saida.acrescentar(item["resultado"], relatorio=nome)
        except OSError as e:
            raise HTTPException(500, f"Não consegui gravar a planilha: {type(e).__name__}") from e
        arquivo = None
        try:
            arquivo = ficha.salvar(item["id"], store.fichas_do(item["id"]))
        except OSError:
            pass
        store.auditar(item["numero_sei"], "concluido_automatico", None)
        store.apagar(item["numero_sei"] or item["id"])
        esquecer_textos()
        return {"ok": True, "aprendizado": arquivo.name if arquivo else None}

    @app.post("/processos/{chave:path}/validado", dependencies=[Depends(so_extensao)])
    def validado(chave: str, resumo: dict | None = None) -> dict:
        """Fim do processo ("Salvar aprendizado" no painel): grava a ficha de aprendizado, apaga o resultado e registra a auditoria."""
        item = store.buscar(chave)
        if not item:
            raise HTTPException(404, "Processo não encontrado")
        arquivo = None
        try:  # o aprendizado nunca atrapalha o fluxo: se não der para gravar, segue
            arquivo = ficha.salvar(item["id"], store.fichas_do(item["id"]))
        except OSError:
            pass
        store.auditar(item["numero_sei"], "validado", resumo)
        store.apagar(item["numero_sei"] or item["id"])  # inclui envios repetidos do mesmo processo
        esquecer_textos()
        return {"ok": True, "aprendizado": arquivo.name if arquivo else None}

    @app.post("/processos/{chave:path}/perguntar", dependencies=[Depends(so_extensao)])
    def conversar(chave: str, p: Pergunta) -> StreamingResponse:
        """Chat sobre um processo já lido. Pergunta e resposta não são gravadas."""
        expurgar()
        item = store.buscar(chave)
        if not item:
            raise HTTPException(404, "Processo não encontrado")
        paginas = textos.get(item["id"])
        if not paginas:
            raise HTTPException(409, "O texto deste processo não está na memória. Espere ficar pronto "
                                     "ou envie o PDF de novo.")
        o = Ollama()
        if not o.disponivel():
            raise HTTPException(503, "O Ollama não respondeu")
        usadas = perguntar.escolher_paginas(paginas, p.pergunta, anterior=p.pergunta_anterior)
        anterior = []
        if p.pergunta_anterior:
            anterior = [{"role": "user", "content": p.pergunta_anterior},
                        {"role": "assistant", "content": p.resposta_anterior[:1500]}]

        def pedacos():
            try:
                yield from perguntar.gerar_resposta(o, usadas, p.pergunta, anterior)
            except Exception:  # noqa: BLE001 - sem detalhes: o erro pode citar o texto
                yield "\n[Falha ao falar com o modelo]"

        cabecalho = {"X-Paginas": ",".join(str(x.numero) for x in usadas), "X-Total-Paginas": str(len(paginas))}
        return StreamingResponse(pedacos(), media_type="text/plain; charset=utf-8", headers=cabecalho)

    return app


def principal() -> None:
    import uvicorn

    porta = int(os.environ.get("AGENTE_PORTA", "8765"))
    token = carregar_token()
    print(f"Token do agente: arquivo {PASTA_DADOS / 'token.txt'} (cole na extensão: Opções > Token do agente)")
    uvicorn.run(criar_app(token=token), host="127.0.0.1", port=porta, log_level="info", access_log=False)
