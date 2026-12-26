"""Application entry point."""

from __future__ import annotations

import logging
import sys
import traceback
from pathlib import Path

from cleanframe import __app_name__, __version__
from cleanframe.logging_setup import setup_logging

log = logging.getLogger("cleanframe")


def _install_excepthook() -> None:
    def hook(exc_type, exc, tb):
        log.critical("Unhandled exception", exc_info=(exc_type, exc, tb))
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox

            if QApplication.instance():
                box = QMessageBox(QMessageBox.Critical, "Unexpected error",
                                  f"{exc_type.__name__}: {exc}\n\nDetails were written to the log file.")
                box.setDetailedText("".join(traceback.format_exception(exc_type, exc, tb)))
                box.exec()
        except Exception:
            pass

    sys.excepthook = hook


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    log_file = setup_logging()
    log.info("%s %s starting (log: %s)", __app_name__, __version__, log_file)
    _install_excepthook()

    from PySide6.QtWidgets import QApplication

    from cleanframe.ui.main_window import MainWindow
    from cleanframe.ui.theme import apply_theme

    QApplication.setApplicationName(__app_name__)
    QApplication.setOrganizationName(__app_name__)
    QApplication.setApplicationVersion(__version__)
    app = QApplication(argv)
    apply_theme(app)
    window = MainWindow()
    window.show()
    files = [a for a in argv[1:] if not a.startswith("-")]
    if files and Path(files[0]).is_file():
        window.open_video(Path(files[0]))
    code = app.exec()
    log.info("Exiting with code %s", code)
    return code


if __name__ == "__main__":
    sys.exit(main())
