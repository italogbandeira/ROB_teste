"""Progresso informado durante a leitura (processo fictício)."""
from app.main import processar_pdf


def test_avisa_paginas_e_consultas(pdf_digital, modelo):
    passos = []
    processar_pdf(pdf_digital, modelo, avanco=lambda *a: passos.append(a))
    leitura = [(f, t) for e, f, t in passos if e == "leitura"]
    ia = [(f, t) for e, f, t in passos if e == "ia"]
    assert leitura[0] == (0, 7) and leitura[-1] == (7, 7)
    assert [f for f, _t in leitura] == list(range(8))
    assert ia[0][0] == 0 and ia[-1][0] >= 1 and all(f <= t for f, t in ia)
