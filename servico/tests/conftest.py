import json
import shutil
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "ficticios"))
sys.path.insert(0, str(RAIZ / "servico"))

import gerar  # noqa: E402


class ModeloFalso:
    """Faz o papel do Ollama nos testes: responde com o gabarito do caso fictício."""

    def __init__(self, caso):
        self.caso = caso
        self.chamadas = []

    def extrair(self, instrucao, texto, esquema):
        self.chamadas.append(instrucao[:30])
        props = esquema["properties"]
        if "itens" in props:
            return {"itens": [
                {"produto": i.produto, "quantidade": i.quantidade, "unidade": i.unidade,
                 "valor_unitario": i.valor_unitario, "valor_total": i.total}
                for i in self.caso.itens
            ]}
        if "nome_medico" in props:
            return {"nome_medico": self.caso.medico}
        return {"nome_autor": self.caso.nome_autor, "requerido": "UNIÃO"}


@pytest.fixture(scope="session")
def caso():
    return gerar.caso_ficticio()


@pytest.fixture(scope="session")
def pdf_digital(caso):
    import io
    buf = io.BytesIO()
    gerar.desenhar(caso, buf)
    return buf.getvalue()


@pytest.fixture(scope="session")
def pdf_escaneado(pdf_digital):
    if not shutil.which("tesseract"):
        pytest.skip("Tesseract não instalado")
    return gerar.escanear(pdf_digital)


@pytest.fixture
def modelo(caso):
    return ModeloFalso(caso)


@pytest.fixture(autouse=True)
def _aprendizado_em_pasta_temporaria(tmp_path, monkeypatch):
    """Os testes nunca escrevem na pasta `aprendizado` do repositório."""
    monkeypatch.setenv("AGENTE_APRENDIZADO", str(tmp_path / "aprendizado"))


@pytest.fixture(autouse=True)
def _planilha_em_pasta_temporaria(tmp_path, monkeypatch):
    """Os testes nunca escrevem (nem leem) na pasta `dados` da Área de Trabalho."""
    monkeypatch.setenv("AGENTE_PLANILHA_PASTA", str(tmp_path / "dados"))
