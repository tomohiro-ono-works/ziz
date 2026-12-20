"""Install the copied ZizAI distribution from the setup Notebook."""

import ctypes
import json
import os
from pathlib import Path
from platform import machine
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


def register_user_environment(installation):
    import winreg

    bin_folder = str(installation / "bin")
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
        try:
            original_path, value_type = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            original_path, value_type = "", winreg.REG_EXPAND_SZ
        entries = original_path.split(";") if original_path else []
        normalized = {os.path.normcase(os.path.normpath(os.path.expandvars(entry.strip('"')))) for entry in entries}
        if os.path.normcase(os.path.normpath(bin_folder)) not in normalized:
            winreg.SetValueEx(key, "Path", 0, value_type, ";".join([*entries, bin_folder]))
        winreg.SetValueEx(key, "ZIZAI_HOME", 0, winreg.REG_SZ, str(installation))
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 2, 2000, None)


def install(installation=None):
    installation = Path(installation or Path(__file__).resolve().parents[1]).resolve()
    bootstrap = installation / "setup" / ".venv"
    if os.name != "nt" or sys.version_info[:2] != (3, 14) or machine() != "AMD64" or sys.maxsize <= 2**32:
        raise RuntimeError("Windows x64のPython 3.14を選んでください。配布時の検証版は3.14.10です。")
    if Path(sys.prefix).resolve() != bootstrap:
        raise RuntimeError("このsetupフォルダに作成した .venv をカーネルとして選んでください。")

    wheels = list((installation / "dist").glob("zizai_runtime-*.whl"))
    if len(wheels) != 1:
        raise ValueError("dist/ にZizAIのwheelが1件入った配布物を一式コピーしてください。")
    catalog = installation / "connectors"
    team_template = installation / "team-defaults" / "project-template"
    requirements = installation / "setup" / "requirements.txt"
    if not any(catalog.glob("*/*_definition.yaml")):
        raise ValueError("配布物の connectors/ がありません。")
    if not requirements.is_file():
        raise ValueError("配布物の setup/requirements.txt がありません。")

    launcher = installation / "bin" / "ziz.cmd"
    command = ('@echo off\r\nsetlocal\r\nset "ZIZAI_HOME=%~dp0.."\r\n'
               '"%~dp0..\\setup\\.venv\\Scripts\\python.exe" -I -m zizai.cli %*\r\n').encode("ascii")
    if launcher.exists() and launcher.read_bytes() != command:
        raise FileExistsError("既存の bin/ziz.cmd はZizAIの起動コマンドと内容が異なります。")

    runtime = installation / "runtime" / ".venv"
    python = runtime / "Scripts" / "python.exe"
    if runtime.exists():
        if runtime.is_symlink() or runtime.is_junction() or not (runtime / "pyvenv.cfg").is_file() or not python.is_file():
            raise ValueError("既存の runtime/.venv を確認してください。")
    else:
        subprocess.run([sys.executable, "-I", "-m", "venv", str(runtime)], check=True)

    wheel = f"zizai-runtime[forms] @ {wheels[0].as_uri()}"
    kernel_environment = {"ZIZAI_HOME": str(installation)}
    for executable, name, display in (
        (sys.executable, "zizai-setup", "ZizAI セットアップ"),
        (str(python), "zizai-runtime", "ZizAI 共用実行"),
    ):
        print(f"{display} のパッケージを準備しています。", flush=True)
        subprocess.run([executable, "-I", "-m", "pip", "--isolated", "install", "-r", str(requirements), wheel],
                       check=True)
        # pip skips local wheels with the same version unless reinstallation is requested.
        subprocess.run([executable, "-I", "-m", "pip", "--isolated", "install", "--force-reinstall", "--no-deps",
                        str(wheels[0])], check=True)
        if name == "zizai-runtime":
            subprocess.run([executable, "-I", "-m", "zizai.kernel_registration", name, display,
                            json.dumps(kernel_environment)], check=True)
        else:
            subprocess.run([executable, "-I", "-m", "ipykernel", "install", "--user", "--name", name,
                            "--display-name", display, "--env", "ZIZAI_HOME", str(installation)], check=True)

    environment = os.environ.copy()
    for name in ("ZIZAI_CONFIG_FILE", "ZIZAI_CONNECTORS_DIR"):
        environment.pop(name, None)
    subprocess.run([str(python), "-I", "-c",
                    "import sys; from zizai.connectors import configure_connectors; configure_connectors(sys.argv[1])",
                    str(catalog)], env=environment, check=True)

    for directory in (".ziz/config", "references", "models"):
        (installation / directory).mkdir(parents=True, exist_ok=True)
    personal_template = installation / "project-template"
    if not personal_template.exists():
        if team_template.is_dir():
            with TemporaryDirectory(prefix=".zizai-template-", dir=installation) as scratch:
                copy = Path(scratch) / "template"
                shutil.copytree(team_template, copy)
                copy.rename(personal_template)
        else:
            personal_template.mkdir()
    launcher.parent.mkdir(exist_ok=True)
    launcher.write_bytes(command)
    register_user_environment(installation)
    print("セットアップが完了しました。新しいターミナルで ziz init を使えます。")
