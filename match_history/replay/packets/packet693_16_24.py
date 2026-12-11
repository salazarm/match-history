"""Vector framing for 16.24 hero replication packets."""

PACKET_ID = 693

REPLICATION_2624 = (
    "ad9d9585edddd5c58dbdb5a5cdfdf5e5ae9e9686eeded6c68ebeb6a6cefef6e6"
    "2d1d15056d5d55450d3d35254d7d75652e1e16066e5e56460e3e36264e7e7666"
    "91819989d1c1d9c9b1a1b9a9f1e1f9e992829a8ad2c2dacab2a2baaaf2e2faea"
    "1101190951415949312139297161796912021a0a52425a4a32223a2a72627a6aa"
    "f9f9787efdfd7c78fbfb7a7cffff7e790809888d0c0d8c8b0a0b8a8f0e0f8e8"
    "2f1f17076f5f57470f3f37274f7f776710001808504058483020382870607868"
    "93839b8bd3c3dbcbb3a3bbabf3e3fbeb94849c8cd4c4dcccb4a4bcacf4e4fcec"
    "13031b0b53435b4b33233b2b73637b6b14041c0c54445c4c34243c2c74647c6c"
)

BYTE_MAP = bytes.fromhex(REPLICATION_2624)


def frame_candidates(payload, byte_map=BYTE_MAP):
    if not payload:
        return
    end = len(payload) - ((payload[0] & 0x30) != 0x10)
    decoded = payload[:end].translate(byte_map)
    for start in range(9, min(13, end)):
        size = end - start
        code = bytearray()
        remaining = size
        while remaining >= 128:
            code.append((remaining & 127) | 128)
            remaining >>= 7
        code.append(remaining)
        if decoded[start - len(code) : start] != code:
            continue
        body = decoded[start:]
        ordered = bytearray(size)
        ordered[: (size + 1) // 2] = body[::2]
        ordered[(size + 1) // 2 :] = body[1::2][::-1]
        yield ordered
