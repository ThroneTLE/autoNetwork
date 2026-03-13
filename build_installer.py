import os
import shutil
import stat
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
APP_NAME = "SWUST移动校园网登录"
OUTPUT_DIR = os.path.join(SCRIPT_DIR, "release_installer")
WORK_DIR = os.path.join(SCRIPT_DIR, "build_installer")


def module_path(module_name: str) -> str:
    module = __import__(module_name)
    return os.path.dirname(module.__file__)


def handle_remove_readonly(func, path, exc_info):
    os.chmod(path, stat.S_IWRITE)
    func(path)


def safe_rmtree(path: str) -> None:
    if os.path.exists(path):
        shutil.rmtree(path, onexc=handle_remove_readonly)


def build() -> None:
    driver_dir = os.path.join(module_path("playwright"), "driver")
    ddddocr_dir = module_path("ddddocr")

    safe_rmtree(WORK_DIR)
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    os.makedirs(WORK_DIR, exist_ok=True)

    output_exe = os.path.join(OUTPUT_DIR, f"{APP_NAME}.exe")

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
        OUTPUT_DIR,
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

    print(f"开始构建单文件 EXE: {APP_NAME}...")
    subprocess.check_call(cmd, cwd=SCRIPT_DIR)

    # 复制配置模板到输出目录（可选，用户也可以直接运行 exe）
    template_src = os.path.join(SCRIPT_DIR, "config.template.json")
    template_dst = os.path.join(OUTPUT_DIR, "config.template.json")
    if os.path.exists(template_src):
        shutil.copy2(template_src, template_dst)

    print(f"构建完成: {output_exe}")
    print(f"用户只需下载 {APP_NAME}.exe 即可使用，配置数据默认存放在 %LOCALAPPDATA%\\{APP_NAME}")


if __name__ == "__main__":
    build()
