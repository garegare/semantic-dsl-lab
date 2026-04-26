from pathlib import Path


# パス解決を一箇所に寄せて、resource の参照先を固定する。
PACKAGE_DIR = Path(__file__).resolve().parent
SRC_DIR = PACKAGE_DIR.parent
ROOT_DIR = SRC_DIR.parent
RESOURCES_DIR = ROOT_DIR / "resources"
