"""Errors and check results with a stable code, so that the user interface can show them in the user's language.

Every message the user may see has a code here.  The English text is the reference; ui/i18n/*.json translate the codes.
"""

MESSAGES = {
    # calibration chip
    'chip.size': 'The file has {size} bytes instead of 262144: the copy is not complete.',
    'chip.empty': 'The file has no contents: the chip was empty or could not be read.',
    'chip.not_pwad': 'This is not a calibration archive.',
    'chip.crc': 'Wrong checksum: the copy is damaged. A chip written with "ep l" but without "ep e" looks like this.',
    'chip.directory': 'The directory of the archive is damaged.',
    'chip.entry': 'Directory entry {index} is damaged.',
    'chip.duplicate': 'The item {name} occurs twice.',
    'chip.no_ccddata': 'The chip has no readable CCDDATA item, so there is no defect table.',
    'chip.no_blemish': 'CCDDATA has no defect table (BLEMISH).',
    'chip.layout': 'The layout of the archive is unusual ({detail}); it is not changed automatically.',
    'chip.too_large': 'The new data do not fit into the chip.',
    # defect table
    'table.short': 'Too short for a defect table.',
    'table.size_field': 'The size field says {said} bytes, the table has {size}.',
    'table.header': 'The three size fields of the table header do not agree.',
    'table.records': 'The records run past the end of the table.',
    'table.trailing': '{n} bytes left after the last record.',
    'table.roundtrip': 'The table cannot be rebuilt byte for byte; its layout is unknown.',
    'table.unknown_keys': 'Unknown keys: {keys}.',
    'table.version': 'The table version is not 1.2.',
    'table.fields': '{kind}: wrong fields in record {record}.',
    'table.value': '{kind}: value out of range in record {record}.',
    'table.pixel_edge': 'Pixel x {x} y {y} is closer than 4 pixels to the edge, or outside the sensor.',
    'table.line_range': '{kind} at {pos}: bad position or range {a}..{b}.',
    'table.cluster_mask': 'Cluster at x {x} y {y}: the mask does not match its size.',
    'table.cluster_bits': 'Cluster at x {x} y {y}: mask bits beyond the last pixel.',
    'table.cluster_count': 'Cluster at x {x} y {y}: {n} defect pixels, allowed 1..42.',
    'table.cluster_area': 'Cluster at x {x} y {y}: {w} x {h} is too large.',
    'table.cluster_edge': 'Cluster at x {x} y {y}: too close to the edge, or outside the sensor.',
    'table.record_bytes': 'Column, row and cluster records take {n} bytes, allowed {limit}.',
    'table.total_bytes': 'The table has {n} bytes, allowed {limit}.',
    'table.three_columns': 'Three or more adjacent bad columns at sensor x {x}: the table has no record for that.',
    'table.dng_size': 'The DNG is {w} x {h}, expected 5216 x 3472: the coordinates are unknown.',
    'table.uncovered': 'A factory record would no longer be covered: {kind} {record}.',
    'table.cannot_store': 'The defects cannot be stored in a table: {detail}',
    'table.duplicate': '{kind} {record} occurs twice.',
    # warnings (do not block a write)
    'warn.adjacent_rows': 'Rows {y} and {y1} are both bad: each is corrected from the other one.',
    'warn.no_change': 'The new table is the same as the one in the camera.',
    # package
    'package.changed_other': 'The new chip differs from the backup outside the defect table ({name}).',
    'package.mismatch': 'The new data could not be read back as written.',
    'package.base_mismatch': 'The draft was made for another backup.',
    # camera identity
    'camera.unsupported': 'Writing is not supported for {model} firmware {version}.',
    'camera.wrong': 'This is not the camera of this workspace: {detail}.',
    # workspace
    'ws.no_baseline': 'There is no checked backup of the calibration chip yet.',
    'ws.exists': 'A backup with this name exists already.',
    'ws.step_locked': 'Step {step} is not available yet: {reason}.',
    'ws.frames': 'At least {n} dark frames are needed.',
    # SD card
    'sd.not_removable': 'The volume is not a removable card.',
    'sd.filesystem': 'The card has the file system {fs}; the camera needs FAT.',
    'sd.partitions': 'The card has {n} partitions; it must have exactly one.',
    'sd.capacity': 'The card holds {gb} GB; the camera takes cards up to 32 GB.',
    'sd.system': 'This is a system or fixed disk.',
    'sd.readonly': 'The card is write-protected.',
    'sd.readback': 'The file {name} on the card is not what was written.',
    'sd.unexpected': 'Unexpected files on the card: {names}.',
    'sd.missing': 'The file {name} is not on the card.',
    'sd.eject': 'The card could not be ejected: {detail}',
    'sd.remount': 'The card could not be mounted again: {detail}',
    'sd.platform': 'This operation is not available on this system: {detail}',
    'sd.no_backup': 'The camera has not written EEPROM.BIN to the card.',
    'sd.confirm': 'The confirmation does not match.',
    'sd.not_backup_card': 'This is not a backup card made by this software (no matching command file). Nothing on it was changed.',
    'sd.not_write_card': 'This is not the write card. Nothing on it was changed.',
    'sd.undo': 'Making the card failed, and the command file could not be removed from it. Do NOT put this card into any camera: '
               'connect it again and prepare it once more, or format it on the computer. ({detail})',
    # USB
    'usb.no_pyusb': 'pyusb and libusb are needed for USB.',
    'usb.no_camera': 'No camera in PTP mode was found.',
    'usb.busy': 'Another program uses the camera ({detail}). On macOS close Photos and Image Capture.',
    'usb.refused': 'Operation {op} refused: only reading and writing the defect data (type 5/7) are allowed.',
    'usb.response': '{op} failed: {response}.',
    'usb.readback': 'The camera answered with other data than were written.',
    'usb.baseline': 'The defect data in the camera differ from the backup: make a new backup first.',
    'usb.uncertain': 'The new data were sent, but the camera did not confirm them ({detail}). It may still be writing its chip: leave it '
                     'switched on for at least 5 minutes, do not remove the battery. Then switch it off and on and read back to verify.',
    'usb.protocol': 'USB protocol error: {detail}',
    # DNG frames
    'dng.read': 'The file {name} could not be read as a DNG: {detail}',
    'dng.model': '{name}: the camera {model} is not supported.',
    'dng.size': '{name}: the picture is {w} x {h}, expected 5216 x 3472.',
    'dng.serial': 'The frames come from different cameras ({serials}).',
    # application
    'app.busy': 'Another operation is still running.',
    'app.internal': 'Internal error: {detail}',
    'app.no_workspace': 'No camera is open. Start with the backup.',
    'app.no_dialog': 'There is no file dialog in this mode; type the path instead.',
    'app.argument': 'Invalid input: {detail}',
    'app.factory_locked': 'Factory records are locked. Unlock them in the settings first.',
}


class MenderError(ValueError):
    """An error the user can understand.  code: key of MESSAGES; params: values for the text."""

    def __init__(self, code, **params):
        self.code, self.params = code, params
        super().__init__(text(code, params))

    def as_dict(self):
        return problem(self.code, **self.params)


def text(code, params):
    try:
        return MESSAGES[code].format(**params)
    except (KeyError, IndexError):
        return f'{code} {params}'


def problem(code, **params):
    """A check result: {'code', 'params', 'text'}."""
    return {'code': code, 'params': params, 'text': text(code, params)}
