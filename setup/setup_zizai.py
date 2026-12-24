"""Install the copied ziz distribution from setup.bat."""

import json
import os
from pathlib import Path
from platform import machine
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


def install(installation=None):
    installation = Path(installation or Path(__file__).resolve().parents[1]).resolve()
    if os.name != "nt" or sys.version_info[:2] != (3, 14) or machine() != "AMD64" or sys.maxsize <= 2**32:
        raise RuntimeError("Windows x64のPython 3.14を選んでください。配布時の検証版は3.14.10です。")

    wheels = list((installation / "dist").glob("zizai_runtime-*.whl"))
    if len(wheels) != 1:
        raise ValueError("dist/ にzizのwheelが1件入った配布物を一式コピーしてください。")
    catalog = installation / "connectors"
    team_template = installation / "team-defaults" / "project-template"
    requirements = installation / "setup" / "requirements.txt"
    if not any(catalog.glob("*/*_definition.yaml")):
        raise ValueError("配布物の connectors/ がありません。")
    if not requirements.is_file():
        raise ValueError("配布物の setup/requirements.txt がありません。")

    runtime = installation / ".venv"
    python = runtime / "Scripts" / "python.exe"
    if runtime.is_symlink() or runtime.is_junction():
        raise ValueError("リンクされた .venv は使用できません。")
    if runtime.exists():
        if not (runtime / "pyvenv.cfg").is_file() or not python.is_file():
            raise ValueError("既存の .venv を確認してください。")
        subprocess.run([str(python), "-I", "-c", "import sys; from platform import machine; "
                        "assert sys.version_info[:2] == (3, 14) and machine() == 'AMD64' and sys.maxsize > 2**32, "
                        "'The existing .venv must use Windows x64 Python 3.14.'"], check=True)
    else:
        print("個人環境 .venv を作成しています。", flush=True)
        subprocess.run([sys.executable, "-I", "-m", "venv", str(runtime)], check=True)

    wheel = f"zizai-runtime[forms] @ {wheels[0].as_uri()}"
    pip = [str(python), "-I", "-m", "pip", "--isolated", "install"]
    print("ziz本体と共通ライブラリを導入しています。", flush=True)
    subprocess.run([*pip, "-r", str(requirements), wheel], check=True)
    # pip can skip a local wheel with the same version on a repeat installation.
    subprocess.run([*pip, "--force-reinstall", "--no-deps", str(wheels[0])], check=True)

    environment = os.environ.copy()
    for name in ("ZIZAI_CONFIG_FILE", "ZIZAI_CONNECTORS_DIR"):
        environment.pop(name, None)
    subprocess.run([str(python), "-I", "-c",
                    "import sys; from zizai.connectors import configure_connectors; configure_connectors(sys.argv[1])",
                    str(catalog)], env=environment, check=True)
    subprocess.run([str(python), "-I", "-m", "zizai.kernel_registration", "zizai-runtime", "ziz 個人環境",
                    json.dumps({"ZIZAI_HOME": str(installation)})], check=True)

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
    print("セットアップが完了しました。VS Codeで「ziz 個人環境」を選んでください。")


if __name__ == "__main__":
    try:
        install()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"セットアップに失敗しました。{error}") from error
