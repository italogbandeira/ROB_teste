"""Planilha com os dados lidos, para o pessoal conferir e copiar para o SICI.

ATENÇÃO: tem dado pessoal (CPF, nome, valores). Por isso só é gravada na máquina, na pasta `dados`
da Área de Trabalho (ou em AGENTE_PLANILHA_PASTA), fora do repositório. O programa só ESCREVE nela;
nada aqui lê de volta o conteúdo, e os testes usam uma pasta temporária.
"""
from __future__ import annotations

import ctypes
import os
import re
import sys
import uuid
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

NOME = "processos.xlsx"
AMARELO = PatternFill("solid", start_color="FFF2CC")   # revisar
CINZA = PatternFill("solid", start_color="E7E6E6")     # não achado / manual
COLUNAS = [
    ("Nº SEI", ("numero_sei",)), ("Nº processo judicial", ("triagem", "numero_processo_judicial")),
    ("CPF do autor", ("triagem", "cpf_autor")), ("Nome do autor", ("triagem", "nome_autor")),
    ("Requerido", ("triagem", "requerido")), ("Data de envio SEI (PGE)", ("triagem", "data_envio_sei_pge")),
    ("Tipo de constrição", ("triagem", "tipo_constricao")), ("CID", ("farmaceutico", "cid")),
    ("CRM", ("farmaceutico", "crm")), ("Secretaria no MS", ("secretaria",)),
    ("Soma do valor despendido", ("valores", "soma_valor_despendido")),
]
COLUNAS_PRODUTO = [("Produto", "produto"), ("Objeto do ressarcimento", "objeto_ressarcimento"),
                   ("Quantidade", "quantidade"), ("Unidade", "unidade"), ("Valor", "valor"),
                   ("Data de custeio", "data_custeio"), ("RENAME", "rename")]


def pasta_da_planilha() -> Path:
    """Pasta `dados` da Área de Trabalho (mesmo com a Área de Trabalho redirecionada pelo OneDrive)."""
    if env := os.environ.get("AGENTE_PLANILHA_PASTA"):
        return Path(env)
    desktop = Path.home() / "Desktop"
    if sys.platform == "win32":
        try:  # pasta "Desktop" conhecida do Windows
            from ctypes import wintypes
            guid = (ctypes.c_byte * 16)(*uuid.UUID("B4BFCC3A-DB2C-424C-B029-7FE99A87C641").bytes_le)
            caminho = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(guid, 0, wintypes.HANDLE(0), ctypes.byref(caminho)) == 0:
                desktop = Path(caminho.value)
        except Exception:  # noqa: BLE001 - qualquer falha cai no caminho padrão
            pass
    return desktop / "dados"


def _celula(valor: object) -> str:
    """Texto vindo de PDF nunca vira fórmula do Excel."""
    texto = "" if valor is None else str(valor)
    return "'" + texto if re.match(r"^[=+@\t\r]|^-(?!\d)", texto) else texto


def _pegar(r: dict, caminho: tuple[str, ...]):
    atual = r
    for k in caminho:
        atual = atual.get(k) if isinstance(atual, dict) else None
    return atual


def _preencher(ws, linha: int, coluna: int, campo) -> None:
    c = ws.cell(row=linha, column=coluna, value=_celula(campo.get("valor") if isinstance(campo, dict) else campo))
    if isinstance(campo, dict):
        if campo.get("situacao") == "revisar":
            c.fill = AMARELO
        elif campo.get("situacao") == "vazio":
            c.fill = CINZA


def _novo() -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = "Processos"
    ws.append([n for n, _ in COLUNAS] + ["Para revisar", "Onde achei", "Lido em", "Relatório com o PDF"])
    ws2 = wb.create_sheet("Produtos")
    ws2.append(["Nº SEI", "#"] + [n for n, _ in COLUNAS_PRODUTO])
    for folha in (ws, ws2):
        for c in folha[1]:
            c.font = Font(bold=True)
        folha.freeze_panes = "B2"
    return wb


def _acrescentar(wb: Workbook, r: dict, relatorio: str | None = None) -> None:
    ws, ws2 = wb["Processos"], wb["Produtos"]
    linha = ws.max_row + 1
    revisar, onde = [], []
    for i, (nome, caminho) in enumerate(COLUNAS, start=1):
        campo = _pegar(r, caminho)
        if caminho == ("numero_sei",):
            campo = {"valor": r.get("numero_sei"), "situacao": "conferido"}
        _preencher(ws, linha, i, campo)
        if isinstance(campo, dict):
            if campo.get("situacao") == "revisar":
                revisar.append(nome)
            if campo.get("origem"):
                onde.append(f"{nome}: {campo['origem']['documento']} pág. {campo['origem']['pagina']}")
    n = len(COLUNAS)
    ws.cell(row=linha, column=n + 1, value=_celula("; ".join(revisar)))
    ws.cell(row=linha, column=n + 2, value=_celula("; ".join(onde)))
    ws.cell(row=linha, column=n + 3, value=datetime.now().strftime("%d/%m/%Y %H:%M"))
    if relatorio:  # link relativo: abre a página do processo, que abre o PDF na página certa
        c = ws.cell(row=linha, column=n + 4, value="Abrir relatório")
        c.hyperlink = f"relatorios/{relatorio}.html"
        c.font = Font(color="0563C1", underline="single")
    for k, produto in enumerate(r["farmaceutico"]["produtos"], start=1):
        l2 = ws2.max_row + 1
        ws2.cell(row=l2, column=1, value=_celula(r.get("numero_sei")))
        ws2.cell(row=l2, column=2, value=k)
        for j, (_n, chave) in enumerate(COLUNAS_PRODUTO, start=3):
            _preencher(ws2, l2, j, produto.get(chave))
    for folha in (ws, ws2):
        for col in folha.columns:
            folha.column_dimensions[col[0].column_letter].width = min(48, max(12, *(len(str(c.value or "")) for c in col[:50])))


def acrescentar(r: dict, pasta: Path | None = None, relatorio: str | None = None) -> Path:
    """Acrescenta o processo à planilha. Se ela estiver aberta no Excel (bloqueada), grava uma
    planilha nova só com este processo para não perder nada."""
    pasta = pasta or pasta_da_planilha()
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / NOME
    wb = load_workbook(destino) if destino.exists() else _novo()
    _acrescentar(wb, r, relatorio)
    try:
        wb.save(destino)
        return destino
    except PermissionError:
        solta = pasta / f"processos_{datetime.now():%Y-%m-%d_%H%M%S}.xlsx"
        novo = _novo()
        _acrescentar(novo, r, relatorio)
        novo.save(solta)
        return solta


# ---------- PDF e relatório de cada processo (para o pessoal conferir sem procurar no SEI) ----------

def nome_do_arquivo(numero_sei: str | None, id_: str) -> str:
    """Número do processo como nome de arquivo (a barra não pode); sem número, um pedaço do id."""
    base = re.sub(r"[^0-9A-Za-z.\-]+", "-", numero_sei or "").strip("-.")
    return base or f"sem-numero-{id_[:8]}"


def guardar_pdf(conteudo: bytes, nome: str, pasta: Path | None = None) -> Path:
    """O PDF fica na pasta `pdfs`, ao lado da planilha, com o número do processo no nome."""
    pasta = (pasta or pasta_da_planilha()) / "pdfs"
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / f"{nome}.pdf"
    destino.write_bytes(conteudo)
    return destino


def _linhas_do_relatorio(r: dict) -> list[tuple[str, dict]]:
    t, f = r["triagem"], r["farmaceutico"]
    campos = [("Nº do processo judicial", t["numero_processo_judicial"]), ("CPF do autor", t["cpf_autor"]),
              ("Nome do autor", t["nome_autor"]), ("Requerido", t["requerido"]),
              ("Data de envio SEI (PGE)", t["data_envio_sei_pge"]), ("Tipo de constrição", t["tipo_constricao"]),
              ("CID", f["cid"]), ("CRM", f["crm"]), ("Secretaria no MS", r["secretaria"]),
              ("Soma do valor despendido", r["valores"]["soma_valor_despendido"])]
    for i, p in enumerate(f["produtos"], start=1):
        campos += [(f"Produto {i}: {rot}", p[chave]) for rot, chave in (
            ("produto", "produto"), ("quantidade", "quantidade"), ("unidade", "unidade"), ("valor", "valor"),
            ("data de custeio", "data_custeio"), ("RENAME", "rename"))]
    return campos


def relatorio_html(r: dict, nome: str, com_pdf: bool, pasta: Path | None = None) -> Path:
    """Uma página por processo: cada dado com o documento e a página, e um link que abre o PDF NA página."""
    from html import escape
    pasta = (pasta or pasta_da_planilha()) / "relatorios"
    pasta.mkdir(parents=True, exist_ok=True)
    linhas = []
    for rotulo, c in _linhas_do_relatorio(r):
        valor, sit, o = c.get("valor"), c.get("situacao"), c.get("origem")
        if not valor and not c.get("motivo"):
            continue
        onde = ""
        if o and com_pdf:
            onde = (f'<a href="../pdfs/{escape(nome)}.pdf#page={int(o["pagina"])}" target="_blank">'
                    f'{escape(o["documento"])} · pág. {int(o["pagina"])}</a>')
        elif o:
            onde = f'{escape(o["documento"])} · pág. {int(o["pagina"])}'
        classe = {"revisar": "rev", "vazio": "vaz"}.get(sit, "ok")
        linhas.append(f'<tr class="{classe}"><th>{escape(rotulo)}</th><td>{escape(valor or "")}</td>'
                      f'<td>{escape(sit or "")}</td><td>{onde}</td><td>{escape(c.get("motivo") or "")}</td></tr>')
    avisos = "".join(f"<li>{escape(a)}</li>" for a in r.get("avisos", []))
    titulo = escape(r.get("numero_sei") or "processo")
    pagina = f"""<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>{titulo}</title>
<style>body{{font:15px system-ui,sans-serif;margin:24px;color:#1c2430}}table{{border-collapse:collapse;width:100%}}
th,td{{border:1px solid #d5dbe4;padding:6px 9px;text-align:left;vertical-align:top}}th{{background:#f4f6fa;width:210px}}
.rev td,.rev th{{background:#fff7d6}}.vaz td,.vaz th{{background:#eee;color:#666}}a{{color:#1f4e8c}}</style>
<h1>Processo {titulo}</h1>
<p>Dados lidos pelo agente. Amarelo = conferir; cinza = não achado. O link abre o PDF na página de origem.</p>
<table><tr><th>Campo</th><th>Valor</th><th>Situação</th><th>Onde achei</th><th>Observação</th></tr>{''.join(linhas)}</table>
{f'<h2>Avisos</h2><ul>{avisos}</ul>' if avisos else ''}</html>"""
    destino = pasta / f"{nome}.html"
    destino.write_text(pagina, encoding="utf-8")
    return destino
