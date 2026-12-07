param([switch]$Check)
Set-Location -LiteralPath $PSScriptRoot
if ($Check) {
    & "$PSScriptRoot\.venv\Scripts\python.exe" "$PSScriptRoot\server.py" --check
} else {
    & "$PSScriptRoot\.venv\Scripts\python.exe" "$PSScriptRoot\server.py"
}
