"""Gera um processo SEI FICTÍCIO em PDF para desenvolver e testar o agente.

Todos os nomes, CPFs, CNPJs e números são inventados (com dígitos verificadores
válidos para exercitar as conferências). Nenhum dado real é usado.

Uso:
    python ficticios/gerar.py               -> ficticios/saida/processo_digital.pdf
                                               ficticios/saida/processo_escaneado.pdf
                                               ficticios/saida/gabarito.json
"""
from __future__ import annotations

import io
import json
import random
from dataclasses import asdict, dataclass, field
from pathlib import Path

import pymupdf
from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.pdfgen import canvas

SAIDA = Path(__file__).parent / "saida"


# ---------- números fictícios com dígito verificador válido ----------

def gerar_cpf(rng: random.Random) -> str:
    d = [rng.randint(0, 9) for _ in range(9)]
    for tam in (9, 10):
        soma = sum(d[i] * (tam + 1 - i) for i in range(tam))
        d.append((soma * 10) % 11 % 10)
    s = "".join(map(str, d))
    return f"{s[:3]}.{s[3:6]}.{s[6:9]}-{s[9:]}"


def gerar_cnpj(rng: random.Random) -> str:
    d = [rng.randint(0, 9) for _ in range(8)] + [0, 0, 0, 1]
    p1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    for pesos in (p1, [6] + p1):
        r = sum(a * b for a, b in zip(d, pesos)) % 11
        d.append(0 if r < 2 else 11 - r)
    s = "".join(map(str, d))
    return f"{s[:2]}.{s[2:5]}.{s[5:8]}/{s[8:12]}-{s[12:]}"


def gerar_cnj(rng: random.Random, ano: int) -> str:
    n = f"{rng.randint(1, 9999999):07d}"
    j, tr, o = "8", "17", f"{rng.randint(1, 9999):04d}"
    dv = 98 - int(n + str(ano) + j + tr + o + "00") % 97
    return f"{n}-{dv:02d}.{ano}.{j}.{tr}.{o}"


def gerar_chave_nfe(rng: random.Random, cnpj: str) -> str:
    base = "26" + "1804" + "".join(c for c in cnpj if c.isdigit()) + "55" + "001" + \
        f"{rng.randint(1, 999999999):09d}" + "1" + f"{rng.randint(0, 99999999):08d}"
    pesos = [2, 3, 4, 5, 6, 7, 8, 9]
    soma = sum(int(c) * pesos[i % 8] for i, c in enumerate(reversed(base)))
    r = soma % 11
    chave = base + str(0 if r < 2 else 11 - r)
    return " ".join(chave[i:i + 4] for i in range(0, 44, 4))


def brl(v: float) -> str:
    i, c = f"{v:,.2f}".split(".")
    return f"R$ {i.replace(',', '.')},{c}"


@dataclass
class Item:
    produto: str
    quantidade: int
    unidade: str
    valor_unitario: float

    @property
    def total(self) -> float:
        return round(self.quantidade * self.valor_unitario, 2)


@dataclass
class Caso:
    numero_sei: str
    nome_autor: str
    cpf_autor: str
    numero_processo_judicial: str
    requerido: str
    data_oficio_pge: str
    cid: str
    cid_descricao: str
    medico: str
    crm: str
    cnpj_farmacia: str
    chave_nfe: str
    data_nf: str
    itens: list[Item] = field(default_factory=list)


def caso_ficticio(semente: int = 7) -> Caso:
    rng = random.Random(semente)
    cnpj = gerar_cnpj(rng)
    return Caso(
        numero_sei=f"{rng.randint(10**9, 10**10 - 1)}.{rng.randint(0, 999999):06d}/2025-{rng.randint(10, 99)}",
        nome_autor="FULANA DE TAL FICTICIA",
        cpf_autor=gerar_cpf(rng),
        numero_processo_judicial=gerar_cnj(rng, 2018),
        requerido="UNIÃO",
        data_oficio_pge="30/06/2025",
        cid="C71",
        cid_descricao="Neoplasia maligna do encéfalo",
        medico="BELTRANO EXEMPLO DE SOUZA",
        crm=str(rng.randint(10000, 29999)),
        cnpj_farmacia=cnpj,
        chave_nfe=gerar_chave_nfe(rng, cnpj),
        data_nf="20/04/2018",
        itens=[
            Item("TEMOZOLOMIDA 250 MG CAPSULA", 8, "CX", 598.75),
            Item("ONDANSETRONA 8 MG COMPRIMIDO", 2, "CX", 37.50),
        ],
    )


# ---------- desenho dos documentos ----------

class Escritor:
    def __init__(self, c: canvas.Canvas, caso: Caso):
        self.c, self.caso, self.y = c, caso, 0.0

    def pagina(self) -> None:
        if self.y:
            self.c.showPage()
        self.y = A4[1] - 2.5 * cm
        self.c.setFont("Helvetica", 7)
        # carimbo que o SEI coloca em cada documento do PDF do processo
        self.c.drawString(2 * cm, 1.2 * cm, f"Processo nº {self.caso.numero_sei}  SEI  DOCUMENTO FICTÍCIO PARA TESTES")

    def linha(self, texto: str, tamanho: int = 11, negrito: bool = False, espaco: float = 0.6) -> None:
        self.c.setFont("Helvetica-Bold" if negrito else "Helvetica", tamanho)
        self.c.drawString(2 * cm, self.y, texto)
        self.y -= espaco * cm

    def paragrafo(self, texto: str, largura: int = 95) -> None:
        palavras, atual = texto.split(), ""
        for p in palavras:
            if len(atual) + len(p) + 1 > largura:
                self.linha(atual)
                atual = p
            else:
                atual = f"{atual} {p}".strip()
        if atual:
            self.linha(atual)
        self.y -= 0.3 * cm


def desenhar(caso: Caso, destino: io.BytesIO) -> None:
    c = canvas.Canvas(destino, pagesize=A4)
    e = Escritor(c, caso)
    total = sum(i.total for i in caso.itens)

    e.pagina()
    e.linha("EXCELENTÍSSIMO SENHOR DOUTOR JUIZ FEDERAL DA VARA FEDERAL DE PERNAMBUCO", 11, True, 1.2)
    e.linha("PETIÇÃO INICIAL", 12, True, 1)
    e.paragrafo(
        f"{caso.nome_autor}, brasileira, inscrita no CPF sob o nº {caso.cpf_autor}, vem propor AÇÃO DE "
        f"OBRIGAÇÃO DE FAZER COM PEDIDO DE TUTELA DE URGÊNCIA em face da UNIÃO, pelos fatos a seguir. "
        f"A autora é portadora de {caso.cid_descricao} (CID {caso.cid}) e necessita do medicamento "
        f"temozolomida, conforme prescrição médica anexa."
    )

    e.pagina()
    e.linha("PODER JUDICIÁRIO - JUSTIÇA FEDERAL", 11, True, 1)
    e.linha("DECISÃO LIMINAR", 12, True, 1)
    e.paragrafo(
        f"Processo nº {caso.numero_processo_judicial}. Autora: {caso.nome_autor}, CPF {caso.cpf_autor}. "
        f"Réu: UNIÃO. Presentes os requisitos, DEFIRO A LIMINAR para determinar o fornecimento do "
        f"medicamento temozolomida 250 mg à parte autora, no prazo de 10 dias."
    )

    e.pagina()
    e.linha("ORDEM JUDICIAL - SISBAJUD", 12, True, 1)
    e.paragrafo(
        f"Bloqueio de valores determinado no processo {caso.numero_processo_judicial} para custeio do "
        f"tratamento de {caso.nome_autor}. Valor bloqueado: {brl(total)}."
    )

    e.pagina()
    e.linha("PROCURADORIA GERAL DO ESTADO DE PERNAMBUCO", 12, True, 0.8)
    e.linha(f"Recife, {caso.data_oficio_pge}", 11, False, 1)
    e.linha("OFÍCIO Nº 123/2025 - PGE (FICTÍCIO)", 11, True, 1)
    e.paragrafo(
        f"Encaminhamos para análise de ressarcimento o processo judicial nº {caso.numero_processo_judicial}, "
        f"movido por {caso.nome_autor}, CPF {caso.cpf_autor}, em face da UNIÃO, no qual o Estado custeou "
        f"o tratamento por bloqueio judicial."
    )

    e.pagina()
    e.linha("LAUDO MÉDICO", 12, True, 1)
    e.paragrafo(
        f"Paciente: {caso.nome_autor}. Diagnóstico: {caso.cid_descricao}. CID-10: {caso.cid}. "
        f"Paciente em tratamento quimioterápico, com indicação de temozolomida 250 mg por 5 dias a cada ciclo."
    )
    e.y -= 1 * cm
    e.linha(f"Dr(a). {caso.medico}")
    e.linha(f"CRM-PE {caso.crm}")

    e.pagina()
    e.linha("RECEITUÁRIO - PRESCRIÇÃO MÉDICA", 12, True, 1)
    e.linha(f"Paciente: {caso.nome_autor}")
    e.linha("Uso contínuo:")
    e.linha("1) Temozolomida 250 mg ---- 1 cápsula ao dia por 5 dias")
    e.linha("2) Ondansetrona 8 mg ---- 1 comprimido antes da quimioterapia")
    e.linha(f"CID {caso.cid}")
    e.y -= 1 * cm
    e.linha(f"Dr(a). {caso.medico}")
    e.linha(f"CRM-PE {caso.crm}")

    e.pagina()
    e.linha("DANFE - DOCUMENTO AUXILIAR DA NOTA FISCAL ELETRÔNICA", 12, True, 0.8)
    e.linha("FARMÁCIA FICTÍCIA DE TESTES LTDA")
    e.linha(f"CNPJ: {caso.cnpj_farmacia}")
    e.linha("CHAVE DE ACESSO")
    e.linha(caso.chave_nfe)
    e.linha("DATA DA EMISSÃO")
    e.linha(caso.data_nf, 11, False, 1)
    e.linha(f"DESTINATÁRIO: {caso.nome_autor}   CPF: {caso.cpf_autor}", 10, False, 1)
    e.linha("DADOS DOS PRODUTOS", 10, True)
    e.linha("DESCRIÇÃO                                   UN    QTD     V. UNIT       V. TOTAL", 9, True)
    for item in caso.itens:
        e.linha(f"{item.produto:<42}  {item.unidade:<4}  {item.quantidade:>3}   "
                f"{brl(item.valor_unitario):>11}   {brl(item.total):>11}", 9)
    e.y -= 0.5 * cm
    e.linha("VALOR TOTAL DA NOTA", 10, True)
    e.linha(brl(total), 11, True)
    c.save()


def escanear(pdf_digital: bytes, semente: int = 3) -> bytes:
    """Simula um documento escaneado: imagem, levemente torto, com ruído."""
    rng = random.Random(semente)
    saida = pymupdf.open()
    with pymupdf.open(stream=pdf_digital, filetype="pdf") as doc:
        for pagina in doc:
            pix = pagina.get_pixmap(dpi=150, colorspace=pymupdf.csGRAY)
            img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("L")
            img = img.rotate(rng.uniform(-0.8, 0.8), fillcolor=255, expand=False)
            img = img.filter(ImageFilter.GaussianBlur(0.4))
            px = img.load()
            for _ in range(img.width * img.height // 400):
                px[rng.randrange(img.width), rng.randrange(img.height)] = rng.randint(120, 200)
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=70)
            nova = saida.new_page(width=pagina.rect.width, height=pagina.rect.height)
            nova.insert_image(nova.rect, stream=buf.getvalue())
    return saida.tobytes()


def gabarito(caso: Caso) -> dict:
    d = asdict(caso)
    d["itens"] = [{**asdict(i), "valor_total": i.total} for i in caso.itens]
    d["valor_total_nf"] = round(sum(i.total for i in caso.itens), 2)
    return d


def main() -> None:
    SAIDA.mkdir(exist_ok=True)
    caso = caso_ficticio()
    buf = io.BytesIO()
    desenhar(caso, buf)
    digital = buf.getvalue()
    (SAIDA / "processo_digital.pdf").write_bytes(digital)
    (SAIDA / "processo_escaneado.pdf").write_bytes(escanear(digital))
    (SAIDA / "gabarito.json").write_text(json.dumps(gabarito(caso), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Gerado em {SAIDA}")


if __name__ == "__main__":
    main()
