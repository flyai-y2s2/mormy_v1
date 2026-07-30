@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo.
echo   모르미 설치를 시작합니다...
echo.
python --version >nul 2>&1
if errorlevel 1 (
  echo   [!] Python 이 설치되어 있지 않습니다.
  echo       https://www.python.org/downloads/ 에서 설치해주세요.
  echo       설치할 때 "Add Python to PATH" 를 꼭 체크하세요.
  echo.
  pause
  exit /b 1
)
python -m pip install --upgrade pip >nul 2>&1
python -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo   [!] 설치에 실패했습니다.
  pause
  exit /b 1
)
if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo.
  echo   .env 파일을 만들었습니다.
  echo   메모장으로 열어서 ANTHROPIC_API_KEY 에 키를 넣어주세요.
  echo.
)
echo.
echo   설치 완료! run.bat 을 실행하세요.
echo.
pause
