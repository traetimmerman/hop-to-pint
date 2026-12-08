import os
import subprocess
from collections.abc import Iterator
from importlib.metadata import distributions
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def build_publisher_archive(output: Path) -> None:
    """Package the publisher and its locked runtime dependencies for Lambda."""
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".publisher-") as temporary:
        root = Path(temporary).resolve()
        site_packages = _sync_runtime_dependencies(root / "runtime")
        archive_path = root / "publisher.zip"
        with ZipFile(archive_path, "w", compression=ZIP_DEFLATED) as archive:
            for path in sorted(_portable_wheel_files(site_packages)):
                _write_file(archive, path, path.relative_to(site_packages))

            for path in sorted((PROJECT_ROOT / "hop_to_pint").rglob("*.py")):
                _write_file(archive, path, path.relative_to(PROJECT_ROOT))

        archive_path.replace(output)


def _sync_runtime_dependencies(environment: Path) -> Path:
    env = {**os.environ, "UV_PROJECT_ENVIRONMENT": str(environment)}
    env.pop("VIRTUAL_ENV", None)
    subprocess.run(
        [
            "uv",
            "sync",
            "--frozen",
            "--no-default-groups",
            "--no-install-project",
            "--no-build",
        ],
        cwd=PROJECT_ROOT,
        env=env,
        check=True,
    )
    python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    result = subprocess.run(
        [
            str(python),
            "-I",
            "-c",
            "import sysconfig; print(sysconfig.get_path('purelib'))",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return Path(result.stdout.strip())


def _portable_wheel_files(site_packages: Path) -> Iterator[Path]:
    for distribution in distributions(path=[str(site_packages)]):
        wheel_metadata = distribution.read_text("WHEEL") or ""
        tags = [
            line.removeprefix("Tag: ")
            for line in wheel_metadata.splitlines()
            if line.startswith("Tag: ")
        ]
        # The publisher is also built on macOS, so only platform-independent wheels can be staged.
        if not tags or any(not tag.endswith("-none-any") for tag in tags):
            raise ValueError(
                f"Publisher dependency {distribution.name} is not platform-independent"
            )
        for installed_file in distribution.files or ():
            relative_path = Path(installed_file)
            # Installer records hash scripts whose shebangs contain the staging path.
            if (
                relative_path.name == "RECORD"
                and relative_path.parent.suffix == ".dist-info"
            ):
                continue
            if (
                not relative_path.is_absolute()
                and ".." not in relative_path.parts
                and relative_path.suffix != ".pyc"
            ):
                yield site_packages / relative_path


def _write_file(archive: ZipFile, path: Path, relative_path: Path) -> None:
    # Checkout timestamps and permissions should not affect the CDK asset hash.
    entry = ZipInfo(relative_path.as_posix())
    entry.external_attr = 0o644 << 16
    archive.writestr(entry, path.read_bytes(), compress_type=ZIP_DEFLATED)


if __name__ == "__main__":
    build_publisher_archive(PROJECT_ROOT / "build" / "publisher.zip")
