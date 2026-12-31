# Workroom Agent for Windows, by one line in PowerShell:
#
#   irm https://github.com/NjProVk/workroom-agent/releases/latest/download/install.ps1 | iex
#
# It takes the newest release's installer, checks it against the SHA256SUMS.txt of that release and runs it without its windows: for your
# user alone, with no administrator rights, and with the command workroom for your terminals. The same line brings a newer version later
# on; Settings -> About in the app does it as well. To take the app away: Settings -> Apps of Windows. Your chats and settings stay.
#
#   $env:WORKROOM_VERSION = '0.14.0'    typed before it: that version

function Install-WorkroomAgent {
    # Not exit: run by the line above it would close the window of whoever has typed it.
    param([string]$Releases = $(if ($env:WORKROOM_RELEASES) { $env:WORKROOM_RELEASES } else { 'https://github.com/NjProVk/workroom-agent/releases' }))
    Set-StrictMode -Off # whatever the profile of this window says
    $ErrorActionPreference = 'Stop'
    if (-not [Environment]::Is64BitOperatingSystem) { throw 'Workroom Agent needs a 64-bit Windows.' }
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

    function Open-Address([string]$Address) {
        $ask = [Net.HttpWebRequest]::Create($Address)
        $ask.UserAgent = 'WorkroomAgent-install'
        $ask.Timeout = 30000
        $ask.GetResponse()
    }
    # Whole, or not at all. A long one shows how far it has got.
    function Save-Address([string]$Address, [string]$File, [string]$Name) {
        $answer = Open-Address $Address
        try {
            $from = $answer.GetResponseStream()
            $to = [IO.File]::Create($File)
            try {
                $size, $done, $told, $part = $answer.ContentLength, 0L, [Diagnostics.Stopwatch]::StartNew(), (New-Object byte[] 1048576)
                while (($read = $from.Read($part, 0, $part.Length)) -gt 0) {
                    $to.Write($part, 0, $read)
                    $done += $read
                    if ($size -gt 5MB -and $told.ElapsedMilliseconds -gt 300) {
                        Write-Progress -Activity $Name -Status ('{0:n0} of {1:n0} MB' -f ($done / 1MB), ($size / 1MB)) -PercentComplete (100 * $done / $size)
                        $told.Restart()
                    }
                }
                if ($size -ge 0 -and $done -ne $size) { throw 'The download did not finish. Nothing was changed; type the line again.' }
            } finally { $to.Dispose() }
        } finally {
            $answer.Dispose()
            Write-Progress -Activity $Name -Completed
        }
    }

    $there = Join-Path $env:LOCALAPPDATA 'Programs\Workroom Agent'
    # ... or the folder somebody has chosen once: the installer goes there again. Into any other it goes only when that is empty, and does not say so.
    $before = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{6B1E5D2A-8F43-4C7E-9B0A-2D5C8E1F7A34}_is1' -ErrorAction SilentlyContinue
    if ($before.'Inno Setup: App Path' -and -not $env:WORKROOM_TRIAL) { $there = $before.'Inno Setup: App Path' }
    elseif (Get-ChildItem -LiteralPath $there -Force -ErrorAction SilentlyContinue | Select-Object -First 1) { throw "$there holds other files. Move that folder away first." }

    # The newest version, as the address of its page says it: no limit on questions, unlike GitHub's API.
    $version = "$env:WORKROOM_VERSION".TrimStart('v')
    if (-not $version) {
        $answer = Open-Address "$Releases/latest"
        $page = $answer.ResponseUri.AbsoluteUri
        $answer.Dispose()
        if ($page -notmatch '/tag/v([^/]+)$') { throw 'GitHub did not say which version is the newest. Try again later.' }
        $version = $Matches[1]
    }
    $name = "WorkroomAgent-$version-windows-x64-setup.exe"
    $folder = Join-Path ([IO.Path]::GetTempPath()) "workroom-install-$PID"
    New-Item -ItemType Directory -Force $folder | Out-Null
    try {
        Write-Host "Workroom Agent $version for this computer: $name"
        try { Save-Address "$Releases/download/v$version/SHA256SUMS.txt" "$folder\sums.txt" 'SHA256SUMS.txt' } catch { throw "There is no release $version, or GitHub cannot be reached: $($_.Exception.Message)" }
        $wanted = ''
        foreach ($line in Get-Content "$folder\sums.txt") { if ($line -match ('^([0-9a-f]{64}) [ *]?' + [regex]::Escape($name) + '$')) { $wanted = $Matches[1] } }
        if (-not $wanted) { throw "Release $version has no installer for Windows." }
        Save-Address "$Releases/download/v$version/$name" "$folder\$name" "Workroom Agent $version"
        if ((Get-FileHash "$folder\$name" -Algorithm SHA256).Hash -ne $wanted) { throw 'The file is not the one the release names. Nothing was changed; type the line again.' }

        # An app at work would lose what it is running: the installer would end it. One that a terminal has started goes by itself, a
        # minute after that terminal. Its programs hold these files, whoever asks; where a program lies is told neither to a PowerShell of 32 bits
        # nor of an app that somebody has started as administrator.
        $open = {
            foreach ($file in Get-ChildItem -LiteralPath "$there\bin", "$there\runtime\python" -ErrorAction SilentlyContinue) {
                if ('.exe', '.dll' -notcontains $file.Extension) { continue }
                try { [IO.File]::Open($file.FullName, 'Open', 'ReadWrite', 'ReadWrite, Delete').Dispose() } catch [IO.IOException] { return $true } catch { }
            }
            $false
        }
        if (& $open) {
            Write-Host 'It is open. Close it, its icon near the clock and the terminals with workroom too: this goes on by itself then.' -ForegroundColor Yellow
            for ($second = 0; (& $open); $second++) {
                if ($second -ge 600) { throw 'It is still open. Nothing was changed; close it and type the line again.' }
                Start-Sleep 1
            }
        }
        Write-Host 'Installing...'
        $done = Start-Process "$folder\$name" -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait -PassThru
        if ($done.ExitCode) { throw "The installer ended with $($done.ExitCode)." }
    } finally {
        Remove-Item $folder -Recurse -Force -ErrorAction SilentlyContinue
    }
    # Terminals opened from now on find the command by themselves; this one is told.
    $bin = "$there\bin"
    if ((Test-Path $bin) -and ($env:PATH -split ';') -notcontains $bin) { $env:PATH = $env:PATH.TrimEnd(';') + ";$bin" }
    Write-Host "Workroom Agent $version is installed. Open it from the Start menu, or type workroom in the folder of a project." -ForegroundColor Green
}

try { Install-WorkroomAgent } catch { Write-Host "Workroom Agent: $($_.Exception.Message)" -ForegroundColor Red; $global:LASTEXITCODE = 1 }
