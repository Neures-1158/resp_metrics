# macOS desktop app (prototype)

The desktop app opens a LabChart recording and shows the same cycle review as
`resp-metrics-review` in a native macOS window. It needs no terminal and no
browser. Calculations, review files and exports are those of the installed
package.

## Use

1. Open `resp_metrics.app` and click **Choose recording…**. Text exports
   (`.txt`) and native LabChart files (`.adicht`) are accepted. The app
   includes the [adichtion](review.md#open-a-native-labchart-recording-experimental)
   converter for native files.
2. Check the channels. The menus list the channels stored in the file with
   their units, and the app preselects likely matches such as `flow`, `Pes`
   or `Pga`. Leave Pdi empty to derive it as `Pga − Pes`. Add a row under
   **Ratings** for each rating channel, such as a visual analogue scale.
3. Check the inspiration and expiration labels. The most frequent comments
   of the file are listed below them.
4. Set the breathing mode and, for tension-time indices, the measured
   maximum Pdi or Pga.
5. Click **Analyse and review**. Unit or flow sign warnings are listed before
   the review opens. **Save review** writes the review file to a `reviews`
   folder next to the recording.

**Save configuration…** writes the settings in the
[batch JSON format](batch.md#configure-your-own-recordings), so that the same
settings can be reloaded with **Load configuration…** or used by
`resp-metrics-batch` and `resp-metrics-review --config`. Use **File › Open
another recording…** to start again.

Pressure channels must be calibrated in cmH₂O in the recording. A native file
whose pressures are stored in volts, without a LabChart units conversion, is
rejected with the channel name. Calibrate the channel in LabChart or export the
recording to TXT. A pressure with an implausibly small amplitude is listed among
the warnings before the review opens.

Native files are converted with only the selected channels. A 150 MB
recording with 18 blocks at 10 kHz takes about one minute on a recent Mac.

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
the Mac that builds it (about 190 MB). The app is not signed. On first launch,
right-click it, choose **Open** and confirm.

To check a build without the window, run it with a preset recording. It applies
the suggested channels, then the optional configuration, serves the review and
prints `SMOKE OK` with the number of cycles and warnings.

```bash
RESP_METRICS_DESKTOP_SOURCE="$PWD/examples/data/labchart_file_pressures.example.txt" \
RESP_METRICS_DESKTOP_CONFIG="$PWD/examples/batch/pressures.json" \
build/macos/dist/resp_metrics.app/Contents/MacOS/resp_metrics
```

## Prototype limits

- One recording at a time.
- No batch run from the app. Use `resp-metrics-batch`.
- Unsigned build for the building Mac's architecture only.

## MIP and twitches

**MIP and twitches…** measures blocks without cycles from the pressure and
**Stimulation** channels. A block whose comment contains the **MIP blocks**
text (default `mip`) is a MIP. Each pulse on the stimulation channel is a
twitch. Blocks with a `suppr` or `supp` comment are skipped. A second window
lists the values and shows every trace, with the 1 s MIP window shaded and
the twitch baseline (dotted) and peak (dashed). **Save CSV…** writes
`<name>-mip.csv` and `<name>-twitch.csv`. The definitions are in
[metrics.md](metrics.md#mip-and-twitch-pressures).
