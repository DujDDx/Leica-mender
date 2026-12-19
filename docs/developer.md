# Leica-mender developer guide

For version 0.1.0. [中文](developer.zh-CN.md)

How to set up, run and test Leica-mender, how the code is organised and how to change it safely. Read [technical.md](technical.md) first for the formats and procedures, and [CONTRIBUTING.md](../CONTRIBUTING.md) for the rules.

---

## 1. Setup

Python 3.10 or newer. From the repository folder:

```bash
python3 -m venv .venv
```

```bash
.venv/bin/python -m pip install -r requirements.txt
```

(On Windows: `.venv\Scripts\python`.)

| Dependency | For | Needed for the tests |
|---|---|---|
| numpy | detection, DNG decoding | yes |
| pywebview | the desktop window | no |
| pyusb + libusb | USB | no (the tests use a fake camera) |

There is no front-end tool chain. The interface is plain HTML, CSS and ES modules under `ui/`; edit and reload.

Rules for dependencies: only from their official source (PyPI, python.org, libusb.info), pinned in `requirements.txt`. Do not add front-end build tools or anything loaded from a CDN.

---

## 2. Running

| Command | What it does |
|---|---|
| `python3 -m m9mender` | the desktop window (pywebview) |
| `python3 -m m9mender --browser` | the same interface in the default browser, served on 127.0.0.1 |
| `--port N` | fixed port for `--browser` (default: a free one) |
| `--no-open` | with `--browser`: only print the address |
| `--fake-card DIR` | use a folder as an SD card (repeatable); real cards are not listed then |
| `--debug` | web inspector in the window |

The development server binds to 127.0.0.1 only and prints an address with a random token in the fragment (`#token=…`). Every API call must send that token in `X-Token`; the Host header is checked; only the endpoint names are accepted; a strict Content-Security-Policy is sent.

### Working without a camera

```bash
M9MENDER_HOME=/tmp/m9home python3 -m m9mender --browser --fake-card /tmp/card
```

- `M9MENDER_HOME` keeps your test workspaces apart from real ones.
- `--fake-card` gives the interface a "card" that is a folder. Prepare a backup card in the interface, then play the camera: put a chip image as `EEPROM.BIN` into the folder and collect the card.
- Chip images for testing: `tests/fixtures.py` builds synthetic ones (`chip_image()`); with Leica-bedrock, `bedrock.firmware.sample_chip(bedrock.firmware.load())` gives the firmware's template chip. Keep such files out of the repository (`*.bin` is ignored).
- Synthetic DNGs: `write_dng()` in `tests/simsensor.py` writes them with planted defects.

To play the camera fully, run the card folder in the simulator (section 4): the original firmware then executes exactly what the software wrote.

---

## 3. Tests

```bash
python3 -W error::ResourceWarning -m unittest discover -s tests
```

| File | Covers |
|---|---|
| `test_blemish.py` | table parsing, building, validation, all firmware limits, clustering |
| `test_detect.py` | detection on synthetic DNGs |
| `test_core.py` | chip parsing and checks, surgical rebuild, package checks, counterexamples to the HTML tool's errors |
| `test_sdcard.py` | the SD procedure on folder cards: failure at every step, read-back mismatch, system junk files, collecting |
| `test_api.py` | the whole guided flow through the API for SD and USB (fake PTP camera), factory lock, whitelist, only endpoints public |
| `test_simulator.py` | end to end in Leica-bedrock (section 4) |

`tests/fixtures.py` builds synthetic chips and tables; `tests/simsensor.py` is the sensor-correction model used by the detection tests.

The whole suite takes about 75 s, most of it the simulator tests.

---

## 4. Tests in the simulator

`tests/test_simulator.py` runs the cards and USB commands this program makes in the Leica-bedrock simulated camera, with the original firmware 1.216:

- backup by card; write by card; verification backup; rollback by card, each time checking the table the firmware has loaded into RAM;
- USB write, read back, restart, read back;
- refusals (wrong confirmation, unknown CCDDATA, refused PTP types) with no chip events at all.

It needs the Leica-bedrock repository, its tool chain and the firmware file, as described in that repository. It looks for Leica-bedrock next to this repository, or where `LEICA_BEDROCK` points:

```bash
LEICA_BEDROCK=/path/to/Leica-bedrock python3 -m unittest tests.test_simulator
```

Without them the tests are skipped, not failed. A simulation is not a camera: the flash chips are stand-ins (technical.md, section 9).

---

## 5. Layout

```
m9mender/
  core/            formats and rules, no I/O except reading DNGs
    pwad.py        PWAD archives; surgical replace()
    chip.py        the 256 KB chip: checks, identity, BLEMISH replacement, CRC
    blemish.py     the defect table: parse, validate, build, records from defects
    detect.py      defect detection
    dng.py         DNG raw reader
    package.py     baseline checks, write packages and their verification
  write/
    sdcard.py      the strict SD procedure (prepare, inspect, collect)
    ptp.py         PTP session with the whitelist; libusb transport
    usb.py         USB preflight, write, verification
    volumes/       card backends: base, folder (tests, --fake-card), macos, windows, linux
  workspace.py     one folder per camera; steps; packages; audit
  audit.py         append-only JSON-lines log
  errors.py        error codes and English texts; MenderError
  api.py           endpoints for the interface
  server.py        development server (127.0.0.1, token)
  app.py           pywebview window
ui/
  index.html, css/app.css
  js/app.js        state, rendering, settings, disclaimer
  js/api.js        bridge: pywebview or the development server
  js/guided.js     the seven steps
  js/expert.js     the six tabs
  js/sensor.js     sensor map (canvas) and pixel patches
  js/widgets.js    card picker, file picker, typed confirmation, problem lists
  js/dom.js, js/i18n.js
  i18n/zh.js, i18n/en.js
tests/
docs/
```

---

## 6. Rules for changes

1. **Every rule about what may be written lives in the core**, never only in the interface. The interface shows what the core decides.
2. **Only BLEMISH changes.** Anything that would change another item, another CCDDATA member, or the directory must fail the package verification.
3. **Only type 5/7 is written over USB.** Do not widen the whitelist in `ptp.Session`. Reading other types for diagnosis needs a review of what the firmware does with them first.
4. **The command files are fixed.** No user input goes into them.
5. **Never leave a command file that was not read back.** Any new step in `sdcard.prepare` must sit inside the `try` that removes `M9DBGCMD.INI` on failure.
6. **Every failure is a `MenderError` with a code.** Add the code and its English text to `errors.py`, and its Chinese text to the `err` map in `ui/i18n/zh.js` (and `en.js` if it differs).
7. **No network**, no telemetry, nothing from a CDN.
8. **No firmware in the repository**, nothing extracted from it, no other people's chip copies, DNGs or serial numbers.

### Adding a table check

1. In `core/blemish.validate()` append `problem('table.<name>', …)` for a blocking problem, or in `warnings()` for a warning.
2. Add `'table.<name>'` with its English template to `MESSAGES` in `errors.py`.
3. Add the Chinese text to `err` in `ui/i18n/zh.js`.
4. Add a test in `tests/test_blemish.py` that triggers it and one that stays just inside the limit.

The interface shows the new problem without further changes.

### Adding an endpoint

1. A method on `api.Api` with `@endpoint()`, or `@endpoint(mutating=True)` if it changes anything. Return a dict; raise `MenderError` for errors.
2. Keep everything else on `Api` private (leading `_`): only endpoints may be public. `test_only_endpoints_are_public` checks this, because pywebview hands public attributes to the page.
3. Call it from the interface with `act('name', [args], busyLabel)` (`ui/js/app.js`).

### Adding interface text

Add the key to both `ui/i18n/zh.js` and `ui/i18n/en.js`. (Error texts are different: English comes from `errors.py`, so only `zh.js` has an `err` map.) A quick check that both have the same keys:

```bash
node -e "Promise.all(['zh','en'].map(l=>import('./ui/i18n/'+l+'.js'))).then(([z,e])=>{const k=o=>Object.keys(o.default).filter(x=>x!=='err').sort().join();console.log(k(z)===k(e)?'same keys':'keys differ')})"
```

---

## 7. Card backends

A backend (`write/volumes/base.Backend`) lists volumes and provides the primitives the SD procedure uses: `sync_file`, `sync_dir`, `read_uncached`, `remount`, `eject`, `set_label`, `prepare_volume` (no-index markers) and `junk` (system files beside ours). `remount_required` says whether reading back needs an unmount/mount first.

`FolderBackend` is a folder; it records every call and can fail at a chosen step (`fail_at`), which the tests use to check that no unchecked command file is ever left behind.

The macOS and Windows backends have not been run on those systems yet. When testing them, use cards prepared for the simulator, not a camera, and check:

- only removable volumes are listed, with the right file system, size and partition count;
- after `prepare`, the files on the card (read on another machine) are exactly what was meant;
- pulling the card at each step leaves the states listed in technical.md, section 6.4;
- eject really releases the card.

---

## 8. Not done yet

- Installers, code signing, notarisation (planned with PyInstaller, with a hash-locked requirements file).
- Runs of the macOS and Windows backends and the pywebview window on those systems.
- M Monochrom support (its firmware has to be analysed first).
