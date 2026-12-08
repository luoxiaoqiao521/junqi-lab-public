$ErrorActionPreference='Stop'
$root=Resolve-Path (Join-Path $PSScriptRoot '../..')
$vcvars='C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat'
$build=New-Item -ItemType Directory -Force -Path (Join-Path $root 'build')
Push-Location $build.FullName
try {
  & $env:ComSpec /d /s /c ('call "'+$vcvars+'" >nul && cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8 ../core/board.cpp ../core/rules.cpp ../core/state.cpp ../core/layout.cpp ../tests/lad/design_probe.cpp /Fe:lad_design_probe.exe')
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  & ./lad_design_probe.exe ../config/ruleset.json
  exit $LASTEXITCODE
} finally { Pop-Location }
