"""Extrai os campos do SICI dos documentos separados.

Regra geral: o que tem formato fixo (CPF, número CNJ, datas, CID, CRM, chave
da NF) sai por expressão regular e é conferido por código. O modelo local só é
usado para o que é texto livre (nomes, requerido, itens da nota fiscal), e esses
campos vão como "revisar" quando nenhuma regra consegue confirmá-los.
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from . import autoconferencia
from . import cid as tabela_cid
from . import memoria
from . import cruzamento, importacao, rename, secretaria
from . import validadores as v
from .classificador import CHECKLIST, DocumentoSeparado
from .llm import ErroModelo, ModeloJSON
from .tabela import trecho_dos_produtos
from .modelos import (
    Campo, Documento, Farmaceutico, Origem, Produto, Resultado, Situacao,
    Triagem, Valores,
)

RE_CPF = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
RE_CNJ = re.compile(r"\b\d{7}-?\d{2}\.?\d{4}\.?\d\.?\d{2}\.?\d{4}\b")
RE_SEI = re.compile(r"\b\d{10}\.\d{6}/\d{4}-\d{2}\b")
RE_DATA = re.compile(r"\b\d{2}/\d{2}/\d{4}\b")
RE_CID = re.compile(r"\bCID(?:\s*[-:]?\s*10)?\s*[:\-]?\s*([A-Z]\d{2}(?:\.\d)?)\b", re.I)
# aceita CRM, C.R.M. e CREMEPE, com UF solta ou entre parênteses e número com ponto ou espaço
_RE_CRM = re.compile(r"\b(?:C\.?\s?R\.?\s?M\.?|CREMEPE)\s*[-/]?\s*(?:\(?[A-Z]{2}\b\)?|[A-Z]{2}(?=\s*\d))?"
                    r"\s*[-/:]?\s*(?:n\.?\s*[ºo°]\.?\s*)?(\d{1,3}[. ]\d{3}|\d{3,7})\b", re.I)
class _BuscaCRM:
    """Como o regex do CRM, mas descarta o número que é só o começo de uma sequência maior de dígitos
    (o Cartão Nacional de Saúde tem 15) e o que vem logo depois de CNS/cartão/SUS/CPF/RG."""

    ROTULO_OUTRO = re.compile(r"(?:CNS|CART[AÃ]O|SUS|SA[UÚ]DE|CPF|RG)\W*$", re.I)

    @classmethod
    def finditer(cls, texto: str):
        for m in _RE_CRM.finditer(texto):
            if re.match(r"[ .\-]?\d", texto[m.end():m.end() + 2]):
                continue  # o número continua: não é CRM
            if cls.ROTULO_OUTRO.search(texto[max(0, m.start() - 12):m.start()]):
                continue  # "Cartão SUS CRM..." / "CNS: ..." mal lido
            yield m

    @classmethod
    def search(cls, texto: str):
        return next(cls.finditer(texto), None)


RE_CRM = _BuscaCRM
RE_SISBAJUD = re.compile(r"\bsisbajud\b", re.I)
RE_CHAVE = re.compile(r"((?:\d{4}\s?){10}\d{4})")
RE_TOTAL_NF = re.compile(r"VALOR\s+TOTAL\s+DA\s+NOTA\s*[:\n ]*\s*(?:R\$\s*)?(\d[\d. ]*,\s?\d{2})", re.I)
RE_TOTAL_CUPOM = re.compile(r"^\s*(?:VALOR\s+)?TOTAL\s*(?:R\$)?\s*(\d[\d. ]*,\s?\d{2})\s*$", re.I | re.M)
RE_DATA_HORA = re.compile(r"\b(\d{2}/\d{2}/\d{4})\s+\d{2}:\d{2}(?::\d{2})?\b")
RE_EMISSAO = re.compile(r"(?:DATA\s+(?:DA\s+)?EMISS[AÃ]O)\s*[:\n ]*\s*(\d{2}/\d{2}/\d{4})", re.I)
RE_REQUERIDO = re.compile(r"em face d[oae]s?\s+(UNI[AÃ]O|ESTADO DE PERNAMBUCO|MUNIC[IÍ]PIO DE [A-ZÀ-Ú ]+)", re.I)

RE_DOLAR = re.compile(r"\bUS\s?\$|\bUSD\b|\bU\$S?(?![A-Za-z])|\bd[oó]lar(?:es)?\b", re.I)
MOTIVO_DOLAR = "O documento fala em dólar: confira a moeda. O programa não converte, o número está como foi lido"
MOTIVO_FATURA = "Valor em dólar: fica fora da soma em reais. Use o que foi pago em reais (câmbio ou comprovante)"
# cobrança que não é medicamento nem insumo: não vira produto nem entra na soma
RE_SERVICO = re.compile(r"\b(?:ass?ess?oria|consultoria|honor[aá]rios?|servi[cç]os?|despacho|desembara[cç]o|"
                        r"intermedia[cç][aã]o|corretagem|comiss[aã]o|frete|seguro|taxas?|impostos?)\b", re.I)
RE_TEM_DOSE = re.compile(r"\d\s*(?:mg|mcg|g|ml|ui)\b", re.I)


def e_servico(nome: str) -> bool:
    """Com dose no nome é o remédio, mesmo que a linha cite frete ou serviço."""
    return bool(RE_SERVICO.search(nome)) and not RE_TEM_DOSE.search(nome)


RE_TITULO = re.compile(r"^(?:DR\(A\)|DRA|DR|DOUTORA|DOUTOR|DOUTOR\(A\)|SRA|SR|PROF)\.?\s+", re.I)


def limpar_nome(nome: str) -> str:
    """Tira títulos como 'Dr(a).' e espaços extras: o SICI guarda só o nome."""
    nome = " ".join(nome.split()).upper()
    while (m := RE_TITULO.match(nome)):
        nome = nome[m.end():]
    return nome


def _origem(doc: DocumentoSeparado, trecho: str) -> Origem:
    for p in doc.paginas:
        if trecho and trecho in p.texto:
            return Origem(documento=doc.tipo, pagina=p.numero)
    return Origem(documento=doc.tipo, pagina=doc.paginas[0].numero)


def _campo(valor: str | None, doc: DocumentoSeparado, trecho: str | None = None,
           ok: bool = True, motivo: str | None = None) -> Campo:
    if not valor:
        return Campo(motivo=motivo)
    return Campo(
        valor=valor,
        situacao=Situacao.CONFERIDO if ok else Situacao.REVISAR,
        origem=_origem(doc, trecho or valor),
        motivo=None if ok else motivo,
    )


def _escolher(candidatos: list[Campo], nome: str) -> Campo:
    """Junta o mesmo campo achado em vários documentos."""
    achados = [c for c in candidatos if c.valor]
    if not achados:
        return candidatos[0] if candidatos else Campo()
    valores = {v.digitos(c.valor) or c.valor.upper() for c in achados}
    melhor = next((c for c in achados if c.situacao == Situacao.CONFERIDO), achados[0])
    if len(valores) > 1:
        lista = ", ".join(sorted({c.valor for c in achados}))
        return melhor.model_copy(update={
            "situacao": Situacao.REVISAR,
            "motivo": f"{nome} diferente entre documentos: {lista}",
        })
    if len(achados) >= 2 and melhor.situacao == Situacao.REVISAR and melhor.motivo and "modelo" in melhor.motivo:
        # dois documentos concordam: confirma o que veio do modelo
        return melhor.model_copy(update={"situacao": Situacao.CONFERIDO, "motivo": None})
    return melhor


# ---------- esquemas para o modelo ----------

ESQUEMA_PARTES = {
    "type": "object",
    "properties": {
        "nome_autor": {"type": ["string", "null"]},
        "requerido": {"type": ["string", "null"], "enum": ["UNIÃO", "ESTADO", "MUNICÍPIO", None]},
    },
    "required": ["nome_autor", "requerido"],
}
INSTRUCAO_PARTES = (
    "Você lê documentos de processos judiciais de saúde. Responda só em JSON. "
    "nome_autor: nome completo da pessoa autora/paciente, em maiúsculas, exatamente como escrito. "
    "requerido: quem está no polo passivo (UNIÃO, ESTADO ou MUNICÍPIO). Use null se não estiver no texto."
)

ESQUEMA_MEDICO = {
    "type": "object",
    "properties": {"nome_medico": {"type": ["string", "null"]}},
    "required": ["nome_medico"],
}
INSTRUCAO_MEDICO = (
    "Responda só em JSON. nome_medico: nome completo do médico que assina o documento "
    "(perto do carimbo com CRM), em maiúsculas. Use null se não estiver no texto."
)

ESQUEMA_NF = {
    "type": "object",
    "properties": {
        "itens": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "produto": {"type": "string"},
                    "quantidade": {"type": ["number", "null"]},
                    "unidade": {"type": ["string", "null"]},
                    "valor_unitario": {"type": ["number", "null"]},
                    "valor_total": {"type": ["number", "null"]},
                },
                "required": ["produto", "quantidade", "unidade", "valor_unitario", "valor_total"],
            },
        }
    },
    "required": ["itens"],
}
INSTRUCAO_NF = (
    "Você lê o texto de uma nota fiscal (DANFE) ou cupom fiscal de farmácia, que pode ter erros de OCR. "
    "Responda só em JSON. "
    "Liste cada item da tabela de produtos: nome do produto como está escrito, quantidade, unidade "
    "(ex. CX, UN, FR), valor unitário e valor total do item, em reais, como números (1234.56). "
    "COPIE os números exatamente como estão escritos no texto. NUNCA calcule, estime ou corrija um "
    "valor a partir de outro. Se um valor estiver ilegível ou não aparecer, use null. "
    "Não invente itens. Não inclua frete, impostos ou totais da nota."
)


def _perguntar(modelo: ModeloJSON | None, instrucao: str, texto: str, esquema: dict[str, Any],
               avisos: list[str]) -> dict[str, Any]:
    if modelo is None:
        return {}
    try:
        return modelo.extrair(instrucao, texto[:12000], esquema)
    except ErroModelo as e:
        avisos.append(f"Modelo local falhou: {e}")
        return {}


# ---------- extração ----------

def extrair(docs: list[DocumentoSeparado], modelo: ModeloJSON | None,
            carimbo: tuple[str, int] | None = None) -> Resultado:
    avisos: list[str] = []
    if modelo is None:
        avisos.append("Modelo local indisponível: nomes e itens da NF não foram extraídos.")

    cand: dict[str, list[Campo]] = defaultdict(list)
    produtos: list[Produto] = []
    numero_sei: str | None = None
    if carimbo:  # nº do carimbo do rodapé: vale mais que qualquer número citado no texto
        numero_sei = carimbo[0]
        cand["numero_sei"].append(Campo(valor=numero_sei, situacao=Situacao.CONFERIDO,
                                        origem=Origem(documento="carimbo_sei", pagina=carimbo[1])))
    docs_partes: list[DocumentoSeparado] = []
    docs_medico: list[tuple[DocumentoSeparado, str, str]] = []  # documento, número, como está escrito
    notas: list[cruzamento.Nota] = []
    em_dolar: list[tuple[int, list[Produto]]] = []
    servicos: list[str] = []  # valores deixados de fora por serem serviço
    faturas: list[tuple[DocumentoSeparado, list[Produto]]] = []  # compradas em dólar

    for doc in docs:
        texto = doc.texto

        if numero_sei is None and (m := RE_SEI.search(texto)):
            numero_sei = m.group(0)
            cand["numero_sei"].append(_campo(numero_sei, doc, ok=v.numero_sei_valido(numero_sei)))

        if doc.tipo in {"oficio_pge", "peticao_inicial", "decisao_liminar", "decisao_judicial", "documentos_pessoais"}:
            for m in RE_CPF.finditer(texto):
                ok = v.cpf_valido(m.group(0))
                cand["cpf_autor"].append(_campo(v.formatar_cpf(m.group(0)), doc, m.group(0), ok,
                                                "CPF com dígito verificador inválido (erro de leitura?)"))
                break
            for m in RE_CNJ.finditer(texto):
                ok = v.cnj_valido(m.group(0))
                cand["numero_processo_judicial"].append(_campo(m.group(0), doc, ok=ok,
                                                               motivo="Número CNJ com dígito inválido"))
                break
            if m := RE_REQUERIDO.search(texto):
                bruto = m.group(1).upper()
                req = "UNIÃO" if bruto.startswith("UNI") else "ESTADO" if bruto.startswith("ESTADO") else "MUNICÍPIO"
                cand["requerido"].append(_campo(req, doc, m.group(0)))

            if doc.tipo != "documentos_pessoais":
                docs_partes.append(doc)

        if doc.tipo == "oficio_pge" and (m := RE_DATA.search(texto)):
            cand["data_envio_sei_pge"].append(_campo(m.group(0), doc, ok=v.data_valida(m.group(0)),
                                                     motivo="Data inválida ou futura"))

        if doc.tipo == "sisbajud":
            cand["tipo_constricao"].append(_campo("BLOQUEIO", doc, "SISBAJUD"))

        if doc.tipo in {"laudo", "prescricao"}:
            if m := RE_CID.search(texto):
                cid = m.group(1).upper()
                cand["cid"].append(_campo(cid, doc, m.group(1), v.cid_valido(cid), "CID em formato inválido"))
            if m := RE_CRM.search(texto):
                docs_medico.append((doc, v.digitos(m.group(1)), m.group(1)))

        if doc.tipo == "nota_fiscal":
            itens = _produtos_nf(doc, modelo, avisos, servicos)
            produtos.extend(itens)
            if importacao.fatura_em_dolar(texto):
                faturas.append((doc, itens))  # fora do cruzamento: os comprovantes são em reais
            else:
                notas.append(cruzamento.Nota(doc.paginas[0].numero, itens, _total_da_nota(doc.texto)))
                if itens and RE_DOLAR.search(texto):
                    em_dolar.append((doc.paginas[0].numero, itens))

    # O modelo é lento na CPU (~25 s por chamada): pergunta UMA vez no melhor documento e
    # confirma por busca de texto nos demais, o que é instantâneo.
    _partes(docs_partes, docs, modelo, cand, avisos)
    _medico(docs_medico, modelo, cand, avisos)
    _no_processo_inteiro(docs, cand)
    _cid_pela_doenca(docs, cand)
    if not any(c.valor for c in cand["tipo_constricao"]):  # regra da casa: SISBAJUD é sempre bloqueio
        for doc in docs:
            if m := RE_SISBAJUD.search(doc.texto):
                cand["tipo_constricao"].append(_campo("BLOQUEIO", doc, m.group(0)))
                break
    avisos.extend(cruzamento.cruzar(notas, docs))  # antes da consolidação dos valores
    # depois do cruzamento, para ele não devolver o valor a "conferido"
    for pagina, itens in em_dolar:
        avisos.append(f"ATENÇÃO: a nota da pág. {pagina} fala em dólar. Confira a moeda antes de usar o valor e a soma.")
        for item in itens:
            if item.valor.valor:
                item.valor.situacao, item.valor.motivo = Situacao.REVISAR, MOTIVO_DOLAR

    _importacao(faturas, docs, modelo, avisos)
    valores = _consolidar(produtos)
    if servicos:  # para ninguém usar a soma sem saber o que ficou de fora
        soma = valores.soma_valor_despendido
        if soma.valor:
            soma.situacao = Situacao.REVISAR
        soma.motivo = f"Não inclui serviço ({'; '.join(servicos)}): confira" + (f". {soma.motivo}" if soma.motivo else "")

    triagem = Triagem(
        cpf_autor=_escolher(cand["cpf_autor"], "CPF"),
        nome_autor=_escolher(cand["nome_autor"], "Nome"),
        numero_sei=_escolher(cand["numero_sei"], "Nº SEI"),
        numero_processo_judicial=_cnj_escolhido(cand["numero_processo_judicial"]),
        requerido=_escolher(cand["requerido"], "Requerido"),
        data_envio_sei_pge=_escolher(cand["data_envio_sei_pge"], "Data de envio"),
        tipo_constricao=_escolher(cand["tipo_constricao"], "Tipo de constrição"),
        checklist=_checklist(docs),
    )
    cid_final = _escolher(cand["cid"], "CID")
    if cid_final.valor and not (cid_final.motivo or "").count(" = ") and (descricao := tabela_cid.descricao(cid_final.valor)):
        cid_final.motivo = (cid_final.motivo + ". " if cid_final.motivo else "") + f"{cid_final.valor}: {descricao}"
    farm = Farmaceutico(cid=cid_final, crm=_escolher(cand["crm"], "CRM"), produtos=produtos)

    pelo_atc = set()
    historico = memoria.contagens()
    for item in produtos:
        item.rename, categoria = rename.consultar(item.produto.valor)
        if item.rename.valor and (chave := memoria.chave_remedio(item.produto.valor or "")):
            certos, errados = memoria.historico(historico, "produto.rename", chave)
            if certos or errados:
                item.rename.motivo = (item.rename.motivo + ". " if item.rename.motivo else "") + (
                    f"Histórico das suas marcações para este remédio: {certos} certo(s), {errados} errado(s)")
        if categoria:
            pelo_atc.add(categoria)
    destino = secretaria.sugerir(farm.cid, pelo_atc)

    resultado = Resultado(
        secretaria=destino,
        numero_sei=numero_sei,
        documentos=[Documento(tipo=d.tipo, paginas=[p.numero for p in d.paginas], ocr=d.ocr) for d in docs],
        triagem=triagem,
        farmaceutico=farm,
        valores=valores,
        avisos=avisos,
    )
    resultado.checagens = autoconferencia.conferir(resultado)
    return resultado


# Justiça de Pernambuco: TRF5 (JF de PE) = 4.05 e TJPE = 8.17. Número de outro tribunal costuma ser
# de recurso ou de processo citado (ex.: agravo no TRF4) e não o da ação.
TRIBUNAIS_DA_ACAO = {"405", "817"}


def _ordenar_cnj(candidatos: list[Campo], base: dict | None = None) -> list[Campo]:
    """Quando há mais de um número no processo, o da ação vem primeiro. Ordem: o que as marcações
    anteriores de certo/errado indicam (memoria.py), tribunal de Pernambuco, tipo de documento
    (ofício/petição antes de decisão) e por fim a ordem no PDF. O painel continua pedindo revisão."""
    base = memoria.contagens() if base is None else base

    def chave(c: Campo):
        d = v.digitos(c.valor or "")
        tribunal = d[13:16] if len(d) == 20 else ""
        tipo = c.origem.documento if c.origem else ""
        aprendido = memoria.peso_do_candidato(base, "numero_processo_judicial", [f"doc:{tipo}", f"tr:{tribunal}"])
        return (-round(aprendido, 2), tribunal not in TRIBUNAIS_DA_ACAO,
                PRIORIDADE_PARTES.index(tipo) if tipo in PRIORIDADE_PARTES else len(PRIORIDADE_PARTES))
    return sorted(candidatos, key=chave)  # sorted é estável: empate mantém a ordem do PDF


def _cnj_escolhido(candidatos: list[Campo]) -> Campo:
    base = memoria.contagens()
    ordenados = _ordenar_cnj(candidatos, base)
    campo = _escolher(ordenados, "Nº processo judicial")
    if campo.valor and ordenados[0] is not _ordenar_cnj(candidatos, {})[0]:  # a memória mudou a escolha
        campo.motivo = (campo.motivo + ". " if campo.motivo else "") + "Escolhido pelo que você marcou antes como certo/errado"
    return campo


PRIORIDADE_PARTES = ["oficio_pge", "peticao_inicial", "decisao_liminar", "decisao_judicial"]


def paginas_para_reler(docs: list[DocumentoSeparado], maximo: int = 6) -> list:
    """Sem CRM em laudo nem receita: o carimbo pode ser uma imagem numa página que tem texto,
    e essas não passam por OCR. Devolve as que vale ler de novo."""
    medicos = [d for d in docs if d.tipo in {"laudo", "prescricao"}]
    if any(RE_CRM.search(d.texto) for d in medicos):
        return []
    return [p for d in medicos for p in d.paginas if not p.ocr][:maximo]


def consultas_previstas(docs: list[DocumentoSeparado]) -> int:
    """Quantas vezes o modelo deve ser chamado, para a barra de progresso (pode repetir uma ou outra)."""
    notas = sum(d.tipo == "nota_fiscal" for d in docs)
    autor = any(d.tipo in PRIORIDADE_PARTES for d in docs)
    notas += any(d.tipo == "orcamento" for d in docs) and any(
        d.tipo == "nota_fiscal" and importacao.fatura_em_dolar(d.texto) for d in docs)
    medico = any(d.tipo in {"laudo", "prescricao"} and RE_CRM.search(d.texto) for d in docs)
    return notas + autor + medico


def _partes(docs_partes: list[DocumentoSeparado], todos: list[DocumentoSeparado], modelo: ModeloJSON | None,
            cand: dict[str, list[Campo]], avisos: list[str]) -> None:
    ordem = sorted(docs_partes, key=lambda d: PRIORIDADE_PARTES.index(d.tipo))
    for doc in ordem[:2]:  # no máximo 2 tentativas
        r = _perguntar(modelo, INSTRUCAO_PARTES, doc.texto, ESQUEMA_PARTES, avisos)
        if r.get("requerido") and not cand["requerido"]:
            cand["requerido"].append(_campo(r["requerido"], doc, ok=False, motivo="Requerido lido pelo modelo"))
        if not r.get("nome_autor"):
            continue
        nome = limpar_nome(r["nome_autor"])
        aparece = [d for d in todos if nome and nome in " ".join(d.texto.upper().split())]
        if len(aparece) >= 2:
            cand["nome_autor"].append(_campo(nome, doc))  # escrito igual em 2+ documentos
        else:
            cand["nome_autor"].append(_campo(
                nome, doc, ok=False,
                motivo="Nome lido pelo modelo" if aparece else "Nome lido pelo modelo e não encontrado igual no texto",
            ))
        return


def _no_processo_inteiro(docs: list[DocumentoSeparado], cand: dict[str, list[Campo]]) -> None:
    """Campo de formato fixo que não estava no documento esperado (nome não reconhecido, anexo
    misturado...): procura em todas as páginas. Vai sempre como "revisar", porque pode ser de outra pessoa."""
    buscas = [
        ("cpf_autor", RE_CPF, 0, v.cpf_valido, v.formatar_cpf),
        ("numero_processo_judicial", RE_CNJ, 0, v.cnj_valido, str),
        ("cid", RE_CID, 1, v.cid_valido, str.upper),
        ("crm", RE_CRM, 1, lambda _n: True, v.digitos),
    ]
    for chave, regex, grupo, valido, formatar in buscas:
        if any(c.valor for c in cand[chave]):
            continue
        achados: dict[str, list[tuple[DocumentoSeparado, str]]] = defaultdict(list)
        for doc in docs:
            for m in regex.finditer(doc.texto):
                bruto = m.group(grupo)
                if valido(bruto.upper()):
                    achados[formatar(bruto)].append((doc, bruto))
        if not achados:
            continue
        valor = max(achados, key=lambda x: len(achados[x]))
        motivo = "Achado fora dos documentos esperados: confira se é o dado certo"
        if len(achados) > 1:
            motivo += f" (há {len(achados)} valores diferentes no processo)"
        doc, trecho = achados[valor][0]
        cand[chave] = [_campo(valor, doc, trecho, ok=False, motivo=motivo)]


TIPOS_DA_DOENCA = ["laudo", "prescricao", "decisao_liminar", "decisao_judicial", "peticao_inicial"]


def _cid_pela_doenca(docs: list[DocumentoSeparado], cand: dict[str, list[Campo]]) -> None:
    """Sem CID escrito: procura o NOME da doença (ou a sigla, como DPOC) e sugere o código da
    categoria pela tabela CID-10. Sempre "revisar": a subdivisão (J44.0, J44.1...) é do médico."""
    if any(c.valor for c in cand["cid"]):
        return
    for tipo in TIPOS_DA_DOENCA:
        for doc in (d for d in docs if d.tipo == tipo):
            if achado := tabela_cid.sugerir(doc.texto):
                codigo, descricao = achado
                pagina = next((p.numero for p in doc.paginas if (a := tabela_cid.sugerir(p.texto)) and a[0] == codigo),
                              doc.paginas[0].numero)
                cand["cid"] = [Campo(valor=codigo, situacao=Situacao.REVISAR, origem=Origem(documento=doc.tipo, pagina=pagina),
                                     motivo=(f"CID não está escrito no processo. Sugerido pelo nome da doença no texto "
                                             f"({tabela_cid.EDICAO}): {codigo} = {descricao}. A subdivisão depende do médico"))]
                return


def _medico(docs_medico: list[tuple[DocumentoSeparado, str, str]], modelo: ModeloJSON | None,
            cand: dict[str, list[Campo]], avisos: list[str]) -> None:
    if not docs_medico:
        return
    base = memoria.contagens()  # o que já foi marcado certo/errado pesa antes do "laudo primeiro"
    docs_medico = sorted(docs_medico, key=lambda x: (-memoria.peso(base, "crm", f"doc:{x[0].tipo}"), x[0].tipo != "laudo"))
    doc, numero, escrito = docs_medico[0]
    numeros = {n for _d, n, _e in docs_medico}
    r = _perguntar(modelo, INSTRUCAO_MEDICO, doc.texto, ESQUEMA_MEDICO, avisos)
    nome = limpar_nome(r.get("nome_medico") or "")
    valor = f"{nome} - {numero}" if nome else numero
    if len(numeros) > 1:
        ok, motivo = False, f"CRM diferente entre documentos: {', '.join(sorted(numeros))}"
    else:
        ok, motivo = bool(nome) and nome in " ".join(doc.texto.upper().split()), "Confirmar nome do médico"
    cand["crm"].append(_campo(valor, doc, escrito, ok=ok, motivo=motivo))


def _importacao(faturas: list[tuple[DocumentoSeparado, list[Produto]]], docs: list[DocumentoSeparado],
                modelo: ModeloJSON | None, avisos: list[str]) -> None:
    if not faturas:
        return
    comprados = [item for _doc, itens in faturas for item in itens]
    for doc, _itens in faturas:
        frete = " O frete vem separado na fatura e não está nos itens." if importacao.tem_frete(doc.texto) else ""
        avisos.append(f"ATENÇÃO: a fatura da pág. {doc.paginas[0].numero} é em dólar e fica fora da soma em reais.{frete}")
    for doc in [d for d in docs if d.tipo == "orcamento"][:1]:
        pagina = doc.paginas[0].numero
        total = importacao.total_do_orcamento(doc)
        avisos.append(f"Há orçamento na pág. {pagina}{f', total {total}' if total else ''}: "
                      "é estimativa, não comprova gasto e não entra na soma.")
        orcados = _perguntar(modelo, INSTRUCAO_NF, trecho_dos_produtos(doc.texto), ESQUEMA_NF, avisos).get("itens", [])
        avisos.extend(importacao.comparar(orcados, comprados, pagina))
    reais = importacao.valores_em_reais(docs)
    avisos.append("Valores em reais que podem ser o pagamento: " + "; ".join(reais) if reais
                  else "Não achei contrato de câmbio nem comprovante em reais: confira no processo quanto foi pago.")


def _total_da_nota(texto: str) -> float | None:
    m = RE_TOTAL_NF.search(texto) or RE_TOTAL_CUPOM.search(texto)
    return v.ler_valor(m.group(1)) if m else None


def _produtos_nf(doc: DocumentoSeparado, modelo: ModeloJSON | None, avisos: list[str],
                 servicos: list[str]) -> list[Produto]:
    texto = doc.texto
    # DANFE tem "DATA DA EMISSÃO"; cupom fiscal só tem a data solta (ex. "20/04/2018 14:32:07")
    m_data = RE_EMISSAO.search(texto) or RE_DATA_HORA.search(texto) or RE_DATA.search(texto)
    data = m_data.group(1) if m_data and m_data.groups() else (m_data.group(0) if m_data else None)
    dolar = importacao.fatura_em_dolar(texto)
    if dolar:
        data = importacao.data_da_fatura(texto) or data
    total_nf = _total_da_nota(texto)
    m_chave = RE_CHAVE.search(texto)
    if m_chave and not v.chave_nfe_valida(m_chave.group(1)):
        avisos.append(f"Chave de acesso da NF (pág. {doc.paginas[0].numero}) com dígito inválido: conferir leitura")

    # o modelo só precisa da tabela; se o recorte não render item nenhum, tenta com a nota inteira
    recorte = trecho_dos_produtos(texto)
    itens = _perguntar(modelo, INSTRUCAO_NF, recorte, ESQUEMA_NF, avisos).get("itens", [])
    if not itens and recorte != texto:
        itens = _perguntar(modelo, INSTRUCAO_NF, texto, ESQUEMA_NF, avisos).get("itens", [])
    soma = round(sum(float(i.get("valor_total") or 0) for i in itens), 2)
    bate_total = total_nf is not None and abs(soma - total_nf) < 0.01
    if itens and total_nf is not None and not bate_total:
        avisos.append(f"Soma dos itens da NF (R$ {soma:.2f}) diferente do total da nota (R$ {total_nf:.2f})")

    # só agora: o serviço faz parte do total da nota e já entrou na conferência acima
    for item in [i for i in itens if e_servico(i.get("produto") or "")]:
        total = float(item.get("valor_total") or 0)
        moeda = "US$" if dolar else "R$"
        quanto = v.formatar_valor(total).replace("R$", moeda) if total else "valor não lido"
        servicos.append(quanto)
        avisos.append(f"Não contado como produto (pág. {doc.paginas[0].numero}): "
                      f"{(item.get('produto') or '').upper()}, {quanto}. É serviço, não medicamento.")
    itens = [i for i in itens if not e_servico(i.get("produto") or "")]

    produtos = []
    for item in itens:
        qtd, unit, tot = (float(item.get(k) or 0) for k in ("quantidade", "valor_unitario", "valor_total"))
        calculada = False
        if item.get("quantidade") is None and unit > 0 and tot > 0 and abs(tot / unit - round(tot / unit)) < 0.001:
            qtd, calculada = float(round(tot / unit)), True  # ilegível: deduz do total ÷ unitário
        conta_ok = abs(qtd * unit - tot) < 0.05
        ok = conta_ok and bate_total and not calculada
        if calculada:
            motivo = "Quantidade ilegível no documento: calculada por valor total ÷ unitário"
        elif conta_ok:
            motivo = None if ok else "Itens não somam o total da nota"
        else:
            motivo = "Quantidade × valor unitário não bate"
            if unit > 0 and abs(tot / unit - round(tot / unit)) < 0.001:
                # sugere, mas não corrige sozinho: o servidor decide
                motivo += f" (lido {qtd:g}, mas valor total ÷ unitário = {round(tot / unit)})"
        if item.get("quantidade") is None and not calculada:
            qtd_txt = None  # fica em branco para o servidor preencher
        else:
            qtd_txt = str(int(qtd)) if qtd.is_integer() else str(qtd)
        produtos.append(Produto(
            produto=_campo((item.get("produto") or "").upper(), doc, ok=False, motivo="Conferir nome do produto na lista do SICI"),
            objeto_ressarcimento=Campo(motivo="Escolher no SICI"),
            quantidade=_campo(qtd_txt, doc, ok=ok, motivo=motivo or "Quantidade ilegível"),
            unidade=_campo((item.get("unidade") or "").upper(), doc, ok=ok, motivo=motivo),
            valor=_campo(v.formatar_valor(tot).replace("R$", "US$") if tot else None, doc, ok=False, motivo=MOTIVO_FATURA)
            if dolar else
            _campo(v.formatar_valor(tot) if tot else None, doc, ok=ok, motivo=motivo or "Valor ilegível"),
            data_custeio=_campo(data, doc, ok=bool(data and v.data_valida(data)), motivo="Data de emissão inválida"),
        ))
    return produtos


def _checklist(docs: list[DocumentoSeparado]) -> dict[str, Campo]:
    itens: dict[str, Campo] = {}
    for tipo, rotulo in CHECKLIST.items():
        doc = next((d for d in docs if d.tipo == tipo), None)
        itens[rotulo] = (
            Campo(valor="sim", situacao=Situacao.REVISAR,
                  origem=Origem(documento=tipo, pagina=doc.paginas[0].numero),
                  motivo="Documento encontrado: confirmar se está completo")
            if doc else Campo(valor="não", situacao=Situacao.VAZIO, motivo="Não encontrado no processo")
        )
    return itens


def _consolidar(produtos: list[Produto]) -> Valores:
    """Totais calculados por código, nunca pelo modelo."""
    por_ano: dict[str, float] = defaultdict(float)
    em_dolar = [p for p in produtos if (p.valor.valor or "").startswith("US$")]
    produtos = [p for p in produtos if p not in em_dolar]
    if em_dolar and not produtos:
        return Valores(soma_valor_despendido=Campo(motivo="Só há valores em dólar: informe o que foi pago em reais"))
    for p in produtos:
        valor = v.ler_valor(p.valor.valor)
        data = v.ler_data(p.data_custeio.valor or "")
        if valor is None or data is None:
            continue
        por_ano[str(data.year)] += valor
    soma = round(sum(por_ano.values()), 2)
    todos_ok = not em_dolar and bool(produtos) and all(p.valor.situacao == Situacao.CONFERIDO for p in produtos)
    return Valores(
        consolidado_por_ano={ano: v.formatar_valor(t) for ano, t in sorted(por_ano.items())},
        soma_valor_despendido=Campo(
            valor=v.formatar_valor(soma) if produtos else None,
            situacao=(Situacao.CONFERIDO if todos_ok else Situacao.REVISAR) if produtos else Situacao.VAZIO,
            motivo=None if todos_ok else "Não inclui os itens em dólar" if em_dolar
            else "Depende de itens que precisam de revisão",
        ),
    )
