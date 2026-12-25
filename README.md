# ForeTwin console

Operator software for **ForeTwin**, a 10 m digital twin of an agricultural landscape that is kept up
to date from 30 m satellite observations. For every 240 m block and every observation, ForeTwin
decides to **update** the twin, **retain** it, or **defer** the decision, and records why. This
software lets you browse that record: every past state of the twin, every decision, and the evidence
behind it.

It has two read-only consoles: a **web console** in the browser and a **terminal console**.

![Web console showing the synthetic demo data](docs/web_console.png)

*Web console with the synthetic demo data that comes with this software.*

## Run it

You need [Python](https://www.python.org/downloads/) 3.12 or newer. An internet connection is needed
only for the first run, to install the packages. No GPU or satellite account is needed.

**Windows:** download or clone this repository and double-click `run_windows.bat`.

**Linux or macOS:**

```bash
bash run_linux_mac.sh
```

The first run installs the packages into a local `.venv` folder and creates the demo data, then opens
<http://127.0.0.1:8765> in your browser. Press `Ctrl+C` in the terminal window to stop.

**Manual install:**

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # Linux or macOS
pip install -e .
foretwin-console web            # web console
foretwin-console terminal       # terminal console
```

## Web console

| Panel | Shows |
| --- | --- |
| Block map | Decision, change probability, time since the last write, or the twin image |
| 3D twin view | Block evidence of one version, or all versions stacked in time |
| Ledger history | Every decision for the selected block, with its reason |
| Repository timeline | Decision shares and storage per version |

Click a block on the map to select it and a bar on the timeline to open that version. The left and
right arrow keys step through the versions. In the 3D view, drag to rotate and scroll to zoom.
**Export ledger (CSV)** saves the decisions of the open version.

Options: `--port 9000` (if port 8765 is already in use), `--no-browser`.

## Terminal console

Best in a window of at least 150 × 44 characters.

| Key | Action |
| --- | --- |
| `,` `.` | Previous or next version |
| Arrow keys | Select a block |
| `m` | Change the map layer |
| `e` | Export the ledger of this version to `exports/` |
| `t` | Light or dark theme |
| `q` | Quit |

Options: `--version 5`, `--block 1217`, `--light`.

## Demo data

The demo is **synthetic**: fields, a river, one crop season and passing clouds, generated from a fixed
random seed. It is not real imagery and does not reproduce any published result. It is created in
`demo_data/` (about 45 MB); delete that folder to create it again.

## Open your own twin

```bash
foretwin-console web --state path/to/repository
```

A repository is a folder with these files:

| File | Content |
| --- | --- |
| `base.npz` | `twin`: starting state, `uint16`, 4 × 1200 × 1200 (blue, green, red, near-infrared; reflectance × 10000) |
| `deltas/v0001.npz`, … | `idx`: updated blocks; `patches`: their new pixels, *n* × 4 × 24 × 24 |
| `versions.parquet` | One row per version: `version`, `time`, `sensor`, `n_updated_blocks`, `delta_bytes` |
| `ledger.parquet` | One row per block and version: `decision`, `reason`, `p_change`, `confidence`, `evidence` |
| `meta.json` | `strategy`, `config`, `base_time` |

`TwinRepository` in [`state.py`](foretwin_console/state.py) writes this format, and
[`demo.py`](foretwin_console/demo.py) is a complete example. The consoles expect a 12 × 12 km area at
10 m, in 240 m blocks numbered row by row from the north-west corner.

## Third-party software

The web console includes [three.js](https://threejs.org) (MIT licence, see
[`THREE_LICENSE.txt`](foretwin_console/static/vendor/THREE_LICENSE.txt)).
