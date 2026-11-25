import os
import sys

# Ensure project root directory is in sys.path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if __name__ == "__main__":
    if "--daemon-check" in sys.argv:
        from tools.unlocker_core import check_daemon_updates
        check_daemon_updates()
        sys.exit(0)

    from tools.gui_app import AntigravityUnlockerApp
    app = AntigravityUnlockerApp()
    app.mainloop()

