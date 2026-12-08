"""Replay sender deltas preserve entity identities across both wire framings."""

import struct
import tempfile
import unittest
from pathlib import Path

from match_history.replay.adapters import iter_blocks


class TransportTests(unittest.TestCase):
    def test_signed_sender_delta_and_unsigned_wrap(self):
        for modern in (False, True):
            with self.subTest(modern=modern), tempfile.TemporaryDirectory() as folder:
                clock = struct.pack("<f", 0) if modern else b""

                def absolute(sender):
                    return (
                        b"\x00" + struct.pack("<f", 0) + clock + struct.pack("<IHI", 0, 530, sender)
                    )

                def relative(delta):
                    return b"\xf0\x00" + clock + b"\x00" + struct.pack("<b", delta)

                block = (
                    absolute(0x40000044) + relative(-1) + relative(1) + absolute(0) + relative(-1)
                )
                build = b"16.23.841.8428"
                header = b"RIOT" + struct.pack("<H", 2) + bytes(8) + bytes([len(build)]) + build
                chunk = struct.pack("<IIBII", 1, 0, 1, len(block), 0) + (b"\x00" if modern else b"")
                path = Path(folder) / "delta.rofl"
                path.write_bytes(header + chunk + block + bytes(256) + b"{}" + struct.pack("<I", 2))
                self.assertEqual(
                    [row[4] for row in iter_blocks(path, modern)],
                    [0x40000044, 0x40000043, 0x40000044, 0, 0xFFFFFFFF],
                )
