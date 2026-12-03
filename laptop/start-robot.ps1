# Start the robot from a Windows laptop, on whatever network you're on.
# Run via start-robot.cmd (double-click), which calls this script.
#
#  1. Finds an address of the Pi that actually answers on this network:
#       - by name (RPi.local): its IPv4 address, else its IPv6 address
#         (some hotspots only pass one of the two)
#       -> the address the last time it worked
#       -> scanning the local IPv4 network for a Raspberry Pi running SSH
#  2. Connects over SSH and starts the robot (~/Spatulous-Prime/start.sh)
#  3. Opens the website by that address once it's up.
#
# -FindOnly: just find and print the Pi's address, don't start anything.

param(
    [string]$PiHost = 'RPi.local',   # Pi's name (or a fixed IP address)
    [string]$PiUser = 'raspberry',
    [int]$Port = 8000,
    [switch]$FindOnly
)

$ErrorActionPreference = 'Stop'
$cacheFile = Join-Path $PSScriptRoot 'last-pi-ip.txt'

function Test-Port([string]$ip, [int]$port, [int]$timeoutMs = 1500) {
    try {
        $addr = [Net.IPAddress]::Parse($ip)
        $c = New-Object Net.Sockets.TcpClient($addr.AddressFamily)
        try { return ($c.ConnectAsync($addr, $port).Wait($timeoutMs) -and $c.Connected) }
        finally { $c.Close() }
    } catch { return $false }
}

function Resolve-PiAddresses([string]$name) {
    # IPv4 addresses first, then IPv6 (some networks only pass one of them).
    $parsed = $null
    if ([Net.IPAddress]::TryParse($name, [ref]$parsed)) { return @($name) }
    $v4 = @(); $v6 = @()
    try {
        foreach ($r in (Resolve-DnsName $name -ErrorAction Stop)) {
            if ($r.Type -eq 'A') { $v4 += $r.IPAddress }
            elseif ($r.Type -eq 'AAAA' -and $r.IPAddress -notlike 'fe80*') { $v6 += $r.IPAddress }
        }
    } catch { }
    return @($v4 + $v6 | Select-Object -Unique)
}

function Format-UrlHost([string]$ip) {
    if ($ip.Contains(':')) { return "[$ip]" } else { return $ip }
}

function Find-PiByScan {
    # Every IPv4 network this laptop is on (Wi-Fi, Ethernet...), scanned as a /24.
    $mine = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object {
        $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' -and $_.AddressState -eq 'Preferred'
    }
    $found = @()
    foreach ($a in $mine) {
        $base = ($a.IPAddress -split '\.')[0..2] -join '.'
        Write-Host "  scanning $base.1-254 for a Raspberry Pi..."
        $probes = @{}
        foreach ($i in 1..254) {
            $ip = "$base.$i"
            if ($ip -eq $a.IPAddress) { continue }
            $c = New-Object Net.Sockets.TcpClient
            $probes[$ip] = @($c, $c.ConnectAsync($ip, 22))
        }
        Start-Sleep -Milliseconds 1500
        foreach ($ip in $probes.Keys) {
            $c, $task = $probes[$ip]
            try {
                if ($task.Status -eq 'RanToCompletion' -and $c.Connected) {
                    $stream = $c.GetStream(); $stream.ReadTimeout = 1500
                    $buf = New-Object byte[] 256
                    $n = $stream.Read($buf, 0, $buf.Length)
                    $banner = [Text.Encoding]::ASCII.GetString($buf, 0, $n).Trim()
                    # Raspberry Pi OS identifies its SSH server as Debian/Raspbian.
                    if ($banner -match 'Raspbian|Debian') { $found += $ip }
                }
            } catch { } finally { $c.Close() }
        }
    }
    return $found
}

# ---- 1. find the Pi -----------------------------------------------------
Write-Host "Looking for the Pi ($PiHost) on this network..."
$ip = $null
foreach ($candidate in (Resolve-PiAddresses $PiHost)) {
    if (Test-Port $candidate 22) { $ip = $candidate; Write-Host "  found by name: $ip"; break }
}

if (-not $ip -and (Test-Path $cacheFile)) {
    $candidate = (Get-Content $cacheFile -Raw).Trim()
    if ($candidate -and (Test-Port $candidate 22)) { $ip = $candidate; Write-Host "  found at its last address: $ip" }
}

if (-not $ip) {
    $hits = @(Find-PiByScan)
    if ($hits.Count -ge 1) {
        $ip = $hits[0]
        Write-Host "  found by scanning: $ip"
        if ($hits.Count -gt 1) {
            Write-Host "  (other possible Pis: $($hits[1..($hits.Count - 1)] -join ', '); edit PiHost in this script to pick one)"
        }
    }
}

if (-not $ip) {
    Write-Host ""
    Write-Host "Couldn't find the Pi on this network." -ForegroundColor Red
    Write-Host "  - Is the Pi powered on and connected to the SAME Wi-Fi as this laptop?"
    Write-Host "  - Some networks (school, office, public) block devices from talking to each other."
    Write-Host "    Use a phone hotspot instead, or the Pi's own hotspot (see README)."
    Write-Host "  - If you know the Pi's IP, run:  start-robot.cmd -PiHost 192.168.x.y"
    exit 1
}
Set-Content -Path $cacheFile -Value $ip

$url = "http://$(Format-UrlHost $ip):$Port/"
Write-Host ""
Write-Host "Robot website: $url" -ForegroundColor Green
Write-Host "  (open the same address on your phone; it's also copied to the clipboard)"
try { Set-Clipboard -Value $url } catch { }
if ($FindOnly) { exit 0 }

# ---- 2. open the website once it answers (in the background) ------------
$opener = Start-Job -ArgumentList $url -ScriptBlock {
    param($u)
    for ($i = 0; $i -lt 90; $i++) {
        try { Invoke-WebRequest $u -UseBasicParsing -TimeoutSec 2 | Out-Null; Start-Process $u; return }
        catch { Start-Sleep 2 }
    }
}

# ---- 3. start the robot over SSH (Ctrl+C or closing the window stops it) -
Write-Host ""
Write-Host "Connecting to $PiUser@$ip ..."
# HostKeyAlias: the Pi's SSH key is remembered by name, so a new IP address on
# a new network doesn't trigger "host key changed" warnings.
# (Keep the robot's own command line out of this string: start.sh stops
# anything that looks like an old copy of the robot.)
$remote = 'if [ -f ~/Spatulous-Prime/start.sh ]; then exec bash ~/Spatulous-Prime/start.sh; ' +
          'else echo start.sh not found. On the Pi, run git pull in the Spatulous-Prime folder first.; fi'
$ErrorActionPreference = 'Continue'
ssh -t -o ConnectTimeout=10 -o "HostKeyAlias=$PiHost" "$PiUser@$ip" $remote

Stop-Job $opener -ErrorAction SilentlyContinue
Remove-Job $opener -Force -ErrorAction SilentlyContinue
