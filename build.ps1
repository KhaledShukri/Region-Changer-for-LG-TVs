# Builds dist\Region-Changer-for-LG-TVs-Setup.exe in a clean environment. Stops at the first problem.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
function Invoke-Step($name, $block) { Write-Host "== $name"; & $block; if ($LASTEXITCODE) { throw "$name failed" } }
$python = 'build\venv\Scripts\python.exe'
if (!(Test-Path $python)) { Invoke-Step 'Environment' { py -3.12 -m venv build\venv } }
Invoke-Step 'Packages' { & $python -m pip install --disable-pip-version-check -q -r requirements.txt }
Invoke-Step 'Tests' { & $python -m unittest discover -s tests }
$version = & $python -c 'import app; print(app.VERSION)'
Invoke-Step 'Program' { & $python -m PyInstaller --noconfirm --clean --log-level WARN --windowed --name 'Region Changer for LG TVs' --icon "$PSScriptRoot\icon.ico" --add-data "$PSScriptRoot\change_region.sh;." --add-data "$PSScriptRoot\icon.ico;." --add-data "$PSScriptRoot\LICENSE;." --collect-data customtkinter --distpath build\program --workpath build\work --specpath build main.py }
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (!$iscc) { throw 'Inno Setup 6 is not installed: https://jrsoftware.org/isinfo.php' }
Invoke-Step 'Installer' { & $iscc /Q "/DVersion=$version" installer.iss }
$setup = 'dist\Region-Changer-for-LG-TVs-Setup.exe'
$hash = (Get-FileHash $setup).Hash.ToLower()
"$hash  Region-Changer-for-LG-TVs-Setup.exe" | Out-File -Encoding ascii dist\SHA256SUMS.txt
Write-Host "Ready: $setup, version $version, SHA256 $hash"
