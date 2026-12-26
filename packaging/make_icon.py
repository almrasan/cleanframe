"""Render the application icon to packaging/cleanframe.ico from the in-app logo mark."""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtGui import QGuiApplication  # noqa: E402

from cleanframe.ui.icons import logo_pixmap  # noqa: E402


def main() -> None:
    _app = QGuiApplication(sys.argv)
    out = Path(__file__).with_name("cleanframe.ico")
    # Qt's ICO writer stores one image; 256px is scaled down by Windows.
    if not logo_pixmap(256).toImage().save(str(out), "ICO"):
        raise SystemExit("Could not write icon (Qt ICO plugin missing?)")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
