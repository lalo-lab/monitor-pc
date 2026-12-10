# Crea el acceso directo en Inicio de Windows: el servidor arranca oculto al entrar en la sesion.
$inicio = [Environment]::GetFolderPath('Startup')
$lnk = Join-Path $inicio 'Monitor PC.lnk'
$w = New-Object -ComObject WScript.Shell
$s = $w.CreateShortcut($lnk)
$s.TargetPath = 'C:\python\pythonw.exe'
$s.Arguments = '"' + (Join-Path $PSScriptRoot 'servidor.py') + '"'
$s.WorkingDirectory = $PSScriptRoot
$s.Description = 'Monitor PC: responde solo cuando la app lo pide'
$s.Save()
Write-Host "Creado: $lnk"
# arrancarlo ya, si no esta escuchando
if (-not (Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue)) { Start-Process -FilePath $s.TargetPath -ArgumentList $s.Arguments -WorkingDirectory $PSScriptRoot; Write-Host 'Servidor arrancado' }
