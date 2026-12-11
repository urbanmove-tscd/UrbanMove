"""Empaqueta cada Lambda en un .zip listo para desplegar.

Uso:  python lambdas/package.py [carpeta_salida]      (por defecto lambdas/dist)

Cada zip contiene el código de la Lambda (handler.py y sus módulos) más el
paquete común `lambda_shared/`. No hace falta instalar dependencias: solo se
usa la librería estándar y boto3, que ya viene en el runtime de Lambda.

Lo usan:
- infra/localstack/deploy-lambdas.sh para desplegar en LocalStack.
- El CI (job "Lambdas"), que publica los zips como artefactos.
"""

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LAMBDAS = [
    "datalake_ingest",
    "reservation_expiration",
    "maintenance_detector",
    "datamart_builder",
    "relocation_planner",
]
SKIP_DIRS = {"tests", "__pycache__", "dist"}


def add_folder(zf: zipfile.ZipFile, folder: Path, prefix: str = "") -> None:
    for path in sorted(folder.rglob("*.py")):
        relative = path.relative_to(folder)
        if SKIP_DIRS & set(relative.parts):
            continue
        zf.write(path, f"{prefix}{relative.as_posix()}")


def package(name: str, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{name}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        add_folder(zf, ROOT / name)
        add_folder(zf, ROOT / "lambda_shared", prefix="lambda_shared/")
    return target


def main() -> None:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist"
    for name in LAMBDAS:
        target = package(name, out_dir)
        print(f"{target}  ({target.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
