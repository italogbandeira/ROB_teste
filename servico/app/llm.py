"""Cliente do Ollama local. Só aceita endereços de loopback."""
from __future__ import annotations

import json
import os
from typing import Any, Protocol
from urllib.parse import urlparse

import httpx

OLLAMA_URL = os.environ.get("AGENTE_OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODELO = os.environ.get("AGENTE_OLLAMA_MODELO", "qwen2.5:7b")
HOSTS_LOCAIS = {"127.0.0.1", "localhost", "::1"}


class ModeloJSON(Protocol):
    def extrair(self, instrucao: str, texto: str, esquema: dict[str, Any]) -> dict[str, Any]: ...


class ErroModelo(RuntimeError):
    pass


class Ollama:
    def __init__(self, url: str = OLLAMA_URL, modelo: str = OLLAMA_MODELO, timeout: float = 600):
        host = urlparse(url).hostname
        if host not in HOSTS_LOCAIS:
            # garante que nenhum texto de processo vai para fora da máquina
            raise ValueError(f"Ollama precisa estar em 127.0.0.1, não em {host!r}")
        self.url = url.rstrip("/")
        self.modelo = modelo
        self.timeout = timeout

    def extrair(self, instrucao: str, texto: str, esquema: dict[str, Any]) -> dict[str, Any]:
        corpo = {
            "model": self.modelo,
            "stream": False,
            "format": esquema,  # saída estruturada: o Ollama força o JSON neste formato
            "options": {"temperature": 0, "num_ctx": 8192},
            "messages": [
                {"role": "system", "content": instrucao},
                {"role": "user", "content": texto},
            ],
        }
        try:
            r = httpx.post(f"{self.url}/api/chat", json=corpo, timeout=self.timeout)
            r.raise_for_status()
            return json.loads(r.json()["message"]["content"])
        except (httpx.HTTPError, KeyError, json.JSONDecodeError) as e:
            raise ErroModelo(str(e)) from e

    def disponivel(self) -> bool:
        try:
            return httpx.get(f"{self.url}/api/tags", timeout=3).status_code == 200
        except httpx.HTTPError:
            return False
