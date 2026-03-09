import os
import shutil
import subprocess
import sys
import stat

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
APP_NAME = "校园网自动登录"
DIST_ROOT = os.path.join(SCRIPT_DIR, "release")
WORK_ROOT = os.path.join(SCRIPT_DIR, "build_slim")


def module_path(module_name: str) -> str:
    module = __import__(module_name)
    return os.path.dirname(module.__file__)


def find_playwright_driver() -> str:
    driver_dir = os.path.join(module_path("playwright"), "driver")
    if not os.path.isdir(driver_dir):
        raise FileNotFoundError(f"未找到 Playwright driver 目录: {driver_dir}")
    return driver_dir


def handle_remove_readonly(func, path, exc_info):
    os.chmod(path, stat.S_IWRITE)
    func(path)


def safe_rmtree(path: str) -> None:
    if os.path.exists(path):
        shutil.rmtree(path, onexc=handle_remove_readonly)


def build() -> None:
    driver_dir = find_playwright_driver()
    ddddocr_dir = module_path("ddddocr")
    safe_rmtree(os.path.join(WORK_ROOT, APP_NAME))
    safe_rmtree(os.path.join(DIST_ROOT, APP_NAME))
    os.makedirs(WORK_ROOT, exist_ok=True)
    os.makedirs(DIST_ROOT, exist_ok=True)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--name",
        APP_NAME,
        "--distpath",
        DIST_ROOT,
        "--workpath",
        WORK_ROOT,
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
        "--exclude-module",
        "pytest",
        "--exclude-module",
        "matplotlib",
        "--exclude-module",
        "pandas",
        os.path.join(SCRIPT_DIR, "gui.py"),
    ]

    print("开始构建瘦身版本...")
    subprocess.check_call(cmd, cwd=SCRIPT_DIR)

    dist_dir = os.path.join(DIST_ROOT, APP_NAME)
    template_src = os.path.join(SCRIPT_DIR, "config.template.json")
    template_dst = os.path.join(dist_dir, "config.template.json")
    if os.path.exists(template_src):
        shutil.copy2(template_src, template_dst)

    print(f"构建完成: {dist_dir}")


if __name__ == "__main__":
    build()
