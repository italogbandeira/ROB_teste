"""Ficha de cada campo lido, para o ciclo de melhoria. Sem dado pessoal.

Grava COMO o agente achou (regra, documento, página), o que as conferências automáticas
acharam e o valor só como "molde" (dígitos viram #, letras viram x). Nome de remédio, destino,
requerido e tipo de constrição ficam como estão: não identificam ninguém.
Quando a pessoa marca certo/errado, o veredito entra na mesma ficha.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path

from .memoria import campo_base

COMO = {
    "cpf_autor": "regex de CPF com dígito verificador nos documentos da parte",
    "nome_autor": "modelo lê o nome no melhor documento da parte; confere por busca de texto nos demais",
    "numero_sei": "regex do número SEI no carimbo/rodapé",
    "numero_processo_judicial": "regex do número CNJ nos documentos da parte; vários: memória, tribunal de PE, tipo de documento",
    "requerido": "regex 'em face de' na petição/decisão",
    "data_envio_sei_pge": "primeira data do ofício da PGE",
    "tipo_constricao": "regra da casa: SISBAJUD no processo = bloqueio",
    "cid": "regex 'CID' em laudo/receita; sem ele, nome da doença na tabela CID-10",
    "crm": "regex de CRM em laudo/receita + nome do médico lido pelo modelo",
    "secretaria": "CID e código ATC do remédio na tabela de destino",
    "soma_valor_despendido": "soma por código dos valores dos produtos com data de custeio",
    "produto.produto": "modelo lê a tabela de itens da nota fiscal",
    "produto.quantidade": "modelo lê a tabela de itens da nota fiscal",
    "produto.unidade": "modelo lê a tabela de itens da nota fiscal",
    "produto.valor": "modelo lê a tabela de itens; confere com o total da nota e com o depósito",
    "produto.data_custeio": "data de emissão da nota fiscal",
    "produto.rename": "busca do princípio ativo na RENAME (marca via CMED)",
}
SEM_MOLDE = {"secretaria", "requerido", "tipo_constricao", "produto.produto", "produto.rename"}  # sem dado pessoal


def moldar(texto: str | None) -> str | None:
    """Dígito -> #, letra -> x/X; pontuação e espaços ficam (mostra o formato, não a pessoa)."""
    if texto is None:
        return None
    return re.sub(r"[a-zà-ú]", "x", re.sub(r"[A-ZÀ-Ú]", "X", re.sub(r"\d", "#", texto)))


def _texto_seguro(texto: str | None) -> str | None:
    """Mensagens do agente podem citar números do processo: dígitos viram # e e-mails somem."""
    if texto is None:
        return None
    return re.sub(r"\d", "#", re.sub(r"\S+@\S+", "[e-mail]", texto))


PALAVRA_PESSOAL = re.compile(
    r"(?i)\b(paciente|autora?|sra?|senhora?|nome|cpf|rg|rua|avenida|nascid[oa]|nascimento|dra?|crm|"
    r"filh[oa] de|menor|genitora?|requerente)\b"
)


def _sem_numero_longo(texto: str | None) -> str | None:
    """Campo mantido como está (nome de remédio, destino): só tira sequências longas de dígitos
    (código, registro, número de documento)."""
    if texto is None:
        return None
    if len(texto.split()) > 10 or PALAVRA_PESSOAL.search(texto):
        return "[texto livre]"
    return re.sub(r"\d{6,}", "#", texto)


def _campos(r: dict) -> list[tuple[str, dict]]:
    t, f = r["triagem"], r["farmaceutico"]
    saida = [(k, t[k]) for k in ("cpf_autor", "nome_autor", "numero_sei", "numero_processo_judicial", "requerido",
                                  "data_envio_sei_pge", "tipo_constricao")]
    saida += [("cid", f["cid"]), ("crm", f["crm"]), ("secretaria", r["secretaria"]),
              ("soma_valor_despendido", r["valores"]["soma_valor_despendido"])]
    for i, p in enumerate(f["produtos"], start=1):
        saida += [(f"produto{i}.{k}", p[k]) for k in ("produto", "quantidade", "unidade", "valor", "data_custeio", "rename")]
    return saida


def montar(r: dict) -> list[dict]:
    checagens = r.get("checagens") or {}
    fichas = []
    for campo, c in _campos(r):
        base = campo_base(campo)
        origem = c.get("origem") or {}
        valor = c.get("valor")
        fichas.append({
            "campo": campo,
            "situacao": c.get("situacao"),
            "documento": origem.get("documento"),
            "pagina": origem.get("pagina"),
            "como": COMO.get(base, ""),
            "molde": _sem_numero_longo(valor) if base in SEM_MOLDE else moldar(valor),
            "motivo_agente": _texto_seguro(c.get("motivo")),
            "checagens": checagens.get(campo, []),
        })
    return fichas


def pasta_do_aprendizado() -> Path:
    """Por padrão, a pasta `aprendizado` na raiz do repositório (vai junto no git, sem dado pessoal)."""
    return Path(os.environ.get("AGENTE_APRENDIZADO") or Path(__file__).resolve().parents[2] / "aprendizado")


def salvar(processo: str, fichas: list[dict], pasta: Path | None = None) -> Path | None:
    """Um JSON por processo concluído. O nome usa só um pedaço do id aleatório (nunca o número SEI)."""
    if not fichas:
        return None
    pasta = pasta or pasta_do_aprendizado()
    pasta.mkdir(parents=True, exist_ok=True)
    agora = datetime.now()
    arquivo = pasta / f"{agora:%Y-%m-%d_%H%M%S}_{processo[:8]}.json"
    limpas = [{k: v for k, v in f.items() if k not in {"processo"}} for f in fichas]
    arquivo.write_text(json.dumps({"gerado_em": agora.isoformat(timespec="seconds"), "fichas": limpas},
                                  ensure_ascii=False, indent=2), encoding="utf-8")
    return arquivo
