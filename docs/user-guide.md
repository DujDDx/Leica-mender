# Leica-mender user guide

For version 0.1.0. [中文](user-guide.zh-CN.md)

Leica-mender masks new hot pixels and bad lines on Leica M9-family CCD cameras. It finds the defects in dark frames, adds them to the camera's defect table and writes the table back to the camera.

> **Read section 1, "Safety", first.** This software rewrites a calibration chip that belongs to this one camera. If the chip's data are lost, they cannot be recovered from anywhere.

---

## Contents

1. [Safety](#1-safety)
2. [Supported cameras](#2-supported-cameras)
3. [Installing and starting](#3-installing-and-starting)
4. [The window](#4-the-window)
5. [Guided mode: the seven steps](#5-guided-mode-the-seven-steps)
6. [Shooting dark and flat frames](#6-shooting-dark-and-flat-frames)
7. [Expert mode](#7-expert-mode)
8. [SD card or USB](#8-sd-card-or-usb)
9. [Preparing for USB](#9-preparing-for-usb)
10. [Rolling back to the backup](#10-rolling-back-to-the-backup)
11. [Where the data are kept](#11-where-the-data-are-kept)
12. [Common problems and messages](#12-common-problems-and-messages)
13. [When to stop](#13-when-to-stop)

---

## 1. Safety

**What is in the camera.** The body holds a 256 KB calibration chip. Besides the defect table it holds the gain and offset values, the colour balance, the numbers of the sensor and the board, and other data measured for this one camera at the factory. The defect table is only one item on it.

**Where the risks come from.**

- **Never tried on a real camera.** Every write procedure has been verified only in a simulated camera (Leica-bedrock) running the original firmware. A real camera may differ in ways the simulator does not show. **Every write is an experiment.**
- **Power loss.** With an SD card the camera first erases the whole chip and then writes the new data. Over USB the camera rebuilds and rewrites the chip itself. A power loss during those few seconds loses the chip's data either way.
- **The wrong camera.** An SD write card cannot know which camera it ends up in. A write card made for camera A, put into camera B, overwrites all of B's calibration data with A's.
- **A command file left on a card.** The camera runs `M9DBGCMD.INI` from the card every time it is switched on and every time a card is inserted. The software deletes it when it reads the card back. **Never put a card that still has a command file into any camera.**

**What the software does about them.**

- It does not write anything without a complete, checked backup of this camera's chip.
- A write package can only be made from this camera's backup plus your changes. Afterwards the software checks byte by byte that the new data differ from the backup only in the defect table.
- On an SD card the data are written first and the command file last; every file is flushed to the card and read back past the system's cache; if any step fails, the command file is deleted.
- Over USB only the defect data (type 5/7) can be read and written. The other types, which can replace firmware parts, are locked out in the code.
- Before each write you type the last 4 characters of the camera's serial number.
- The software works offline. It does not connect to the internet or send anything anywhere.

**What you do.**

- Charge the battery fully before writing. While writing, do not switch off, pull the card or the cable, or touch the camera.
- Keep the backup safe. The software stores it on the computer (section 11); **make another copy somewhere else**, such as a USB stick or cloud storage.
- Let the software read a write card back as soon as the camera has used it (this deletes the command file), then format the card in the camera.
- Do not write another camera's backup into yours, and do not give your backup to others to write into theirs.
- Stop in any of the cases in section 13.

There is no warranty; see [DISCLAIMER.md](../DISCLAIMER.md) in the repository.

---

## 2. Supported cameras

| Model | Firmware | What works |
|---|---|---|
| M9, M9-P | 1.202, 1.210, 1.216 | Everything |
| M-E (Typ 220) | 1.210 (the M-E firmware is M9 1.210) | Everything |
| M Monochrom (CCD) | any | Viewing only. Its firmware has not been analysed, so this version does not write to it |
| Other models or firmware versions | — | Viewing only |

Over USB the software reads the model and firmware version before writing and refuses anything not in this list. With an SD card it cannot read the firmware version; check it yourself in the camera's menu.

---

## 3. Installing and starting

There is no installer yet; the software runs with Python.

1. Install Python 3.10 or newer (the official installer from python.org).
2. Download this repository, open a terminal in its folder and install the dependencies:

```bash
python3 -m pip install -r requirements.txt
```

3. Start it:

```bash
python3 -m m9mender
```

When the window opens, read and accept the disclaimer. The button at the top right switches between Chinese and English.

Without pywebview, the same interface opens in a browser (listening on 127.0.0.1 only, with a one-time token in the address):

```bash
python3 -m m9mender --browser
```

A browser has no system file dialog: to choose DNGs or a backup file, paste their full paths into the box, one per line.

---

## 4. The window

- **Status bar at the top**: the camera (sensor number), the date of the baseline backup, whether the draft has changes, the write method.
- **Top right**: the Guided / Expert switch and the language button. Both modes use the same data; you can switch at any time.
- **Guided mode**: the seven steps on the left. A step opens when the steps before it are done.
- **Expert mode**: the sensor map on the left and six tabs on the right: Records, Checks, Chip, Compare, Write, Log.

There is one workspace per camera, named after the sensor number. The software opens the last one used; with several cameras, switch in the camera list at the top.

---

## 5. Guided mode: the seven steps

### Step 1 · Choose the write method

- **SD card (recommended)**: the software prepares an SD card; when the camera starts, it reads the card, erases the chip and writes it. No driver is needed and it works the same on Windows and macOS. You insert and remove the card a few times.
- **Write to the camera over USB**: the camera is connected by cable and the software sends the new defect data directly. Windows needs a driver first, and on macOS photo programs must be closed; see section 9.

Either way, **step 2 needs a full backup on an SD card**: over USB only the defect data can be read, not the chip's other calibration data.

### Step 2 · Back up the calibration chip (required)

This backup is the only basis for rolling back later.

1. Take an SD card **formatted in this camera**: FAT, one partition, 32 GB or less. Insert it into the computer.
2. Select it in the list (only removable cards are listed; a card that does not qualify is marked red, with the reason) and click "Prepare backup card".
   - Any `M9DBGCMD.INI` and `EEPROM.BIN` already on the card are not deleted but moved into a folder `M9M_OLD/<time>/`.
   - The software writes a command file that holds only `ep s 0 0` (save the chip to the card) and `song` (play a tune when done).
   - It reads the card back, compares, and ejects it safely. Remove the card when it says so.
3. Put the card into the camera and switch it on. **When the tune has played**, switch it off. It takes a few seconds.
4. Put the card back into the computer, select it and click "Read backup". The software:
   - deletes the command file first;
   - reads `EEPROM.BIN` and checks its size, structure, CRC and defect table;
   - if all is well, stores it in the workspace as the "baseline".

**Already have a backup file?** Open "I already have a backup file EEPROM.BIN" and import it. It is checked just the same. If your defect table was damaged earlier by another tool, use a backup from **before** that.

**The backup was refused?** See section 12. A wrong CRC, or a file of nothing but 0xFF, usually means the chip is already damaged; **do not go on writing**.

### Step 3 · Shoot and import dark frames

See section 6 for how. At least 2 dark frames; flat frames are optional.

Choose or paste the DNG files and click "Import and check". The software checks each one: a supported model, the right size (5216 × 3472), all from the same camera.

### Step 4 · Detect and preview

Click "Start detection"; it takes about a minute. The software looks for:

- **pixels**: hot pixels (in dark frames) and dead pixels (in flat frames);
- **columns**: whole columns or parts of columns;
- **rows**: whole rows or parts of rows;
- **clusters**: a few bad pixels close together, stored as one record.

Defects the factory already masked have been corrected by the camera and do not show in the DNGs, so everything found here is **new**.

The results are added to the draft; no factory record is changed. In the sensor map below, blue are factory records, red are new ones and orange are the detected pixels. Scroll to zoom, drag to move, double-click to reset. To look at or change single records, switch to expert mode.

### Step 5 · Build the new table

The software checks the draft against all limits of the camera's firmware, for example:

- at least 4 pixels from the edge of the sensor;
- at most 42 pixels per cluster, with a limited area;
- a limited total size of the column, row and cluster records (2000 bytes when there are clusters);
- 64 KB for the whole table.

When all pass, click "Build write package". The software builds the new data and checks them again: they parse; compared with the backup only the defect table differs; every other part of the chip is the same byte for byte. Each check is listed.

### Step 6 · Write to the camera

**Before writing:** charge the battery and tick "The battery is fully charged".

**With an SD card:**

1. Insert a card formatted in this camera, select it and click "Prepare write card".
2. In the confirmation, type the last 4 letters or digits of the serial number:
   - of the **body serial number** (under the camera, also in the photos' EXIF) if the imported DNGs carried it;
   - otherwise of the sensor number (CCDNR, shown on the Chip tab of expert mode).
3. The software writes the new data as `EEPROM.BIN` and **only then** the command file `ep e 0 0` (erase), `ep l 0 0` (write), `song`; it reads them back and ejects the card. The card's label becomes `M9W` and the last characters of the sensor number, so you can tell which camera it is for.
4. **Check that the label matches, then put the card into this camera** and switch it on. Do not touch the camera; **wait for the tune** (about half a minute).
5. Switch off, take the card out and put it back into the computer. Select it, tick "I heard the tune" and click "Read write card". The software deletes the command file at once, so the camera cannot run it again.

**Over USB:**

1. Switch the camera on, set its USB mode to PTP in the menu and connect it.
2. Click "Check camera". The software reads the model, firmware version and serial number and tells you whether the camera can be written.
3. Click "Write to camera" and type the last 4 characters of the serial number. The software first reads the defect data now in the camera, which must be exactly those of the step 2 backup, or it refuses; then it sends only the new defect data (type 5/7) and reads them back at once.
4. Do not pull the cable or switch off while writing. The software waits up to 3 minutes. **If it says the camera did not confirm, the camera may still be writing its chip: leave it switched on for at least 5 minutes and do not remove the battery**, then switch it off and on and read back in step 7.

### Step 7 · Verify

- **SD card**: make another backup (as in step 2) and click "Read and compare"; the software compares the whole chip read back with the write package byte by byte.
- **USB**: switch the camera off and on, reconnect and click "Read back and compare".

If it passes, you are done. You can also shoot dark frames again a few days later and go back to step 3: the masked pixels should not show up again.

**It did not pass?** Do not write again. Roll back to the baseline (section 10) and read section 13.

---

## 6. Shooting dark and flat frames

**Dark frames (required)**

1. Set the camera to DNG. Switch off long-exposure noise reduction in the menu.
2. Put the lens cap on (and keep light away from the viewfinder area too) and shoot in a dark place.
3. ISO 160, 1 to 4 seconds, **at least 2 frames**. Only pixels that show in several frames count as defects, which rules out chance noise.
4. You can add a few at 1/1000 s, also with the cap on.
5. Shoot soon after switching on, while the camera is cool. A warm sensor shows many temporary bright pixels that are not defects.

**Flat frames (optional)**

An evenly lit white wall, lens out of focus, about 1 EV brighter than the meter says; 2 frames or more. Flat frames find dead pixels and dark lines, which dark frames do not show.

**Do not use**: JPGs, resized or edited DNGs, frames from another camera.

---

## 7. Expert mode

Expert mode is for experienced users and repairers. It has no step order, but **every safety check stays**: no write without a baseline backup, a checked write package and the right confirmation.

### Sensor map (left)

- Scroll to zoom, drag to move, double-click to reset.
- The boxes above switch factory records, new records and the detection overlay on and off.
- Click a place on the map or a record: below it you see the dark frame there, enlarged to single pixels (left), and an **estimate** of the correction (right). The estimate is an approximation, not the camera's own interpolation.

### Records

- Filter by kind (pixel, column, double column, row, cluster) and source (factory, new).
- Click any row: the map moves there and shows the enlargement.
- "Add": a record typed in by hand, in **sensor coordinates** (DNG coordinates plus 26, 22).
- "Edit", "Delete": change new records. A cluster can be "split" into single pixels.
- Factory records are locked. They can be changed or deleted only after ticking "Unlock factory records". **That is rarely needed.**
- "Export JSON", "Import JSON": save or load the draft. "Reset draft": back to the factory table of the baseline.

### Checks

Shows live whether the draft meets all firmware limits, with the reason for each problem. Warnings (such as duplicate records or adjacent rows) do not stop the build but deserve a look.

### Chip

Offset, size and SHA-256 of every item in the baseline backup, the members inside the defect data (CCDDATA), and all backups in this workspace.

### Compare

Compares the defect tables of any two sources (baseline, draft, each backup, each write package) and lists which records of each kind were added and removed.

### Write

- Choose the write method, build the write package or export it to another folder.
- SD card: prepare the write card, read the write card.
- USB: check the camera, write, read back and compare.
- Roll back (section 10).

### Log

Every backup, build, write and verification in this workspace, with the time and the files' SHA-256. The log is append-only.

---

## 8. SD card or USB

| | SD card | USB |
|---|---|---|
| Needs | a FAT card with one partition, ≤ 32 GB | a driver on Windows; photo programs closed on macOS |
| What the camera does | erases the whole chip, writes the complete new chip | takes the new defect data, rebuilds and rewrites the chip itself |
| Knows which camera | no; the label and your confirmation | yes; reads model, firmware, serial number and current data first |
| Reads the firmware version | no | yes |
| Power loss | chip lost | chip lost |
| Recovery | write the baseline back by SD card | the same: write the baseline back by SD card |

Neither has been tried on a real camera.

---

## 9. Preparing for USB

**Camera:** set the USB connection to **PTP** in the menu.

**macOS:** the system takes over PTP cameras by itself. Close Photos, Image Capture, Lightroom and the like before connecting. If the software still says the camera is in use, run this in Terminal and retry in the software right away (the system service restarts by itself after a while):

```bash
killall ptpcamerad
```

**Windows:** Windows uses its own camera driver (WPD), through which other programs cannot talk to the camera. The camera's driver must be replaced with **WinUSB**:

1. Use the open-source tool Zadig (zadig.akeo.ie). Download it only from there.
2. Connect the camera and switch it on; in Zadig select the Leica camera (menu Options → List All Devices), choose WinUSB and click Replace Driver.
3. To go back to the original driver: in Device Manager, right-click the camera, "Uninstall device", tick "Delete the driver software for this device", then unplug and replug the cable; Windows installs its default driver again.

This only affects the driver for this camera on this computer; nothing in the camera is changed.

**Software:** USB needs pyusb and libusb. On macOS libusb can be installed with Homebrew; on Windows the libusb DLL is needed (a later installer will include it). Without them the software says "pyusb and libusb are needed for USB".

---

## 10. Rolling back to the backup

Rolling back writes the step 2 baseline backup back into the camera.

Expert mode → Write → "Roll back to the baseline" → select a card → "Prepare rollback card". It works exactly like an SD write, with the same confirmation; the card's label is `M9R` and the number. Put it into the camera, wait for the tune, put it back into the computer and click "Read write card". Then, on the same tab under "Read the whole chip back with an SD card", make another backup and click "Read and compare": the software compares it with the baseline.

A rollback restores the **whole chip**, all calibration data included, so a camera written over USB is rolled back by SD card too. This version has no USB rollback.

You can roll back as often as you like, as long as you have the baseline backup.

---

## 11. Where the data are kept

By default:

- macOS: `~/Documents/M9 Mender/`
- Windows: `Documents\M9 Mender\`

The environment variable `M9MENDER_HOME` moves it elsewhere.

There is one folder per camera, named after the sensor number:

| Name | Contents |
|---|---|
| `backups/` | every chip backup, with time and hash, read-only, never overwritten. The first usable one is the baseline |
| `detect/` | detection results |
| `draft.json` | the current draft |
| `packages/` | every write package built, with its manifest |
| `state.json` | the workspace state |
| `audit.log` | the log, append-only |

**Keep another copy of the `backups/` folder.**

Imported DNGs are not copied; the software only records their paths and hashes.

---

## 12. Common problems and messages

**My SD card is not in the list.** Only removable cards are listed. Some card readers show up as fixed disks; try another reader.

**"The card has the file system exFAT / NTFS".** Format the card in the camera. Cards over 32 GB usually come as exFAT, which the camera does not take.

**"The card has 2 partitions".** Format it in the camera or use another card.

**"Unexpected files on the card".** When reading back, a temporary file of the software was still there, or a backup card already had an `EEPROM.BIN`. The command file has been deleted. Prepare the card again; if it happens again, use another card or format this one in the camera. Photos and other files on the card are left alone.

**"The file … on the card is not what was written".** The card or the reader may be faulty. The command file has been deleted, so the card will not make the camera do anything. Use another card.

**The camera played no tune.** Wait a minute. If still nothing, switch off and let the software read the card (which deletes the command file). No `EEPROM.BIN` on a backup card means the camera did not run the command: check that the card was formatted in this camera and the files are in its root. If this happens with a write card, do **not** try again and again; make a backup first to see the chip's state (section 13).

**"The backup cannot be used for writing".** The reason is given:

- wrong size, wrong CRC, nothing but 0xFF or 0x00: the backup or the chip is damaged;
- problems in the defect table: it may have been damaged earlier by another tool. Find an older backup.

**"This is not a backup card made by this software", "This is not the write card".** The wrong card was chosen; nothing on it was changed. After using a write card, first click "Read write card" in step 6, then prepare a backup card to verify.

**"The command file could not be removed".** The card was pulled out or disconnected while it was being made. **Do not put this card into any camera.** Connect it again and prepare it once more, or format it on the computer.

**"The confirmation does not match".** The dialog says whether it wants the body serial number or the sensor number. Only letters and digits count.

**"This is not the camera of this workspace" (USB).** The connected camera does not match the backup. Connect the right camera, or make a backup of this one.

**"The defect data in the camera differ from the backup" (USB).** The camera's defect table was changed after the backup. Make a new backup.

**"Another program uses the camera" (USB).** See section 9.

**"Writing is not supported for … firmware …".** See section 2.

**Hundreds of pixels detected.** The camera may be warm, or the exposure too long or the ISO too high. Let it cool down and shoot again at ISO 160, 1 to 4 s.

---

## 13. When to stop

In any of these cases **do not write again and do not keep trying**. Keep the files on the card and the workspace folder, and ask the community for help:

- The backup is refused with a CRC error, or holds nothing but 0xFF / 0x00.
- Verification fails after a write, or after a rollback too.
- Power was lost, or the card or cable pulled, during a write.
- The camera behaves in a new way after starting: wrong colours, stripes, a bright frame, error messages, it does not start.
- The model or firmware is not in the list of section 2.
- The software reports an error you do not understand.

When asking for help, give the camera model and firmware, the step where it happened, the message the software showed and the last lines of the log (expert mode → Log). **Do not post the chip backup publicly**; it belongs to your camera and holds its serial numbers.
