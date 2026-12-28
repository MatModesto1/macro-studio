"""Ponto de entrada do Macro Studio."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from macro_studio.models import get_app_dir
from macro_studio.ui import MacroStudioApp
from macro_studio.win32_io import enable_dpi_awareness


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    if "--smoke-test" in args:
        tmp_dir = Path(tempfile.mkdtemp())
        app = MacroStudioApp(app_dir=tmp_dir, start_listener=False)
        app.root.update_idletasks()
        app.close()
        return

    enable_dpi_awareness()
    app = MacroStudioApp(app_dir=get_app_dir())
    app.run()


if __name__ == "__main__":
    main()
