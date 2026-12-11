# macOS desktop app (prototype)

The desktop app opens a LabChart recording and shows the same cycle review as
`resp-metrics-review` in a native macOS window. It needs no terminal and no
browser. Calculations, review files and exports are those of the installed
package.

## Download

Releases from 0.3.0 provide a prebuilt app for Apple silicon Macs. The app is
not signed or notarised. Unzip it, open it once, then allow it under **System
Settings › Privacy & Security › Open Anyway**. Older macOS versions also accept
a right-click followed by **Open**.

The prebuilt app bundles [adichtion](https://github.com/Neures-1158/adichtion),
which is licensed under GPL-3.0-or-later, so the app as a whole is distributed
under that licence. The `resp_metrics` package itself remains under the MIT
licence. The download includes the licence texts and the source locations.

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

Pressure channels must be in cmH₂O. When a native file stores a selected
pressure in volts, the app applies the channel calculation saved in LabChart,
as `labchart_formulas` does, and lists these channels before the review opens.
Compare one value with LabChart. A pressure in volts with no calculation is
rejected with the channel name: calibrate the channel in LabChart or export the
recording to TXT. A pressure with an implausibly small amplitude is listed among
the warnings before the review opens.

Only the selected channels of a native file are read.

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
the Mac that builds it (about 190 MB). The app is not signed. A copy built
elsewhere must be allowed on first launch, as described under
[Download](#download).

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
twitch. Blocks with a `suppr` or `supp` comment are skipped. The page lists
the values and shows every trace, with the 1 s MIP window shaded, the twitch
baseline (dotted) and peak (dashed), and the stimulation channel with its
detection threshold on the right axis.

**View** in a table row scrolls to its traces, and **↑ Table** returns to the
row. **Exclude** sets an item aside, with an optional reason. Excluded items
stay listed, struck through. The decisions are saved as they change in
`reviews/<name>.maneuvers.json` next to the recording, and reloaded when the
recording is measured again. The summary at the top gives, over the retained
items, per condition (the block name without its trailing numbers, such as
`b_stim` or `r_stim` at 90 %), the best 1 s MIP of each pressure and the mean ±
SD twitch amplitude.
When the block comments give the stimulation intensity, such as `r_stim_90_1`,
a recruitment curve plots the twitch amplitudes against it.

**Save CSV…** writes `<name>-mip.csv` and `<name>-twitch.csv`, with every item
and two columns, `excluded` and `reason`. **← Settings** returns to the setup
page, **Review breathing** reviews the cycles of the same recording, and
**Next recording** measures the next recording in the folder. The definitions
are in [metrics.md](metrics.md#mip-and-twitch-pressures).
