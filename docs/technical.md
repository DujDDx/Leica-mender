# Leica-mender technical documentation

For version 0.1.0. [中文](technical.zh-CN.md)

This document describes the data formats, the two write procedures, the threat model and everything that has not been verified on a real camera. It is meant for repairers, reviewers and contributors. Users start with the [user guide](user-guide.md).

The firmware facts come from the static analysis of the M9 firmware and from runs of the original firmware in the Leica-bedrock simulator. This repository contains no firmware and nothing extracted from it.

---

## 1. Status

| Part | State |
|---|---|
| Table and chip formats, checks, rebuild | unit tests; checked against the firmware's template chip from the simulator |
| Detection | unit tests on synthetic DNGs; on real M9 DNGs in the earlier tools this code comes from |
| SD procedure | unit tests with a folder as the card, with faults injected at every step; end to end in Leica-bedrock (backup, write, verify, rollback) |
| USB procedure | unit tests with a fake camera; end to end in Leica-bedrock (write, read back, restart, read back) |
| macOS and Windows card backends | written against the system interfaces, **not run on those systems yet** |
| pywebview window | **not run yet** (the interface was tested in a browser through the development server) |
| Real camera | **nothing has been tried on a real camera** |

---

## 2. The calibration chip

The sensor board carries a 256 KB serial NOR flash (M25P20 class). Flash can only turn ones into zeros; it has to be erased before it is written. The firmware keeps a second copy of the same partition in the body's internal flash.

### 2.1 Layout

```
0x00000  PWAD directory header: "PWAD", entry count, directory offset
...      directory entries: offset, size, 8-byte name
0x00FFC  data start; every member starts on a 4-byte boundary, zero padding between members
...      members
...      fill up to the end (the camera writes a uniform fill byte)
0x3FFFC  CRC-32 of everything before it
```

The CRC is the usual CRC-32 polynomial, but with neither initial nor final inversion: `zlib.crc32(data, 0xFFFFFFFF) ^ 0xFFFFFFFF`.

Items of a typical chip:

| Item | Contents |
|---|---|
| GAINOFS | gain and offset per channel |
| COLBAL | colour balance |
| CCDDATA | an inner PWAD with CREATE, BLEMISH, WREF, LIN |
| CCDBNR | sensor board number |
| CCDNR | CCD serial number |
| DULOUTP | dual-output matching |

The software only reads CCDNR and CCDBNR (to name the workspace and bind backups to the camera) and only changes BLEMISH inside CCDDATA.

### 2.2 Rebuilding without touching the rest

The firmware's own layout is not what a plain PWAD writer produces (padding and ordering differ), so `pwad.build(pwad.members(x)) != x` for real chips. The software therefore never rebuilds a chip from scratch. `core/pwad.replace()` replaces one member in place:

1. It refuses archives with unaligned or overlapping members, and non-zero bytes in the padding behind the member.
2. It writes the new member, shifts all later members by the size difference (rounded to 4 bytes) and updates their directory offsets and the member's size.
3. With a fixed archive size (the chip) it checks that the area after the last member is zero padding followed by a uniform fill, and keeps that fill byte.

This happens twice: BLEMISH inside CCDDATA, then CCDDATA inside the chip. Then the CRC is recomputed.

### 2.3 Checks of a backup

`core/package.check_baseline()` accepts a chip image only if:

- it is exactly 262 144 bytes and not all 0x00 or all 0xFF;
- it is a valid PWAD and the directory is consistent (no duplicate names, members inside the image);
- the CRC matches;
- CCDDATA is a valid inner PWAD with a BLEMISH member;
- BLEMISH parses, its three size fields agree, and it passes the firmware limits (section 3.3).

A refused backup cannot become the baseline. A wrong CRC or an empty image usually means that the chip is already damaged.

---

## 3. The defect table (BLEMISH)

### 3.1 Header

| Offset | Size | Meaning |
|---|---|---|
| 0x00, 0x02, 0x04 | u16 each | table length − 8 (all three equal) |
| 0x08 | 2 × u8 | version 1.2 |
| 0x0C | u32 | creation time |
| 0x10 … 0x18 | 5 × u16 | record counts A, B, C, D, E |
| 0x1A … 0x27 | | kept as they are in the camera's table |
| 0x28 | | records, kind by kind |

If the size fields are wrong, the camera still loads the table at start-up, but reading it over USB fails. The software always writes all three.

### 3.2 Records

| Kind | Fields | Meaning |
|---|---|---|
| A | x, y | one pixel |
| B | x, y0, y1 | part of a column |
| C | x, y0, y1 | two neighbouring columns |
| D | y, x0, x1 | part of a **row** |
| E | x, y, w, h, mask | a cluster, a bit mask of w × h |

D is a row, not a column. This was confirmed in the correction code of the image processor and by running it. (The third-party `LeicaM9HotPixelRepair.html` writes vertical lines as D records; the test suite has counterexamples for that and for its other errors.)

### 3.3 Firmware limits

- every record at least 4 pixels from the sensor edge;
- a cluster has at most 42 pixels, and (w + w mod 2 + 8) × (h + 8) ≤ 1764;
- B, C, D and E records together at most 2000 bytes if there are clusters, else at most 0x8000 bytes;
- the whole table at most 0x10000 bytes;
- version 1.2.

`core/blemish.validate()` returns each violated limit as a problem; a draft with problems cannot become a package. `blemish.warnings()` reports duplicates and adjacent rows, which do not block.

### 3.4 Coordinates

The sensor is 5268 × 3516 pixels, the DNG 5216 × 3472. Sensor = DNG + (26, 22). This offset comes from the firmware; it is consistent with a third-party tool that masked hot pixels on a real M-E, but it has not been checked against a real DNG of a known defect (section 9).

---

## 4. Detection

`core/detect.analyze()` works on the raw CFA data of each DNG (uncompressed 16-bit and compressed 8-bit with linearisation table).

1. Each pixel is compared with the median of its 8 neighbours of the same colour at distance 4 (so that pixels inside a cluster still have mostly healthy neighbours).
2. The deviation is divided by a robust noise estimate of the frame. Pixels beyond `k` (default 8) are flagged: bright ones in dark frames, dark ones in flat frames.
3. A pixel counts if it is flagged in at least `min_count` frames of a kind (default 2; 1 if there is only one frame).
4. Columns and rows are searched in the mean of all frames of a kind, with their own threshold `column_k` (default 6), as whole lines or segments.
5. `blemish.from_defects()` converts to sensor coordinates, drops defects already covered by the table, and turns the rest into records: single pixels into A, column segments into B, neighbouring columns into C, rows into D, and pixels within 4 pixels of each other (or of an existing record) into E clusters, splitting where a cluster would exceed the limits.

Defects that the factory table already masks are corrected by the camera before the DNG is written, so detection only finds new ones.

---

## 5. Building a write package

`core/package.build(baseline, draft, method)`:

1. Builds the new BLEMISH from the draft (header bytes 0x1A … 0x27 from the camera's table, new creation time).
2. Checks it: firmware limits; it parses again to the same records (`check_roundtrip`); no factory record removed unless factory records were unlocked.
3. Replaces BLEMISH in the baseline's CCDDATA, and for `sd` CCDDATA in the chip, with the CRC recomputed.
4. Verifies the result:
   - `sd`: a valid chip; the directory has the same items in the same order; every item except CCDDATA is byte for byte the baseline's; inside CCDDATA every member except BLEMISH is the baseline's; the new BLEMISH reads back as built.
   - `usb`: the same for CCDDATA alone; no trailing data; at most 0x3F000 bytes.

The workspace stores the package under `packages/<time>-<method>-<hash>/` with a manifest of the SHA-256 of the data, the table and the baseline. Before anything is written, the files are hashed again and compared with the manifest, and the manifest's baseline must be the workspace's current baseline.

---

## 6. SD card procedure

### 6.1 What the camera does

At every start, and every time a card is inserted, the camera runs `\M9DbgCmd.ini` from the card, line by line:

| Command | Effect |
|---|---|
| `ep s 0 0` | saves the chip to `EEPROM.BIN` on the card |
| `ep e 0 0` | erases the chip, **even if `EEPROM.BIN` is missing or bad** |
| `ep l 0 0` | writes `EEPROM.BIN` into the chip; flash semantics, so the result is old AND new unless erased first |
| `song` | plays a tune |

At the next start without the card, the camera compares the CRC words of the chip and of the internal copy, sees that they differ and rebuilds the internal copy from the chip.

### 6.2 The command files

They are fixed. Nothing the user types goes into them. CRLF line ends, ASCII, upper-case 8.3 names.

| Card | `M9DBGCMD.INI` |
|---|---|
| backup | `ep s 0 0`, `song` |
| write, rollback | `ep e 0 0`, `ep l 0 0`, `song` |

`ep s` is never in the same file as `ep e` / `ep l`: it would overwrite `EEPROM.BIN` with the chip's contents. `song` comes last, so the tune means that the commands before it have returned. (The `song` key in `settings.json` can switch it off; the interface does not offer that.)

### 6.3 Preparing a card (`write/sdcard.prepare`)

1. **The card.** Only removable volumes; FAT12/16/32; exactly one partition; at most 32 GB; not write-protected; not a system disk. Other files on the card (photos) are left alone.
2. **The data.** For write and rollback cards: the data must be a valid chip (section 2.3), and the confirmation must equal the last 4 letters or digits of the body serial number (if known from the DNGs or USB) or of the CCD number.
3. **Clearing.** Earlier `M9DBGCMD.INI`, `EEPROM.BIN` and temporary files are moved into `M9M_OLD/<time>/`, the command file first. On macOS `.metadata_never_index` and `.fseventsd/no_log` are created so that Spotlight and fseventsd keep away.
4. **Data first.** `EEPROM.TMP` is written and flushed to the card, renamed to `EEPROM.BIN`, and the directory is flushed.
5. **Command file last.** Same way, `M9DBGCMD.TMP` → `M9DBGCMD.INI`.
6. **Read back.** On macOS and Linux the volume is unmounted and mounted again. Both files are read without the system cache and compared byte for byte with what was meant. No temporary file may be left, and a backup card must not hold an `EEPROM.BIN` (the camera writes it).
7. **Clean up.** AppleDouble files beside ours (`._EEPROM.BIN` etc.) are removed. The label is set (`M9BACKUP`, `M9W` + last 5 characters of the CCD number, `M9R` + the same for rollback).
8. **Eject** through the system. Only after a successful eject does the interface say the card can be removed.

**If step 5, 6 or the clean-up fails, the command file is removed** (and that removal is flushed too) before the error is reported. If it cannot be removed because the card is gone or unmounted, the error is `sd.undo`: the card may hold a command file that was not checked, and the user is told not to put it into any camera.

Flushing and uncached reading per system:

| | Flush | Read back |
|---|---|---|
| macOS | `fcntl(F_FULLFSYNC)` on the file and the directory | `fcntl(F_NOCACHE)` after unmount/mount |
| Windows | `FlushFileBuffers` (through `os.fsync`) | `FILE_FLAG_NO_BUFFERING` (reads from the card itself) |
| Linux (development only) | `fsync` | `O_DIRECT` after unmount/mount |

Ejecting: `diskutil eject` on macOS; on Windows lock, dismount and eject the volume (`FSCTL_LOCK_VOLUME`, `FSCTL_DISMOUNT_VOLUME`, `IOCTL_STORAGE_EJECT_MEDIA`).

### 6.4 What a pulled card leaves behind

| Card pulled | On the card | If put into the camera |
|---|---|---|
| while old files are moved away | the earlier card's files, partly moved | at most what that earlier card of ours would have done |
| while `EEPROM.TMP` is written | no command file | nothing |
| while `M9DBGCMD.TMP` is written | complete `EEPROM.BIN`, no `.INI` | nothing |
| after the rename of the command file | complete card | it works as intended, though not read back |

The only command files that can be on a card are ours with complete data, because the data are written and flushed before the command file exists.

### 6.5 Collecting a card (`write/sdcard.collect`)

1. The command file tells which card it is. A write card is never taken for a backup card (it holds the expected data itself, so it would "verify" a camera that was never read), nor the other way round; the wrong card is refused and left unchanged.
2. The command file is removed and the removal flushed.
3. Backup card: `EEPROM.BIN` is read uncached, checked as a chip and returned. Write card: it is compared with what was written.
4. Our files are moved into `M9M_OLD/<time>/` and the card is ejected.

A write is recorded in the workspace only if the user confirms having heard the tune. Verification is a separate backup card whose `EEPROM.BIN` must be identical to the write package (for a USB write: its CCDDATA must be identical to the package; after a rollback: identical to the baseline). A copy with another CCD number is refused for verification.

### 6.6 Notes from the simulator

- Writing a card made by this software, then starting without it: the chip equals the card's data and the internal copy is rebuilt from it.
- Power cut during the restore or during the rebuild of the internal copy (72 cases in the earlier study): the same card restores everything.
- At start-up only the CRC words of the two copies are compared. An erase that stops before it reaches the last 4 bytes goes unnoticed and the camera keeps the internal copy; a verification backup shows it.

---

## 7. USB procedure

### 7.1 PTP

| Operation | Use |
|---|---|
| 0x1001 GetDeviceInfo | model `M9 Digital Camera`, firmware version, serial number |
| 0x1002 / 0x1003 | open and close the session |
| 0x910A, params (size, 5, 7) | read CCDDATA (at most 0x3F000 bytes) |
| 0x910A, params (size, 0x56, 0) | read the table in use (at most 0x10000 bytes) |
| 0x9109, params (size, 5, 7) | write CCDDATA |

0x9109 with other types replaces firmware parts (5/1 gui.ar, 5/4 luts.ar, 0x13 bf.ar, 0x11 fpga, 0x14 body, 4 app). `write/ptp.Session` has a whitelist: only the operations above, only these parameters and sizes. Everything else raises `usb.refused` before anything is sent. `Session.write_ccddata()` is the only way to write: the data must be a PWAD with a BLEMISH member, without trailing bytes, at most 0x3F000 bytes, and it is always sent as `[len, 5, 7]`.

### 7.2 What the camera does with a write

1. It rebuilds the whole 256 KB partition in RAM with the new CCDDATA, keeping the other items.
2. It deletes and recreates CCDDATA in the internal flash.
3. It erases and writes the sensor-board chip.
4. It reloads the table.

The contents are not checked by the camera. A power loss before step 3 brings back the old data; during step 3 both copies are lost (all items, not only CCDDATA); after it the new data are used.

### 7.3 Procedure (`write/usb.py`)

1. **Preflight.** DeviceInfo: a supported model and firmware (1.202, 1.210, 1.216); the serial number must match the workspace's if known. Read CCDDATA twice; both reads must agree, and it must be byte for byte a CCDDATA the workspace knows (from the baseline backup or a recorded write). Otherwise `usb.baseline`: the camera's state is not what the package was built from.
2. **Write** once with 0x9109 type 5/7.
3. **Wait** up to 180 s for the answer: the camera answers only after it has erased and rewritten the chip, and how long a real one takes is not known. If no answer comes, or the read-back fails, the error is `usb.uncertain`: nothing more is sent, the write is recorded as not confirmed, and the user is told to leave the camera on for at least 5 minutes before a restart and verification.
4. **Read back** twice and compare with what was written.
5. **After a restart** (`usb_verify`): connect again, read back, compare.

A failed write is never retried automatically. Recovery is an SD rollback.

### 7.4 Platform notes

- macOS: `ptpcamerad` claims PTP cameras; libusb then reports busy (`usb.busy`). Close Photos and Image Capture, or stop the service.
- Windows: the camera needs the WinUSB driver (Zadig), because libusb cannot use the WPD driver.

Neither has been tried with a real camera.

---

## 8. Threat model

| Threat | Mitigation | What is left |
|---|---|---|
| Card pulled before the system wrote the data | data written and flushed before the command file exists; uncached read-back | none known |
| System cache returns what was meant, not what is on the card | unmount/mount and uncached reads | depends on the card reader honouring flushes |
| Files made by the system (`._*`, Spotlight, indexers, antivirus) | removal of AppleDouble files; no-index markers on macOS; only our names are checked | other software may still touch the card until it is ejected |
| Wrong disk | only removable FAT single-partition volumes ≤ 32 GB, never system disks; user selects | a removable disk that looks like a card |
| Command file left on the card | removed first on collecting; moved away before preparing; removed if making the card fails | a card that is never collected; a card pulled out before it could be removed (`sd.undo`) |
| Wrong camera (SD) | card label; typed confirmation; a verification backup **from the right camera** then shows its old data | the user puts the card into another camera anyway. That camera's chip then carries the first one's numbers, so a verification backup from *it* passes |
| Wrong camera (USB) | serial number check; current CCDDATA must be known to the workspace | none known |
| Backup of another camera | baseline bound to the CCD number; packages bound to the baseline hash | an imported file from another camera with the same CCD number |
| Bad table | all firmware limits checked; round trip; only BLEMISH may differ | firmware behaviour outside the analysed code |
| Writing a firmware part over USB | whitelist in the session; only `write_ccddata` writes | none known |
| `ep l` without `ep e` | fixed command files, always both | `ep e` times out on a slow chip (section 9) |
| Power loss while the chip is written | battery confirmation; instructions | **cannot be prevented**; SD rollback restores |
| Page code reaching the backend | the window exposes only the endpoints; the development server checks a token, the Host header and a fixed list of endpoints, with a strict CSP | none known |
| Network | none: no requests, no telemetry, no CDN | — |

---

## 9. Not verified

1. **No write has been tried on a real camera**, by SD card or USB.
2. **Erase time.** From the code: after an erase or write command the firmware waits at most 0x289 ticks (about 6.5 s) for the chip. If the real chip takes longer to erase, `ep e` fails and `ep l` writes to a chip that is not empty, which gives old AND new. The verification backup would show it; a rollback would then meet the same problem. The type and erase time of the real chip should be known before the first real write.
3. **DNG → sensor offset (26, 22)** is derived from the firmware. It agrees with a third-party tool reported to have fixed hot pixels on a real M-E, but has not been checked against a known defect in a real DNG.
4. **What the camera does while writing**: how long step 3 takes, whether it can switch itself off during it.
5. **Write protection, worn or half-erased cells** are not simulated.
6. **macOS and Windows backends** (diskutil, Win32 volume functions) have not been run on those systems; **the pywebview window** has not been run.
7. **Zadig / WinUSB and `ptpcamerad`** steps are from documentation, not tried with this camera.
8. **M Monochrom**: firmware not analysed; view only.
9. Whether the camera's own interpolation looks like the "estimated" correction in the preview.

---

## 10. Workspace format

`<home>/<CCD number>/`:

| File | Contents |
|---|---|
| `state.json` | identity (ccd, board, key), baseline hash, list of backups with problems, method, frames with hashes and EXIF summary, detection file, current package, writes, last verification, body serial number |
| `backups/chip-<time>-<hash8>.bin` | read-only; never overwritten |
| `detect/detect-<time>.json` | detected defects and the settings used |
| `draft.json` | draft records, modified flag |
| `packages/<id>/` | `EEPROM.BIN` (sd) or `CCDDATA` (usb), `BLEMISH`, `manifest.json` |
| `audit.log` | one JSON object per line, appended and flushed with `fsync` |

`<home>` is `M9MENDER_HOME` or `~/Documents/M9 Mender`. `settings.json` there holds the language, the accepted disclaimer, `factory_unlocked` and `song`.

---

## 11. Desktop application

- Python core, interface in the system web view through pywebview (WebKit on macOS, Edge WebView2 on Windows). No build step, no external resources.
- Only the methods of `api.Api` decorated with `@endpoint` reach the page (`window.expose`). Every endpoint returns `{ok: true, …}` or `{ok: false, error: {code, params, text}}`; mutating endpoints hold a lock, so two operations cannot run at once.
- Guided mode is enforced on the Python side: each step requires the previous ones (`Workspace.require`). Expert mode skips only that ordering. The baseline, the package check against its manifest and the confirmation apply in both modes.
- Error codes are defined once in `m9mender/errors.py`; the interface translates them (`ui/i18n/*.js`).
