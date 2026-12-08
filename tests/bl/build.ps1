$ErrorActionPreference='Stop'
$vcvars='C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat'
$root=(Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
New-Item -ItemType Directory -Force -Path (Join-Path $root 'build') | Out-Null
Push-Location (Join-Path $root 'build')
try {
    $command='call "'+$vcvars+'" >nul && cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8 '
    $command+='..\core\board.cpp ..\core\rules.cpp ..\core\state.cpp ..\core\layout.cpp '
    $command+='..\tests\bl\library.cpp /Fe:bl_library.exe'
    & $env:ComSpec /d /s /c $command
    if ($LASTEXITCODE -ne 0) { throw 'BL library build failed' }
    & .\bl_library.exe --fixtures ..\config\ruleset-selfplay.json
    if ($LASTEXITCODE -ne 0) { throw 'BL fixtures failed' }
} finally { Pop-Location }
