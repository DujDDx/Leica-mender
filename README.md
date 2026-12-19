# Leica-mender

[中文说明](README.zh-CN.md) · [Disclaimer](DISCLAIMER.md) · [License](LICENSE.md)

Desktop software for macOS and Windows that masks hot pixels, dead pixels and bad columns of the Leica M9, M9-P and M-E (Typ 220), the CCD
cameras whose original service software is no longer available. It finds new defects in your own dark frames, adds them to the camera's own
defect table, and writes the table to the camera, either through an SD card or directly over USB.

> **Unofficial community project. Not affiliated with, authorized or supported by Leica Camera AG.**
> **Noncommercial use only.** No Leica firmware is included.

## Status

**Version 0.1.0, early.** The core, the interface (guided and expert mode) and both write procedures are written, with user, technical
and developer documentation. **Everything has been tested only in the simulated camera
[Leica-bedrock](https://github.com/DujDDx/leica-bedrock), which runs the original firmware. No write has been tried on a real camera.**
The macOS and Windows card handling and the desktop window have not yet been run on those systems. There are no installers yet.

Read [what has not been verified](docs/technical.md#9-not-verified) before you use it on a camera.

## Features

- Guided mode for owners who repair their own camera, and an expert mode for workshops, in one window, in English and Chinese
- Detection from dark frames (and optional flat frames), clustering, and every limit of the camera's own correction code checked before a write
- Strict writing: a verified full backup first; on the SD card data first and the command file last, flushed, read back without cache and
  ejected; over USB only the one allowed data type, read back afterwards
- Only the defect table changes; every other byte of the calibration chip is checked to stay the same
- Offline: no network access, no telemetry

## Running

Python 3.10 or newer:

```bash
python3 -m pip install -r requirements.txt
```

```bash
python3 -m m9mender
```

`python3 -m m9mender --browser` opens the same interface in a browser on 127.0.0.1.

## Documentation

- [User guide](docs/user-guide.md) · [用户手册](docs/user-guide.zh-CN.md)
- [Technical documentation](docs/technical.md): formats, write procedures, threat model, what is not verified
- [Developer guide](docs/developer.md): setup, tests, the simulator, rules for changes
- The original design (Chinese): [docs/superpowers/specs/](docs/superpowers/specs/2026-12-18-m9-defect-mender-design.md)

Supported for writing: M9, M9-P and M-E (Typ 220) with firmware 1.202, 1.210 or 1.216. The M Monochrom is view-only for now.

## License

[PolyForm Noncommercial 1.0.0](LICENSE.md). Commercial use, for example in a paid repair service, is not permitted. When you pass the software on,
include [LICENSE.md](LICENSE.md) and [NOTICE](NOTICE).
