"""Open Station in its own window.

The window comes from pywebview when it's installed. Without it, or with
``--browser``, Station opens in your web browser instead and keeps running
until you press Ctrl+C in the terminal.
"""

from __future__ import annotations

import sys
import threading
import webbrowser
from pathlib import Path

from .journal import Journal
from .server import make_server


def run(journal_root: Path, *, browser: bool = False, port: int = 0) -> None:
    """Start Station: open the journal, start the local server, and show the window (or the
    browser)."""
    journal = Journal(journal_root)
    server = make_server(journal, port)
    thread = threading.Thread(target=server.serve_forever, name="station-server", daemon=True)
    thread.start()
    try:
        if browser or not _window(server, journal):
            print(f"Station is open in your browser at {server.url}")
            print("Press Ctrl+C here to quit.")
            webbrowser.open(server.url)
            try:
                thread.join()
            except KeyboardInterrupt:
                print()
    finally:
        server.shutdown()
        server.server_close()
        journal.close()


def _window(server, journal: Journal) -> bool:
    """Show the app window and block until it closes. False if no window is available."""
    try:
        import webview  # pywebview
    except ImportError:
        print("The window library isn't installed, so opening in the browser instead.", file=sys.stderr)
        return False

    background = journal.theme().colors["background"]

    class Api:
        """What the page may ask the window for: only a file picker."""
        def pick_file(self):
            """Show the system's 'open file' dialog and return the chosen file as a link (used
            by Ctrl+Shift+L)."""
            try:
                kind = webview.FileDialog.OPEN  # pywebview 5.1 and later
            except AttributeError:
                kind = webview.OPEN_DIALOG
            chosen = window.create_file_dialog(kind, allow_multiple=False)
            if not chosen:
                return None
            path = Path(chosen[0] if isinstance(chosen, (list, tuple)) else chosen)
            return {"uri": path.as_uri(), "name": path.stem}

    window = webview.create_window(
        "Station", server.url, width=1280, height=860, min_size=(720, 520),
        background_color=background, text_select=True, js_api=Api(),
    )

    # No last-moment save is requested when the window closes: asking the page
    # anything while the window is closing makes it freeze. The page saves
    # moments after each change and again whenever it loses focus instead.

    # The installer provides Qt. Ask for it by name so pywebview doesn't try
    # GTK first, which needs system libraries outside Station's environment.
    try:
        import qtpy  # noqa: F401
        gui = "qt"
    except Exception:
        gui = None
    try:
        webview.start(gui=gui)
    except Exception as e:  # no usable GUI backend
        print(f"Couldn't open the window ({e}); opening in the browser instead.", file=sys.stderr)
        return False
    return True
