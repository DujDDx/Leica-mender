# Leica-mender

[中文说明](README.zh-CN.md) · [Disclaimer](DISCLAIMER.md) · [License](LICENSE.md)

Desktop software for macOS and Windows that masks hot pixels, dead pixels and bad columns of the Leica M9, M9-P and M-E (Typ 220), the CCD
cameras whose original service software is no longer available. It finds new defects in your own dark frames, adds them to the camera's own
defect table, and writes the table to the camera, either through an SD card or directly over USB.

> **Unofficial community project. Not affiliated with, authorized or supported by Leica Camera AG.**
> **Noncommercial use only.** No Leica firmware is included.

## Status

**Design phase. There is no working software yet.** The design is in
[docs/superpowers/specs/2026-12-18-m9-defect-mender-design.md](docs/superpowers/specs/2026-12-18-m9-defect-mender-design.md) (Chinese).

The facts it builds on come from the analysis of the original firmware and from tests in the simulated camera
[Leica-bedrock](https://github.com/DujDDx/leica-bedrock). **No write procedure has been tried on a real camera yet.**

## Planned

- Guided mode for owners who repair their own camera, and an expert mode for workshops, in one window
- Detection from dark frames (and optional flat frames), clustering and every limit of the camera's own correction code checked before a write
- Strict writing: a verified full backup first; on the SD card data first and the command file last, flushed, read back without cache and
  ejected; over USB only the one allowed data type, read back afterwards
- Complete user, technical and developer documentation in English and Chinese

## License

[PolyForm Noncommercial 1.0.0](LICENSE.md). Commercial use, for example in a paid repair service, is not permitted. When you pass the software on,
include [LICENSE.md](LICENSE.md) and [NOTICE](NOTICE).
