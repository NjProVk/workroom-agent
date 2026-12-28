# The installer tried on the machine that has built it (.github/workflows/release.yml): the app comes with the command workroom, the
# command works, an update and the uninstaller get past an app that is at work, and all of it goes without a trace in the user's PATH.
param([Parameter(Mandatory)][string]$Setup, [Parameter(Mandatory)][string]$Version)
$ErrorActionPreference = 'Stop'
if (-not $env:GITHUB_ACTIONS) { throw 'It installs the app and changes the PATH of whoever runs it: for the build machine alone.' }

function Get-UserPath { [string](Get-Item 'HKCU:\Environment').GetValue('Path', '', 'DoNotExpandEnvironmentNames') }
function Invoke-Quiet([string]$Program) {
  $done = Start-Process $Program -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/DIR=`"$folder`"" -Wait -PassThru
  if ($done.ExitCode) { throw "$Program ended with $($done.ExitCode)" }
}

function Get-OurProcesses { Get-Process | Where-Object { $_.Path -like "$folder\*" } }
function Start-InBackground {
  workroom chats 2>$null  # the app it has started stays for a minute, with its files in use and no window
  if ($LASTEXITCODE -or -not (Get-OurProcesses)) { throw "workroom chats ended with $LASTEXITCODE and left no app at work" }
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

# Once more over itself, as an update does, while the app works for a terminal: one entry, and not two.
Start-InBackground
Invoke-Quiet $Setup
if (Get-OurProcesses) { throw "Still at work after the update: $((Get-OurProcesses).Path)" }
$said = workroom --version
if ($LASTEXITCODE -or "$said" -notlike "*$Version*") { throw "After the update workroom --version said '$said', code $LASTEXITCODE" }
if (@($(Get-UserPath) -split ';' | Where-Object { $_ -eq $entry }).Count -ne 1) { throw "The command is on the PATH more than once: $(Get-UserPath)" }

Start-InBackground
Invoke-Quiet "$folder\unins000.exe"
# The uninstaller goes on in a copy of itself after its first process has ended.
for ($second = 0; $second -lt 90 -and (Test-Path "$folder\app"); $second++) { Start-Sleep 1 }
Start-Sleep 2
if (Test-Path $folder) { throw "Left behind: $((Get-ChildItem $folder -Recurse | Select-Object -First 5).FullName)" }
if ($(Get-UserPath).TrimEnd(';') -ne $before.TrimEnd(';')) { throw "The PATH is not as it was. Before: $before Now: $(Get-UserPath)" }
"The installer works: $said came, worked and went."
