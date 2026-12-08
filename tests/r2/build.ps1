$ErrorActionPreference='Stop'
$root=Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$vcvars='C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat'
Push-Location (Join-Path $root 'build')
try {
    $flags='/nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8'
    $sources='..\core\board.cpp ..\core\rules.cpp ..\core\state.cpp ..\core\layout.cpp ..\tests\r2\repetition.cpp'
    & $env:ComSpec /d /s /c ('call "'+$vcvars+'" >nul && cl '+$flags+' '+$sources+' /Fe:r2_repetition.exe')
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & .\r2_repetition.exe fixtures
    exit $LASTEXITCODE
} finally { Pop-Location }
