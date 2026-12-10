# Charge the Zendure SolarFlow at 500 W until SOC reaches 11 %.
# Usage:  .\charge-to-soc.ps1        (or: powershell -File .\charge-to-soc.ps1)

$ip     = '192.168.178.190'
$base   = "http://$ip"
$power  = 600
$target = 11

function Get-Z {
    $r = curl.exe -sS -H 'Accept: application/json' "$base/properties/report" | ConvertFrom-Json
    if ($r.properties) { $r.properties } else { $r }
}
function Write-Z([hashtable]$p) {
    $body = @{ sn = $script:sn; properties = $p } | ConvertTo-Json -Compress -Depth 5
    curl.exe -sS -X POST "$base/properties/write" `
        -H 'Content-Type: application/json' --data-raw $body | Out-Null
}

$script:sn = (curl.exe -sS "$base/properties/report" | ConvertFrom-Json).sn
if (-not $script:sn) { throw "Kein Report von $ip - IP/Erreichbarkeit pruefen." }

$soc = [int](Get-Z).electricLevel
if ($soc -ge $target) { "SOC ist bereits $soc % - nichts zu tun."; return }

"Start: SOC $soc % -> Ziel $target % mit $power W"
Write-Z @{ acMode = 1; outputLimit = 0; inputLimit = $power }

try {
    while ($true) {
        Start-Sleep -Seconds 10
        $p = Get-Z
        $soc = [int]$p.electricLevel
        "{0}  SOC {1,3} %  laden {2,5} W" -f (Get-Date -Format 'HH:mm:ss'), $soc, $p.gridInputPower
        if ($soc -ge $target) { break }
    }
} finally {
    Write-Z @{ inputLimit = 0; outputLimit = 0 }
    "Gestoppt. SOC: $soc %"
}
