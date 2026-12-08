"""Regenerate the README screenshot using Chrome and the public pressure demo."""

import argparse
import json
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from werkzeug.serving import make_server

from resp_metrics.review import create_app
from resp_metrics.review_data import ReviewData

ROOT = Path(__file__).resolve().parents[1]
MAC_CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", help="Path to a Chrome or Chromium executable")
    args = parser.parse_args()
    chrome = (
        args.chrome
        or shutil.which("google-chrome")
        or shutil.which("chromium")
        or shutil.which("chromium-browser")
        or (str(MAC_CHROME) if MAC_CHROME.is_file() else None)
    )
    if chrome is None:
        parser.error("Chrome or Chromium is required. Pass its path with --chrome.")

    options = json.loads((ROOT / "examples/batch/pressures.json").read_text())
    source = ROOT / "examples/data/labchart_file_pressures.example.txt"
    with TemporaryDirectory(prefix="resp-review-") as directory:
        work = Path(directory)
        screenshot = work / "review.png"
        app = create_app(ReviewData(source, **options), work / "demo.review.json")
        with make_server("127.0.0.1", 0, app.server, threaded=True) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                capture = subprocess.run(
                    [
                        chrome,
                        "--headless",
                        "--use-gl=angle",
                        "--use-angle=swiftshader",
                        "--enable-unsafe-swiftshader",
                        f"--user-data-dir={work / 'chrome'}",
                        "--window-size=1440,1080",
                        "--virtual-time-budget=12000",
                        "--dump-dom",
                        f"--screenshot={screenshot}",
                        f"http://127.0.0.1:{server.server_port}/",
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
            finally:
                server.shutdown()
                thread.join()

        if (
            not screenshot.is_file()
            or "44/44 retained" not in capture.stdout
            or "gl-canvas-context" not in capture.stdout
            or "WebGL is not supported" in capture.stdout
        ):
            raise SystemExit("Dash did not render the demo curves and summary.")

        destination = ROOT / "img/dash-review.png"
        shutil.copyfile(screenshot, destination)
        print(f"Updated {destination.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
