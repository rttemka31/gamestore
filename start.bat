@echo off
rem Запуск GameStore одним нажатием: сервер в этом окне, сайт сам откроется в браузере.
rem Ярлык на рабочем столе ведёт сюда. Остановить сервер — закрыть окно или нажать Ctrl+C.
chcp 65001 >nul
title GameStore
cd /d "%~dp0"

where uv >nul 2>nul
if errorlevel 1 (
    echo Не найден uv. Установите его: https://docs.astral.sh/uv/
    pause
    exit /b 1
)

echo Запуск GameStore...
echo Сайт: http://127.0.0.1:8000/
echo Остановить сервер: закройте это окно или нажмите Ctrl+C.
echo.

rem Браузер открывается, как только сервер начал отвечать (ждём до 30 секунд)
start "" /b powershell -NoProfile -WindowStyle Hidden -Command "for ($i = 0; $i -lt 30; $i++) { try { Invoke-WebRequest 'http://127.0.0.1:8000/' -UseBasicParsing -TimeoutSec 2 -MaximumRedirection 0 | Out-Null; Start-Process 'http://127.0.0.1:8000/'; break } catch { if ($_.Exception.Response) { Start-Process 'http://127.0.0.1:8000/'; break }; Start-Sleep 1 } }"

rem --insecure нужен, только когда в .env выключен DEBUG (публичный запуск): иначе не загрузятся стили.
rem При обычной разработке (DEBUG включён) он ничего не меняет
uv run manage.py runserver --insecure

echo.
echo Сервер остановлен.
pause
