"""Certo/errado marcado no painel (processo fictício)."""
from tests.test_api import EXT, cliente, esperar  # noqa: F401 - cliente é fixture


def test_marcar_trocar_e_placar(cliente, pdf_digital):  # noqa: F811
    c, _app = cliente
    id_ = c.post("/processos", files={"arquivo": ("p.pdf", pdf_digital, "application/pdf")}, headers=EXT).json()["id"]
    esperar(c, id_)

    def marcar(**k):
        corpo = {"situacao": "conferido", "documento": "nota_fiscal", **k}
        return c.post(f"/processos/{id_}/avaliar", json=corpo, headers=EXT).status_code

    assert marcar(campo="produto1.valor", veredito="certo") == 200
    assert marcar(campo="produto2.valor", veredito="errado", motivo="valor_errado") == 200
    assert marcar(campo="cid", veredito="errado", motivo="valor_errado") == 200
    assert marcar(campo="cid", veredito=None) == 200  # desfez
    # nada de texto livre: nem como campo, nem como motivo, nem como documento
    assert marcar(campo="maria da silva", veredito="certo") == 422
    assert marcar(campo="cid", veredito="errado", motivo="o nome certo é outro") == 422
    assert marcar(campo="crm", veredito="certo", documento="texto qualquer") == 200

    assert c.get(f"/processos/{id_}", headers=EXT).json()["avaliacoes"]["produto2.valor"]["veredito"] == "errado"
    p = c.get("/avaliacoes/placar", headers=EXT).json()
    assert (p["certos"], p["errados"], p["conferidos_errados"]) == (2, 1, 1)
    assert p["campos"][0] == {"campo": "produto.valor", "certos": 1, "errados": 1,
                              "detalhes": {"valor errado (nota_fiscal)": 1}}
    assert "texto qualquer" not in str(c.app.state.store.avaliacoes())

    # o placar sobrevive à limpeza dos resultados
    c.delete("/processos", headers=EXT)
    assert c.get("/avaliacoes/placar", headers=EXT).json()["certos"] == 2
