param([switch]$Fast,[string]$Plan)
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot -Parent
$buildArgs=@('build')
if($Plan){$buildArgs+=@('--plan',$Plan)}
& python -B -X utf8 (Join-Path $PSScriptRoot 'fast_check.py') @buildArgs
if($LASTEXITCODE -ne 0){throw 'Native build failed'}
$run=if($Fast){(Get-Content -LiteralPath $Plan -Raw | ConvertFrom-Json).run}
Push-Location (Join-Path $root 'build')
try {
  if(!$Fast -or 'core_smoke' -in $run){
    & .\core_smoke.exe
    if($LASTEXITCODE -ne 0){throw 'Smoke failed'}
  }
  if(!$Fast -or 'mvp_core' -in $run){
    & .\mvp_core.exe
    if($LASTEXITCODE -ne 0){throw 'MVP tests failed'}
  }
  if(!$Fast -or 'c2_evidence_tests' -in $run){
    foreach($profile in @('ruleset-selfplay.json','ruleset-selfplay-reveal.json')) {
      Write-Output "C2 evidence fixtures $profile"
      & .\c2_evidence_tests.exe (Join-Path $root ('config\'+$profile))
      if($LASTEXITCODE -ne 0){throw 'C2 evidence tests failed'}
    }
  }
  & .\full_information_endgame_bench.exe (Join-Path $root 'config\ruleset-selfplay.json') --fixtures `
    (Join-Path $root 'config\observation-full.json') (Join-Path $root 'config\observation-reveal.json')
  if($LASTEXITCODE -ne 0){throw 'C5 full-information fixtures failed'}
  if(!$Fast -or 'c5b_review_fixtures' -in $run){
    & .\c5b_review_fixtures.exe (Join-Path $root 'config\ruleset-selfplay.json')
    if($LASTEXITCODE -ne 0){throw 'C5b review taxonomy fixtures failed'}
  }
  if(!$Fast -or 'p0_3_conversion' -in $run){
    & .\p0_3_conversion.exe --fixtures (Join-Path $root 'config\ruleset-selfplay.json')
    if($LASTEXITCODE -ne 0){throw 'P0-3 conversion fixtures failed'}
  }
  if(!$Fast -or 'p0_3b_certified_win' -in $run){
    & .\p0_3b_certified_win.exe --fixtures (Join-Path $root 'config\ruleset-selfplay.json')
    if($LASTEXITCODE -ne 0){throw 'P0-3b certified win fixtures failed'}
    foreach($profile in @('ruleset-selfplay.json','ruleset-selfplay-reveal.json')) {
      & .\p0_3b_certified_win.exe --live-fixtures (Join-Path $root ('config\'+$profile))
      if($LASTEXITCODE -ne 0){throw 'T1 live belief isolation fixtures failed'}
    }
  }
} finally {Pop-Location}
