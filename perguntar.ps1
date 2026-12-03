# Faz perguntas sobre um processo no terminal, com o modelo local.
# Com -Nota, você avalia cada resposta e vê o placar ao sair.
# Uso: .\perguntar.ps1 "C:\caminho\processo.pdf"   (ou sem nada, e arraste o arquivo quando pedir)
param([string]$Pdf, [switch]$Nota)
$extra = @(); if ($Nota) { $extra += "--nota" }
$raiz = $PSScriptRoot
$env:Path += ";$env:LOCALAPPDATA\Programs\Tesseract-OCR"
$env:PYTHONIOENCODING = "utf-8"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
if ($Pdf) { $Pdf = (Resolve-Path -LiteralPath $Pdf -ErrorAction SilentlyContinue).Path }
Push-Location (Join-Path $raiz "servico")
try {
    if ($Pdf) { & ".\.venv\Scripts\python.exe" -m app.perguntar @extra $Pdf }
    else { & ".\.venv\Scripts\python.exe" -m app.perguntar @extra }
} finally { Pop-Location }
