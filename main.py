#!/usr/bin/env python3
"""Entry for make.fun "Sum up 6 December's world news in one image".

Writes the bundled 1024x1024 front-page PNG to /output/entry.png
(or $MAKEFUN_OUTPUT_DIR). Before writing, the bundled bytes are fully
validated: PNG signature, complete chunk chain with per-chunk CRCs,
IHDR first (8-bit depth, colour type 2 or 6, exactly 1024x1024),
at least one non-empty IDAT chunk that decompresses to the expected
raw size, no PLTE chunk after any IDAT chunk, and IEND last with no
trailing bytes. Any failure exits 1 without writing anything.

Standard library only. argv[1] is an optional local-testing override
for the input PNG path; it is never used by the harness.
"""

import os
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLED = os.path.join(HERE, "entry.png")

MAX_BYTES = 1024 * 1024
EXPECTED_W, EXPECTED_H = 1024, 1024
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def fail(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def read_bundled(path):
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError as exc:
        fail(f"cannot read {path}: {exc}")
    if not data:
        fail("entry.png is empty")
    if len(data) > MAX_BYTES:
        fail(f"entry.png is {len(data)} bytes, over the 1 MiB limit")
    return data


def validate_png(data):
    if data[:8] != PNG_MAGIC:
        fail("bad PNG signature")

    offset = 8
    seen_ihdr = False
    seen_idat = False
    seen_plte_after_idat = False
    idat_payload = bytearray()
    width = height = bit_depth = color_type = None
    chunks = 0

    while True:
        if offset + 8 > len(data):
            fail("truncated chunk header")
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        ctype = data[offset + 4:offset + 8]
        try:
            name = ctype.decode("ascii")
        except UnicodeDecodeError:
            fail(f"non-ASCII chunk type at offset {offset}")
        if not name.isalpha() or not name.isascii():
            fail(f"invalid chunk type {name!r} at offset {offset}")
        body_start = offset + 8
        body_end = body_start + length
        crc_end = body_end + 4
        if crc_end > len(data):
            fail(f"truncated {name} chunk at offset {offset}")
        body = data[body_start:body_end]
        stored_crc = struct.unpack(">I", data[body_end:crc_end])[0]
        actual_crc = zlib.crc32(ctype + body) & 0xFFFFFFFF
        if stored_crc != actual_crc:
            fail(f"bad CRC in {name} chunk at offset {offset}")
        chunks += 1

        if chunks == 1 and name != "IHDR":
            fail("first chunk is not IHDR")
        if name == "IHDR":
            if seen_ihdr:
                fail("duplicate IHDR chunk")
            if length != 13:
                fail(f"IHDR length is {length}, expected 13")
            seen_ihdr = True
            width, height, bit_depth, color_type = struct.unpack(
                ">IIBB", body[:10])
            if (width, height) != (EXPECTED_W, EXPECTED_H):
                fail(f"image is {width}x{height}, expected "
                     f"{EXPECTED_W}x{EXPECTED_H}")
            if bit_depth != 8:
                fail(f"bit depth is {bit_depth}, expected 8")
            if color_type not in (2, 6):
                fail(f"colour type is {color_type}, expected 2 or 6")
        elif name == "PLTE":
            if seen_idat:
                fail(f"PLTE chunk at offset {offset} appears after IDAT")
        elif name == "IDAT":
            if not seen_ihdr:
                fail("IDAT appears before IHDR")
            if length == 0:
                fail("empty IDAT chunk")
            seen_idat = True
            idat_payload += body
        elif name == "IEND":
            if length != 0:
                fail("IEND chunk has a non-zero length")
            if crc_end != len(data):
                fail("trailing bytes after IEND")
            break

        offset = crc_end

    if not seen_ihdr:
        fail("missing IHDR chunk")
    if not seen_idat:
        fail("missing IDAT chunk")
    if not idat_payload:
        fail("IDAT payload is empty")

    channels = 3 if color_type == 2 else 4
    expected_raw = (1 + width * channels) * height
    try:
        decomp = zlib.decompressobj()
        raw = decomp.decompress(bytes(idat_payload))
        raw += decomp.flush()
    except zlib.error as exc:
        fail(f"IDAT payload does not decompress: {exc}")
    if decomp.unused_data:
        fail(f"trailing {len(decomp.unused_data)} bytes after zlib stream")
    if len(raw) != expected_raw:
        fail(f"decompressed IDAT is {len(raw)} bytes, "
             f"expected {expected_raw}")

    return width, height


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else BUNDLED
    data = read_bundled(src)
    width, height = validate_png(data)

    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    out_path = os.path.join(out_dir, "entry.png")
    os.makedirs(out_dir, exist_ok=True)
    with open(out_path, "wb") as fh:
        fh.write(data)

    # Verify the read-back matches the validated bytes exactly.
    with open(out_path, "rb") as fh:
        written = fh.read()
    if written != data:
        fail("read-back of written entry.png does not match")

    print(f"wrote {out_path} ({len(data)} bytes, {width}x{height} PNG)")


if __name__ == "__main__":
    main()
