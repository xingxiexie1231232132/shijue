"""Pack an exact, preselected image set for Pulsar2 INT8 calibration."""

import shutil
import sys
import tarfile
from pathlib import Path


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


def main():
    if len(sys.argv) != 3:
        raise SystemExit("usage: pack_calibration.py IMAGE_DIR EXPECTED_COUNT")

    source = Path(sys.argv[1])
    expected_count = int(sys.argv[2])
    images = sorted(
        path for path in source.iterdir() if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
    )
    if len(images) != expected_count:
        raise RuntimeError(
            f"calibration image count mismatch: {len(images)} != {expected_count}"
        )

    output_root = Path("tmp_images")
    image_root = output_root / "images"
    shutil.rmtree(output_root, ignore_errors=True)
    image_root.mkdir(parents=True)

    for source_image in images:
        shutil.copy2(source_image, image_root / source_image.name)

    with tarfile.open(output_root / "images.tar", "w") as archive:
        for image_path in sorted(image_root.iterdir()):
            archive.add(image_path, arcname=image_path.name)

    print(f"packed {len(images)} calibration images from {source}")


if __name__ == "__main__":
    main()
