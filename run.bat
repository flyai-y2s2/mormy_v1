@echo off
chcp 65001 >nul
cd /d "%~dp0"
findstr /C:"ANTHROPIC_API_KEY=sk-" .env >nul 2>&1
if errorlevel 1 (
  echo.
  echo   [!] .env 에 API 키가 없습니다.
  echo       .env 파일을 열어서 ANTHROPIC_API_KEY=sk-ant-... 형태로 넣어주세요.
  echo.
  pause
  exit /b 1
)
echo.
echo   모르미가 http://127.0.0.1:8000 에서 실행됩니다.
echo   끄려면 이 창에서 Ctrl+C 를 누르세요.
echo.
start "" http://127.0.0.1:8000
python -m uvicorn app.main:app --port 8000
pause
