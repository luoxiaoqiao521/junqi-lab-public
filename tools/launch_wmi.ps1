param([string]$Cmd, [string]$Dir)
$si = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ShowWindow=[uint16]0}
$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine=$Cmd; CurrentDirectory=$Dir; ProcessStartupInformation=$si}
"rc=$($r.ReturnValue) pid=$($r.ProcessId)"
