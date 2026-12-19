"""Quick launch checks for formats that otherwise fail after opening an emulator."""

import struct


def switch_package(path):
    size = path.stat().st_size
    with path.open('rb') as stream:
        header = stream.read(16)
        if len(header) != 16:
            raise ValueError('This Switch package is incomplete. Replace it with a complete dump.')
        magic, count, strings, _ = struct.unpack('<4sIII', header)
        if magic != b'PFS0' or not 0 < count <= 4096:
            raise ValueError('This file is missing a valid Switch package header.')
        start = 16 + count * 24 + strings
        entries = stream.read(count * 24)
        if len(entries) != count * 24 or start > size:
            raise ValueError('This Switch package is incomplete. Replace it with a complete dump.')
        for offset, length, _, _ in struct.iter_unpack('<QQII', entries):
            if start + offset + length > size:
                raise ValueError('This Switch package is incomplete. Replace it with a complete dump.')


def check_3ds(stream):
    header = stream.read(512)
    if len(header) != 512:
        raise ValueError('The 3DS image is missing a complete executable header.')
    if header[0x100:0x104] == b'NCSD':
        offset = int.from_bytes(header[0x120:0x124], 'little') * (512 << header[0x18e])
        if not 512 <= offset <= 8 * 1024 * 1024:
            raise ValueError('The 3DS cartridge contains an invalid executable partition.')
        remaining = stream.read(offset + 512 - len(header))
        if len(remaining) != offset:
            raise ValueError('The 3DS executable partition is incomplete.')
        header = remaining[-512:]
    if header[0x100:0x104] != b'NCCH':
        raise ValueError('The 3DS image is missing a valid executable header.')
    if not header[0x18f] & 4:
        raise ValueError('This 3DS dump is encrypted. Azahar needs a decrypted dump from your 3DS.')


def validate_image(system, path):
    ext = path.suffix.lower()
    if system == 'switch' and ext == '.nsp':
        switch_package(path)
    elif system == 'n3ds' and ext in {'.3ds', '.cci', '.cxi'}:
        with path.open('rb') as stream:
            check_3ds(stream)
