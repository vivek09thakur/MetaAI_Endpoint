$env:PRAMAAN_PROVIDER = 'openai'
$env:PRAMAAN_BASE_URL = 'http://127.0.0.1:8011/v1'
$env:PRAMAAN_MODEL = 'meta-ai'
$env:PRAMAAN_API_KEY = 'unused'
$env:PRAMAAN_MAX_RPM = ''
$env:PRAMAAN_TIMEOUT = '300'
Set-Location -LiteralPath 'E:\Projects\Wipro-Intel-Hackathon\Pramaan'
& '.\.venv\Scripts\python.exe' -m pramaan.web --cases cases/dev --port 8765 --no-browser
