param([UInt64]$Seed=42,[switch]$NoOpen,[string]$RunDirectory,
 [ValidateSet('v3-native-proof','v3-native','flag-route-belief','flag-route','random','heuristic-ns','heuristic-ew','heuristic-all','heuristic-south','heuristic-east',
 'heuristic-2-ns','heuristic-2-ew','heuristic-2-all','heuristic-2-south','heuristic-2-east',
 'heuristic-3-ns','heuristic-3-ew','heuristic-3-all','heuristic-3-south','heuristic-3-east','v5')][string]$Policy='random',
 [ValidateSet('four-dark','single-dark','four-dual','four-full')][string]$Mode='four-dark',[switch]$ArchiveFlagReveal,[switch]$ArchiveQQ,[string]$ArchiveFile,
 [ValidateSet('cw','ccw')][string]$Direction='cw')
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$useV5=$Policy -eq 'v5'
if($useV5 -and $Mode -ne 'four-full'){throw 'v5 requires four-full mode'}
$exe=Join-Path $root 'junqi.exe'
if(!(Test-Path -LiteralPath $exe)){$exe=Join-Path $root 'build\junqi.exe'}
if(!(Test-Path -LiteralPath $exe)){throw 'Build junqi.exe first with tools/build.ps1'}
$priorRoot=$root
$parent=Split-Path -Parent $root
if((Split-Path -Leaf $root) -eq 'junqi-mvp' -and (Split-Path -Leaf $parent) -eq 'dist'){
 $priorRoot=Split-Path -Parent $parent
}
$prior=Join-Path $priorRoot 'data\derived\c3-human-layout-prior\marginal.json'
$hasPrior=Test-Path -LiteralPath $prior -PathType Leaf
if($useV5){
 $v5Config=Join-Path $priorRoot 'config\v5-search.json'
 if(!(Test-Path -LiteralPath $v5Config -PathType Leaf)){throw 'v5 requires the local repository config/v5-search.json and layout library'}
 $library=(Get-Content -LiteralPath $v5Config -Raw -Encoding UTF8|ConvertFrom-Json).layout_library
 if(!$library -or !(Test-Path -LiteralPath (Join-Path $priorRoot $library) -PathType Leaf)){throw 'v5 requires the local repository layout library'}
}
$privatePolicies=@('v3-native-proof','v3-native')
function Test-PrivatePolicy($name){
 $PSNativeCommandUseErrorActionPreference=$false
 & $exe has-policy $name | Out-Null
 $LASTEXITCODE -eq 0
}
if($useV5 -or (!$PSBoundParameters.ContainsKey('Policy') -and !$ArchiveFile -and !$ArchiveFlagReveal -and !$ArchiveQQ)){
 $Policy=if($Mode -eq 'four-dark' -and (Test-PrivatePolicy 'v3-native-proof')){'v3-native-proof'}
 elseif($Mode -eq 'four-dark' -and (Test-PrivatePolicy 'v3-native')){'v3-native'}
 elseif($hasPrior){'flag-route-belief'}else{'flag-route'}
}
$practice=$Policy -in ($privatePolicies+@('flag-route','flag-route-belief'))
if($practice -and ($ArchiveQQ -or $ArchiveFlagReveal)){throw "$Policy uses the local practice rule profile"}
if($Policy -in $privatePolicies -and $Mode -ne 'four-dark'){throw "$Policy requires four-dark mode"}
if($ArchiveQQ -and $Mode -eq 'single-dark'){throw 'ArchiveQQ requires a four-seat mode'}
if($ArchiveFile){
 if($Mode -ne 'four-dark' -or $ArchiveQQ -or $ArchiveFlagReveal -or $Policy -ne 'random'){throw 'ArchiveFile uses the strict archival profile'}
 $ArchiveFile=(Resolve-Path -LiteralPath $ArchiveFile).ProviderPath
}
$priorArgs=@()
if($Policy -eq 'flag-route-belief'){
 if(!$hasPrior){
  throw "flag-route-belief requires the local C3 opening prior. Missing file: $prior"
 }
 $priorArgs=@($prior)
}
$userRoot=if($RunDirectory){[IO.Path]::GetFullPath($RunDirectory)}else{
 Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'JunqiLab\runs'
}
New-Item -ItemType Directory -Force -Path $userRoot|Out-Null
$run=Join-Path $userRoot ((Get-Date -Format 'yyyyMMdd-HHmmss')+'-'+[Guid]::NewGuid().ToString('N').Substring(0,8))
New-Item -ItemType Directory -Path $run|Out-Null
$log=Join-Path $run 'game.jsonl'
$command=switch($Mode){
 'single-dark'{'simulate-single'}
 'four-dual'{'simulate-dual'}
 'four-full'{'simulate-full'}
 default{'simulate'}
}
$profile=if($practice){'ruleset-selfplay'}else{'ruleset'}
$liveCw=$Direction -eq 'cw' -and !($ArchiveFile -or $ArchiveFlagReveal -or $ArchiveQQ)
if($liveCw){$profile+='-cw-v2'}
$rulesPath=Join-Path $root "config\$profile.json"
$observationPath=Join-Path $root $(if($liveCw){'config\observation-reveal.json'}else{'config\observation.json'})
if($practice -or $ArchiveFlagReveal -or $ArchiveQQ){
 $rules=Get-Content -LiteralPath $rulesPath -Raw -Encoding UTF8|ConvertFrom-Json
 $observation=Get-Content -LiteralPath $observationPath -Raw -Encoding UTF8|ConvertFrom-Json
 if(!$liveCw){
  $rules.experimental.'marshal_death.reveal_flag'=$true
  $observation.marshal_reveals_flag=$true
 }
 $rules.evidence.'marshal_death.reveal_flag'=if($practice){'user_defined_offline_practice'}else{'observed_in_teaonly_qq_archive'}
 if($practice){
  $rules.id='flag-practice-1'
  $observation.id='four-dark-flag-practice-1'
 }
 if($ArchiveQQ){
  $rules.id='qq-four-archive-experimental-1'
  $rules.experimental.'turn.order'='cw'
  $rules.experimental.'elim.no_legal_move'='eliminated_after_involved_move'
  $rules.experimental.'draw.no_progress.limit'=71
  $rules.evidence.'turn.order'='most_adjacent_turns_in_qq_archive_coordinates'
  $rules.evidence.'elim.no_legal_move'='archive_best_fit_with_five_exceptions'
  $rules.evidence.'draw.no_progress.limit'='observed_71_quiet_plies_in_qq_archives'
 }
 $rulesPath=Join-Path $run 'ruleset.json'
 $observationPath=Join-Path $run 'observation.json'
 $encoding=[Text.UTF8Encoding]::new($false)
 [IO.File]::WriteAllText($rulesPath,($rules|ConvertTo-Json -Depth 8),$encoding)
 [IO.File]::WriteAllText($observationPath,($observation|ConvertTo-Json -Depth 8),$encoding)
}
if($ArchiveFile){
 & $exe import-jgs $ArchiveFile $log $rulesPath $observationPath
 if($LASTEXITCODE -ne 0){throw 'JGS replay validation failed'}
 & $exe export $log (Join-Path $run 'demo.js')
}else{
 $policyArgs=$priorArgs
 if($Policy -eq 'v3-native-proof'){$policyArgs=@(Join-Path $root 'config\dp-practice.json')}
 if($useV5){
  $policyArgs+=@('--v5-team1',$v5Config)
  Push-Location -LiteralPath $priorRoot
 }
 try {& $exe $command $Seed $log $rulesPath $observationPath $Policy @policyArgs}
 finally {if($useV5){Pop-Location}}
 if($LASTEXITCODE -ne 0){throw 'Simulation failed'}
 & $exe export-review $log (Join-Path $run 'demo.js') @priorArgs
}
if($LASTEXITCODE -ne 0){throw 'Replay verification/export failed'}
foreach($f in @('index.html','style.css','review.js','app.js')){Copy-Item -LiteralPath (Join-Path $root ('web\'+$f)) -Destination (Join-Path $run $f)}
Write-Output ('Replay: '+(Join-Path $run 'index.html'))
Write-Output ('Private log: '+$log)
$count=(Get-ChildItem -LiteralPath $userRoot -Directory|Measure-Object).Count
if($count -gt 30){Write-Warning 'More than 30 saved runs. Archive old runs manually; nothing was deleted.'}
if(!$NoOpen){Start-Process -FilePath (Join-Path $run 'index.html')}
