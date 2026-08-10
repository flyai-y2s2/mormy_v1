@echo off
title mormi-engine
cd /d %~dp0

echo [mormi-engine] installing dependencies...
python -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo [ERROR] pip install failed - read the messages above.
  pause
  exit /b 1
)

python -c "import langgraph, fastapi, uvicorn, anthropic" 2>nul
if errorlevel 1 (
  echo.
  echo [ERROR] packages still missing after install. Trying verbose install of langgraph:
  python -m pip install langgraph
  python -c "import langgraph" || (echo [ERROR] langgraph install failed - see above. & pause & exit /b 1)
)

echo.
echo   Open this in your browser:  http://localhost:8000
echo.
python -m uvicorn mormi_engine.api:app --port 8000
pause
