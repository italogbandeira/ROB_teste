# Liga o agente e as páginas de teste (SEI e SICI simulados), cada um numa janela.
# Uso: na pasta ROB, clique com o botão direito > "Executar com o PowerShell", ou rode .\iniciar.ps1
$raiz = $PSScriptRoot
$python = Join-Path $raiz "servico\.venv\Scripts\python.exe"
$tesseract = Join-Path $env:LOCALAPPDATA "Programs\Tesseract-OCR"

if (-not (Test-Path $python)) { Write-Host "Não achei $python. Veja a instalação no README."; pause; exit 1 }

function Test-Porta($porta) { [bool](Get-NetTCPConnection -LocalPort $porta -State Listen -ErrorAction SilentlyContinue) }

if (Test-Porta 8765) { Write-Host "O agente já está ligado." }
else {
  Start-Process powershell -ArgumentList "-NoExit", "-Command",
    "`$host.UI.RawUI.WindowTitle='Agente (servico)'; `$env:Path += ';$tesseract'; Set-Location '$raiz\servico'; & '$python' -m app"
}
if (Test-Porta 8080) { Write-Host "As páginas de teste já estão ligadas." }
else {
  Start-Process powershell -ArgumentList "-NoExit", "-Command",
    "`$host.UI.RawUI.WindowTitle='Paginas de teste'; & '$python' -m http.server 8080 --bind 127.0.0.1 --directory '$raiz\ferramentas'"
}

Write-Host "Feche as janelas 'Agente (servico)' e 'Paginas de teste' para desligar."
Write-Host "SEI simulado:  http://127.0.0.1:8080/sei-simulado/sei/"
Write-Host "SICI simulado: http://127.0.0.1:8080/sici-simulado/"
Start-Sleep -Seconds 6   # tempo de ler antes de a janela do atalho fechar
