"""Of Qt a container needs what draws nothing, for no window of the app opens there (sim_gui/qt_parts.py): the rest is a third of the image.
Run by the Dockerfile, right after the packages have come."""
from pathlib import Path
import re

import PySide6

KEPT = "Core|Network|WebSockets"
NEEDED = re.compile(rf"__init__\.py|_config\.py|_git_pyside_version\.py|support/.*|libpyside6\.abi3\.so.*|Qt(?:{KEPT})\.abi3\.so"
                    rf"|Qt/lib/lib(?:Qt6(?:{KEPT})\.so|icu).*|Qt/plugins/tls/.*")
qt = Path(PySide6.__file__).parent
freed = 0
for path in sorted(qt.rglob("*"), key=lambda one: len(one.parts), reverse=True):
    if path.is_dir() and not path.is_symlink():
        if not any(path.iterdir()):
            path.rmdir()
    elif not NEEDED.fullmatch(path.relative_to(qt).as_posix()):
        freed += path.lstat().st_size
        path.unlink()
print(f"Left out of Qt: {freed / 1e6:.0f} MB")
