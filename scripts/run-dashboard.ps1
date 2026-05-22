$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
Write-Host "Dashboard en http://localhost:8501"
.\.venv\Scripts\streamlit.exe run dashboard/app.py
