"""Formato do resultado que a extensão recebe para preencher o SICI."""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Situacao(str, Enum):
    CONFERIDO = "conferido"  # passou nas regras: verde no SICI
    REVISAR = "revisar"      # extraído, mas uma regra falhou ou veio só do modelo: amarelo
    VAZIO = "vazio"          # não encontrado ou campo manual


class Origem(BaseModel):
    documento: str           # tipo do documento, ex. "nota_fiscal"
    pagina: int              # página no PDF do processo, começando em 1


class Campo(BaseModel):
    valor: str | None = None
    situacao: Situacao = Situacao.VAZIO
    origem: Origem | None = None
    motivo: str | None = None   # por que está em "revisar"


class Produto(BaseModel):
    produto: Campo = Field(default_factory=Campo)
    objeto_ressarcimento: Campo = Field(default_factory=Campo)
    quantidade: Campo = Field(default_factory=Campo)
    unidade: Campo = Field(default_factory=Campo)
    valor: Campo = Field(default_factory=Campo)
    data_custeio: Campo = Field(default_factory=Campo)
    rename: Campo = Field(default_factory=Campo)  # o que a planilha da RENAME diz do produto


class Triagem(BaseModel):
    cpf_autor: Campo = Field(default_factory=Campo)
    nome_autor: Campo = Field(default_factory=Campo)
    numero_sei: Campo = Field(default_factory=Campo)
    numero_processo_judicial: Campo = Field(default_factory=Campo)
    requerido: Campo = Field(default_factory=Campo)
    data_envio_sei_pge: Campo = Field(default_factory=Campo)
    tipo_constricao: Campo = Field(default_factory=Campo)
    checklist: dict[str, Campo] = Field(default_factory=dict)


class Farmaceutico(BaseModel):
    cid: Campo = Field(default_factory=Campo)
    crm: Campo = Field(default_factory=Campo)
    produtos: list[Produto] = Field(default_factory=list)


class Valores(BaseModel):
    consolidado_por_ano: dict[str, str] = Field(default_factory=dict)
    soma_valor_despendido: Campo = Field(default_factory=Campo)


class Documento(BaseModel):
    tipo: str
    paginas: list[int]
    ocr: bool


class Ignorado(BaseModel):
    titulo: str
    paginas: list[int]


class Marcador(BaseModel):
    titulo: str              # nome do documento na árvore do SEI
    inicio: int              # primeira página dele no PDF do processo


class Resultado(BaseModel):
    numero_sei: str | None
    documentos: list[Documento]
    triagem: Triagem
    farmaceutico: Farmaceutico
    valores: Valores
    secretaria: Campo = Field(default_factory=Campo)  # destino no Ministério da Saúde
    tempos: dict[str, float] = Field(default_factory=dict)  # segundos por etapa, sem dado pessoal
    avisos: list[str] = Field(default_factory=list)
    checagens: dict[str, list[str]] = Field(default_factory=dict)  # conferências automáticas por campo, sem valores
    indice: list[Marcador] = Field(default_factory=list)  # para achar a página no SEI
    ignorados: list[Ignorado] = Field(default_factory=list)  # não lidos (defesas, recursos...)
