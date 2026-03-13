import os
import shutil
import stat
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
APP_NAME = "SWUST移动校园网登录"
PAYLOAD_DIR = os.path.join(SCRIPT_DIR, "release_installer_payload")
OUTPUT_DIR = os.path.join(SCRIPT_DIR, "release_installer")
WORK_DIR = os.path.join(SCRIPT_DIR, "build_installer")
SETUP_EXE = os.path.join(OUTPUT_DIR, f"{APP_NAME}安装包.exe")


def module_path(module_name: str) -> str:
    module = __import__(module_name)
    return os.path.dirname(module.__file__)


def handle_remove_readonly(func, path, exc_info):
    os.chmod(path, stat.S_IWRITE)
    func(path)


def safe_rmtree(path: str) -> None:
    if os.path.exists(path):
        shutil.rmtree(path, onexc=handle_remove_readonly)


def build_onefile_payload() -> None:
    driver_dir = os.path.join(module_path("playwright"), "driver")
    ddddocr_dir = module_path("ddddocr")

    safe_rmtree(PAYLOAD_DIR)
    safe_rmtree(WORK_DIR)
    os.makedirs(PAYLOAD_DIR, exist_ok=True)
    os.makedirs(WORK_DIR, exist_ok=True)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        APP_NAME,
        "--distpath",
        PAYLOAD_DIR,
        "--workpath",
        WORK_DIR,
        "--add-data",
        f"{driver_dir};playwright/driver",
        "--add-data",
        f"{os.path.join(ddddocr_dir, '__init__.py')};ddddocr",
        "--add-data",
        f"{os.path.join(ddddocr_dir, 'common.onnx')};ddddocr",
        "--collect-binaries",
        "onnxruntime",
        "--collect-submodules",
        "playwright",
        "--collect-submodules",
        "pystray",
        "--hidden-import",
        "PIL.Image",
        "--hidden-import",
        "winreg",
        "--exclude-module",
        "selenium",
        "--exclude-module",
        "webdriver_manager",
        os.path.join(SCRIPT_DIR, "gui.py"),
    ]
    print("开始构建安装包 payload（onefile）...")
    subprocess.check_call(cmd, cwd=SCRIPT_DIR)

    template_src = os.path.join(SCRIPT_DIR, "config.template.json")
    template_dst = os.path.join(PAYLOAD_DIR, "config.template.json")
    if os.path.exists(template_src):
        shutil.copy2(template_src, template_dst)


def write_uninstall_cmd() -> str:
    uninstall_cmd_path = os.path.join(PAYLOAD_DIR, "uninstall.cmd")
    lines = [
        "@echo off",
        "setlocal",
        f'set "APP_NAME={APP_NAME}"',
        '',
        'rem 从注册表读取安装路径，不依赖脚本所在位置',
        'set "APPDIR="',
        f'for /f "tokens=2,*" %%A in (\'reg query "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\%APP_NAME%" /v InstallLocation 2^>nul ^| findstr /i "InstallLocation"\') do set "APPDIR=%%B"',
        '',
        'if not defined APPDIR (',
        '    echo 错误：未在注册表中找到安装路径，无法卸载。',
        '    pause',
        '    exit /b 1',
        ')',
        '',
        'rem 安全校验：确认目标目录确实包含应用程序',
        'if not exist "%APPDIR%\\%APP_NAME%.exe" (',
        '    echo 错误：安装目录 "%APPDIR%" 中未找到 %APP_NAME%.exe，中止卸载。',
        '    pause',
        '    exit /b 1',
        ')',
        '',
        'echo 即将卸载 %APP_NAME%',
        'echo 安装目录: %APPDIR%',
        "choice /c YN /n /m \"确认卸载? [Y/N]: \"",
        "if errorlevel 2 exit /b 0",
        '',
        'rem 删除桌面快捷方式',
        'del "%USERPROFILE%\\Desktop\\%APP_NAME%.lnk" >nul 2>nul',
        '',
        'rem 清理注册表',
        'reg delete "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\%APP_NAME%" /f >nul 2>nul',
        '',
        'rem 只删除已知的安装文件，不使用 rmdir /s /q',
        'set "TMPBAT=%TEMP%\\%APP_NAME%_remove_%RANDOM%.cmd"',
        '> "%TMPBAT%" echo @echo off',
        '>> "%TMPBAT%" echo cd /d "%TEMP%"',
        '>> "%TMPBAT%" echo timeout /t 1 /nobreak ^>nul',
        f'>> "%TMPBAT%" echo del /f /q "%APPDIR%\\{APP_NAME}.exe" ^>nul 2^>nul',
        '>> "%TMPBAT%" echo del /f /q "%APPDIR%\\config.template.json" ^>nul 2^>nul',
        '>> "%TMPBAT%" echo del /f /q "%APPDIR%\\uninstall.cmd" ^>nul 2^>nul',
        'rem config.json 是用户数据，仅在目录清空时随目录一起删除',
        '>> "%TMPBAT%" echo del /f /q "%APPDIR%\\config.json" ^>nul 2^>nul',
        'rem 仅当目录为空时才删除目录本身',
        '>> "%TMPBAT%" echo rmdir "%APPDIR%" ^>nul 2^>nul',
        'start "" cmd /c "%TMPBAT%"',
        "exit /b 0",
    ]
    with open(uninstall_cmd_path, "w", encoding="gbk", newline="\r\n") as file:
        file.write("\r\n".join(lines) + "\r\n")
    return uninstall_cmd_path


def write_install_cmd() -> str:
    install_cmd_path = os.path.join(PAYLOAD_DIR, "install.cmd")
    lines = [
        "@echo off",
        "setlocal",
        f'set "APP_NAME={APP_NAME}"',
        f'set "DEFAULT_DIR=%LOCALAPPDATA%\\{APP_NAME}"',
        '',
        'rem 选择安装目录',
        "for /f \"delims=\" %%I in ('powershell -NoProfile -ExecutionPolicy Bypass -Command \"Add-Type -AssemblyName System.Windows.Forms; $dlg=New-Object System.Windows.Forms.FolderBrowserDialog; $dlg.Description='请选择安装目录'; $dlg.SelectedPath=$env:DEFAULT_DIR; if($dlg.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK){$dlg.SelectedPath}else{$env:DEFAULT_DIR}\"') do set \"APPDIR=%%I\"",
        'if not defined APPDIR set "APPDIR=%DEFAULT_DIR%"',
        'if not exist "%APPDIR%" mkdir "%APPDIR%"',
        '',
        'rem 复制文件',
        f'copy /Y "{APP_NAME}.exe" "%APPDIR%\\{APP_NAME}.exe" >nul',
        'copy /Y "config.template.json" "%APPDIR%\\config.template.json" >nul',
        'copy /Y "uninstall.cmd" "%APPDIR%\\uninstall.cmd" >nul',
        'if not exist "%APPDIR%\\config.json" copy /Y "%APPDIR%\\config.template.json" "%APPDIR%\\config.json" >nul',
        '',
        'rem 写入注册表',
        'reg add "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\%APP_NAME%" /v DisplayName /t REG_SZ /d "%APP_NAME%" /f >nul',
        'reg add "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\%APP_NAME%" /v Publisher /t REG_SZ /d "SWUST" /f >nul',
        'reg add "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\%APP_NAME%" /v InstallLocation /t REG_SZ /d "%APPDIR%" /f >nul',
        'reg add "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\%APP_NAME%" /v UninstallString /t REG_SZ /d "\\"%APPDIR%\\uninstall.cmd\\"" /f >nul',
        '',
        'rem 询问是否创建桌面快捷方式',
        'echo.',
        "choice /c YN /n /m \"是否创建桌面快捷方式? [Y/N]: \"",
        "if errorlevel 2 goto skip_shortcut",
        '',
        "powershell -NoProfile -ExecutionPolicy Bypass -Command \""
        "$w=New-Object -ComObject WScript.Shell;"
        "$d=[Environment]::GetFolderPath('Desktop');"
        "$s=$w.CreateShortcut($d+'\\\\'+$env:APP_NAME+'.lnk');"
        "$s.TargetPath=$env:APPDIR+'\\\\'+$env:APP_NAME+'.exe';"
        "$s.WorkingDirectory=$env:APPDIR;"
        "$s.Save()\"",
        '',
        ':skip_shortcut',
        'start "" "%APPDIR%\\%APP_NAME%.exe"',
        "exit /b 0",
    ]
    with open(install_cmd_path, "w", encoding="gbk", newline="\r\n") as file:
        file.write("\r\n".join(lines) + "\r\n")
    return install_cmd_path


def write_sed_file() -> str:
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    sed_path = os.path.join(OUTPUT_DIR, "installer.sed")
    sed = f"""[Version]
Class=IEXPRESS
SEDVersion=3
[Options]
PackagePurpose=InstallApp
ShowInstallProgramWindow=1
HideExtractAnimation=1
UseLongFileName=1
InsideCompressed=0
CAB_FixedSize=0
CAB_ResvCodeSigning=0
RebootMode=N
InstallPrompt=
DisplayLicense=
FinishMessage=安装完成，程序将自动启动。
TargetName={SETUP_EXE}
FriendlyName={APP_NAME} 安装程序
AppLaunched=install.cmd
PostInstallCmd=<None>
AdminQuietInstCmd=install.cmd
UserQuietInstCmd=install.cmd
SourceFiles=SourceFiles
SelfDelete=0

[SourceFiles]
SourceFiles0={PAYLOAD_DIR}

[SourceFiles0]
%FILE0%=
%FILE1%=
%FILE2%=
%FILE3%=

[Strings]
FILE0="install.cmd"
FILE1="{APP_NAME}.exe"
FILE2="config.template.json"
FILE3="uninstall.cmd"
"""
    with open(sed_path, "w", encoding="gbk", newline="\r\n") as file:
        file.write(sed)
    return sed_path


def build_installer() -> None:
    build_onefile_payload()
    write_uninstall_cmd()
    write_install_cmd()
    sed_path = write_sed_file()

    iexpress = shutil.which("iexpress")
    if not iexpress:
        raise RuntimeError("未找到 iexpress，无法生成安装包。")

    print("开始调用 IExpress 生成安装包...")
    subprocess.check_call([iexpress, "/N", "/Q", sed_path], cwd=SCRIPT_DIR)
    print(f"安装包生成完成: {SETUP_EXE}")


if __name__ == "__main__":
    build_installer()
