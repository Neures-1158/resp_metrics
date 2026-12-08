"""PyInstaller entry point for the macOS desktop app.

The app re-runs its own executable as the bundled adichtion converter when
resp_metrics sets RESP_METRICS_RUN_ADICHTION for the conversion subprocess.
"""

import os
import sys

if os.environ.get("RESP_METRICS_RUN_ADICHTION"):
    from adichtion.cli import main as convert

    convert(sys.argv[1:])
    sys.exit(0)

from resp_metrics.desktop import main  # noqa: E402

if __name__ == "__main__":
    main()
