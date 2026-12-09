#!/usr/bin/env bash
# Build an unsigned resp_metrics.app for the current Mac architecture.
# Run from the repository root after: uv pip install -e ".[desktop]" pyinstaller
set -euo pipefail
cd "$(dirname "$0")/../.."
pyinstaller --noconfirm --clean --windowed \
  --name resp_metrics \
  --icon "$PWD/packaging/macos/resp_metrics.icns" \
  --osx-bundle-identifier org.neures.resp_metrics \
  --distpath build/macos/dist --workpath build/macos/work --specpath build/macos \
  --collect-all dash \
  --collect-all plotly \
  --collect-data resp_metrics \
  --copy-metadata resp_metrics \
  --copy-metadata labchart_parser \
  --copy-metadata numpy \
  --copy-metadata pandas \
  --collect-submodules adichtion \
  --copy-metadata adichtion \
  --exclude-module adichtion.ui \
  --exclude-module PySide6 \
  packaging/macos/launcher.py
app=build/macos/dist/resp_metrics.app
# PyInstaller writes 0.0.0; stamp the package version and renew the ad hoc signature.
version=$(python -c "from importlib.metadata import version; print(version('resp_metrics'))")
plutil -replace CFBundleShortVersionString -string "$version" "$app/Contents/Info.plist"
codesign --force --deep --sign - "$app"
echo "Built $app (version $version)"
