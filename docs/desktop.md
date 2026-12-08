# macOS desktop app (prototype)

The desktop app opens a LabChart recording and shows the same cycle review as
`resp-metrics-review` in a native macOS window. It needs no terminal and no
browser. Calculations, review files and exports are those of the installed
package.

## Use

1. Open `resp_metrics.app` and choose a recording (`.txt`, or `.adicht`).
   The app includes the [adichtion](review.md#open-a-native-labchart-recording-experimental)
   converter for `.adicht` files. Some recordings cannot be read by adichtion
   1.1.0. Export those to TXT from LabChart.
2. Choose an analysis configuration in the [batch JSON format](batch.md#configure-your-own-recordings),
   or cancel to use a channel named `Flow` with the default settings.
3. Review the cycles as in the [Dash guide](review.md). **Save review** writes the
   review file to a `reviews` folder next to the recording.

Without a configuration, only recordings with a `Flow` channel in a declared
unit open. Use a JSON file for other channel names, pressures, ratings or
marker labels.

From a checkout, `resp-metrics-desktop` opens the same window after
`uv pip install -e ".[desktop]"`, which also installs adichtion on Python 3.11
or later.

## Build the app

On a Mac, from the repository root:

```bash
uv pip install -e ".[desktop]" pyinstaller
packaging/macos/build_app.sh
```

The script writes `build/macos/dist/resp_metrics.app` for the architecture of
the Mac that builds it (about 250 MB). The app is not signed. On first launch,
right-click it, choose **Open** and confirm.

To check a build without the file dialogs, run it with a preset recording. The
command prints `SMOKE OK` and closes the window when the review is served.

```bash
RESP_METRICS_DESKTOP_SOURCE="$PWD/examples/data/labchart_file_pressures.example.txt" \
RESP_METRICS_DESKTOP_CONFIG="$PWD/examples/batch/pressures.json" \
build/macos/dist/resp_metrics.app/Contents/MacOS/resp_metrics
```

## Prototype limits

- One recording per launch. Close the window and reopen the app for another.
- Channels come from the configuration file. There is no channel picker yet.
- No batch run from the app. Use `resp-metrics-batch`.
- Unsigned build for the building Mac's architecture only.
