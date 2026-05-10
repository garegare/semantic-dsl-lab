from pathlib import Path

# パス解決を一箇所に寄せて、resource の参照先を固定する。
PACKAGE_DIR = Path(__file__).resolve().parent
SRC_DIR = PACKAGE_DIR.parent
ROOT_DIR = SRC_DIR.parent
SHARED_RESOURCES_DIR = ROOT_DIR / "shared_resources"
# 既存コード互換のため当面 alias を残す。
RESOURCES_DIR = SHARED_RESOURCES_DIR
