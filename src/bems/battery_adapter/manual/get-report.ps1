# Print the full Zendure SolarFlow report as JSON.
# Usage:  .\get-report.ps1        (or: powershell -File .\get-report.ps1)

$ip   = '192.168.178.190'
$base = "http://$ip"

function Get-ZReport {
    curl.exe -sS -H 'Accept: application/json' "$base/properties/report" | ConvertFrom-Json
}

$r = Get-ZReport
$r | ConvertTo-Json -Depth 10
