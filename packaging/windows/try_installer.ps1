# The installer tried on the machine that has built it (.github/workflows/release.yml): the app comes with the command workroom, the
# command works, and all of it goes again without a trace in the user's PATH.
param([Parameter(Mandatory)][string]$Setup, [Parameter(Mandatory)][string]$Version)
$ErrorActionPreference = 'Stop'
if (-not $env:GITHUB_ACTIONS) { throw 'It installs the app and changes the PATH of whoever runs it: for the build machine alone.' }

function Get-UserPath { [string](Get-Item 'HKCU:\Environment').GetValue('Path', '', 'DoNotExpandEnvironmentNames') }
function Invoke-Quiet([string]$Program) {
  $done = Start-Process $Program -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/DIR=`"$folder`"" -Wait -PassThru
  if ($done.ExitCode) { throw "$Program ended with $($done.ExitCode)" }
}

$folder = Join-Path $env:RUNNER_TEMP 'Workroom Agent'  # with a space in it, as people have it
$before = Get-UserPath
Invoke-Quiet $Setup
$entry = "$folder\bin"
if (($(Get-UserPath) -split ';') -notcontains $entry) { throw "The command is not on the user's PATH: $(Get-UserPath)" }

# As a terminal opened from now on has it, in another folder.
$env:PATH = "$env:PATH;$(Get-UserPath)"
Set-Location $env:RUNNER_TEMP
$said = workroom --version
if ($LASTEXITCODE -or "$said" -notlike "*$Version*") { throw "workroom --version said '$said', code $LASTEXITCODE" }

# Once more over itself, as an update does: one entry, and not two.
Invoke-Quiet $Setup
if (@($(Get-UserPath) -split ';' | Where-Object { $_ -eq $entry }).Count -ne 1) { throw "The command is on the PATH more than once: $(Get-UserPath)" }

Invoke-Quiet "$folder\unins000.exe"
# The uninstaller goes on in a copy of itself after its first process has ended.
for ($second = 0; $second -lt 90 -and (Test-Path "$folder\app"); $second++) { Start-Sleep 1 }
Start-Sleep 2
if (Test-Path $folder) { throw "Left behind: $((Get-ChildItem $folder -Recurse | Select-Object -First 5).FullName)" }
if ($(Get-UserPath).TrimEnd(';') -ne $before.TrimEnd(';')) { throw "The PATH is not as it was. Before: $before Now: $(Get-UserPath)" }
"The installer works: $said came, worked and went."
