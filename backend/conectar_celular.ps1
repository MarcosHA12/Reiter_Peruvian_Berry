# Mantiene activo el puente USB (adb reverse) mientras el celular esté conectado.
# Uso:  .\conectar_celular.ps1    (déjalo abierto en una terminal; Ctrl+C para detenerlo)
$port = 8000
$adb = Join-Path $env:LOCALAPPDATA "Android\Sdk\platform-tools\adb.exe"
if (-not (Test-Path $adb)) { $adb = "adb" }

Write-Host "Puente USB: vigilando el celular (puerto $port). Ctrl+C para salir." -ForegroundColor Cyan
$esperando = $false
while ($true) {
    $linea = & $adb devices 2>$null | Select-String "\tdevice$" | Select-Object -First 1
    if ($linea) {
        $esperando = $false
        $serie = $linea.Line.Split("`t")[0]
        $lista = (& $adb -s $serie reverse --list 2>$null) -join " "
        if ($lista -notmatch "tcp:$port") {
            & $adb -s $serie reverse "tcp:$port" "tcp:$port" | Out-Null
            Write-Host ("{0}  Puente activado ({1}): en la app usa http://localhost:{2}" -f (Get-Date -Format "HH:mm:ss"), $serie, $port) -ForegroundColor Green
        }
    }
    elseif (-not $esperando) {
        $esperando = $true
        Write-Host "Esperando el celular (cable de datos y depuración USB activada)..." -ForegroundColor Yellow
    }
    Start-Sleep -Seconds 5
}