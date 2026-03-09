@echo off
chcp 65001 >nul
echo ============================================
echo   校园网自动登录 - Windows 计划任务设置
echo ============================================
echo.

:: 获取当前脚本所在目录
set "SCRIPT_DIR=%~dp0"
set "PYTHON_SCRIPT=%SCRIPT_DIR%auto_login.py"

:: 检查 Python 是否可用
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [错误] 未找到 Python，请先安装 Python 并添加到 PATH
    pause
    exit /b 1
)

echo 请选择计划任务类型:
echo   1. 开机自启动（延迟 30 秒后运行）
echo   2. 每隔 10 分钟检测一次
echo   3. 两个都设置
echo   4. 删除已有的计划任务
echo.
set /p choice="请输入选项 (1/2/3/4): "

if "%choice%"=="1" goto :startup
if "%choice%"=="2" goto :periodic
if "%choice%"=="3" goto :both
if "%choice%"=="4" goto :delete
echo 无效选项
pause
exit /b 1

:startup
echo.
echo 正在创建开机自启任务...
schtasks /create /tn "CampusNetAutoLogin_Startup" /tr "pythonw \"%PYTHON_SCRIPT%\"" /sc onlogon /delay 0000:30 /f /rl highest
if %errorlevel% equ 0 (
    echo [成功] 开机自启任务已创建
) else (
    echo [失败] 请以管理员身份运行此脚本
)
goto :done

:periodic
echo.
echo 正在创建定时检测任务（每 10 分钟）...
schtasks /create /tn "CampusNetAutoLogin_Periodic" /tr "pythonw \"%PYTHON_SCRIPT%\"" /sc minute /mo 10 /f /rl highest
if %errorlevel% equ 0 (
    echo [成功] 定时检测任务已创建
) else (
    echo [失败] 请以管理员身份运行此脚本
)
goto :done

:both
echo.
echo 正在创建开机自启任务...
schtasks /create /tn "CampusNetAutoLogin_Startup" /tr "pythonw \"%PYTHON_SCRIPT%\"" /sc onlogon /delay 0000:30 /f /rl highest
echo 正在创建定时检测任务（每 10 分钟）...
schtasks /create /tn "CampusNetAutoLogin_Periodic" /tr "pythonw \"%PYTHON_SCRIPT%\"" /sc minute /mo 10 /f /rl highest
echo.
echo [完成] 两个任务均已创建
goto :done

:delete
echo.
echo 正在删除计划任务...
schtasks /delete /tn "CampusNetAutoLogin_Startup" /f 2>nul
schtasks /delete /tn "CampusNetAutoLogin_Periodic" /f 2>nul
echo [完成] 计划任务已删除
goto :done

:done
echo.
pause
