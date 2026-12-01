"""League's running counters round to float32 after every added event."""

import struct


def add_counter(counter, amount):
    return struct.unpack("<f", struct.pack("<f", counter + amount))[0]
