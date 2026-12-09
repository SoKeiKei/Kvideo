@echo off
rem 双击关闭 Kvideo 剪辑台。
rem 这个文件要用 UTF-8 编码、CRLF 换行保存（.gitattributes 已设好），否则中文提示会乱码。
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

rem 找 Python 3：优先用 Windows 自带的 py 启动器，其次是 python（排除微软商店的空壳）
set "PY="
py -3 --version >nul 2>&1
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  python --version >nul 2>&1
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo 没找到 Python 3。
  echo 请先安装 Python 3.9 或更新的版本：https://www.python.org/downloads/
  echo 安装时勾选 "Add python.exe to PATH"，装好后再双击本文件。
  echo.
  pause
  exit /b 1
)

%PY% tools\kv.py studio stop
if errorlevel 1 (
  echo.
  pause
  exit /b 1
)
echo.
timeout /t 3 >nul
exit /b 0
