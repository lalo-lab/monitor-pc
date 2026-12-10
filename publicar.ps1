# Compila y publica una version nueva en GitHub Releases. La app la detecta sola al abrir.
# Uso: .\publicar.ps1 "Que cambio"   (antes: subir versionCode y versionName en app/build.gradle.kts)
param([Parameter(Mandatory = $true)][string]$Notas)
$ErrorActionPreference = 'Continue'
function Test-Ok($paso) { if ($LASTEXITCODE -ne 0) { throw "Fallo: $paso" } }
Set-Location $PSScriptRoot
$gh = 'C:\Program Files\GitHub CLI\gh.exe'; $git = 'C:\Program Files\Git\cmd\git.exe'
$env:PATH = "C:\Program Files\Git\cmd;$env:PATH"
$env:JAVA_HOME = 'C:\Program Files\Eclipse Adoptium\jdk-21.0.13.10002-hotspot'; $env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
$ver = (Select-String -Path app\build.gradle.kts -Pattern 'versionName = "(.+)"').Matches[0].Groups[1].Value
& $gh release view "v$ver" *> $null; if ($LASTEXITCODE -eq 0) { throw "La version v$ver ya existe: sube versionCode/versionName." }
.\gradlew.bat assembleRelease --console=plain; Test-Ok 'compilar'
New-Item -ItemType Directory -Force salida | Out-Null
Copy-Item app\build\outputs\apk\release\app-release.apk salida\monitor-pc.apk -Force
& $git add -A
& $git commit -m "Monitor PC $ver" -m $Notas -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
& $git push; Test-Ok 'git push'
& $gh release create "v$ver" salida\monitor-pc.apk --title "Monitor PC $ver" --notes $Notas; Test-Ok 'release'
Write-Host "Publicada v$ver"
