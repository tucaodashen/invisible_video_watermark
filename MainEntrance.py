import multiprocessing
import os
from pathlib import Path
import sys


def image_arguments(args):
    extensions = {".png", ".jpg", ".jpeg", ".webp", ".avif"}
    return list(
        dict.fromkeys(
            str(Path(arg).resolve())
            for arg in args
            if Path(arg).suffix.lower() in extensions and Path(arg).is_file()
        )
    )


if __name__ == "__main__":
    multiprocessing.freeze_support()
    images = image_arguments(sys.argv[1:])
    root = Path(sys.argv[0]).resolve().parent
    os.chdir(root)
    if not Path("assets").is_dir():
        raise RuntimeError("缺少 assets 资源目录")
    from GUI import Startup_Splash

    sys.exit(Startup_Splash.start(images))
