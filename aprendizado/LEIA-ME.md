# Aprendizado do agente

Cada processo concluído (depois de salvo no SICI) gera aqui um arquivo `AAAA-MM-DD_HHMMSS_<id>.json`
com a ficha de cada campo lido: de onde veio (documento e página), a regra usada, o que as conferências
automáticas acharam, o veredito certo/errado marcado no painel e o valor **só como molde**
(`#` no lugar de dígito, `x` no lugar de letra).

Não há nome, CPF, número de processo, número SEI nem valores. O nome do arquivo usa um pedaço de um
identificador aleatório, nunca o número SEI. Antes de fazer `git add`, dê uma olhada rápida nos arquivos.

Para melhorar as regras: leia os arquivos juntos e procure campos com `"veredito": "errado"`, olhando
`como`, `documento`, `pagina`, `checagens` e `motivo_agente`.

A pasta pode ser trocada com a variável de ambiente `AGENTE_APRENDIZADO`.
