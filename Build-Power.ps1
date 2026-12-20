param([Parameter(Mandatory=$true)][string]$IsccPath)
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$python=Join-Path $root '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python -PathType Leaf)) { throw 'Create the Python virtual environment first.' }
if (!(Test-Path -LiteralPath $IsccPath -PathType Leaf)) { throw 'Inno Setup compiler not found.' }
$release=Join-Path $root 'release\1.1.1'
$work=Join-Path $root 'build\v1.1.1'
New-Item -ItemType Directory -Force -Path $release,$work | Out-Null
& $python -B -m PyInstaller --noconfirm --clean --onefile --windowed --name PowerTimer --specpath $work --workpath $work --distpath $release --icon (Join-Path $root 'app.ico') --add-data ((Join-Path $root 'app.ico')+';.') (Join-Path $root 'main.py')
if($LASTEXITCODE -ne 0){throw 'Portable build failed.'}
$binary=Join-Path $release 'PowerTimer.exe'
$test=Start-Process -FilePath $binary -ArgumentList '--release-check' -WindowStyle Hidden -Wait -PassThru
if($test.ExitCode -ne 0){throw ('Packaged smoke test failed: '+$test.ExitCode)}
& $IsccPath (Join-Path $root 'installer-v1.1.1.iss')
if($LASTEXITCODE -ne 0){throw 'Installer build failed.'}
Get-FileHash -LiteralPath $binary,(Join-Path $release 'PowerTimer-Setup-v1.1.1.exe') -Algorithm SHA256
