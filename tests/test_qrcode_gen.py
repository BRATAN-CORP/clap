"""the scan-to-play qr encoder is in-tree and zero-dependency, so its tests must
be too: structural verification plus frozen reference vectors generated once
from independent implementations (reedsolo for the ecc, the qr spec format
table for the format bits)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from clap_compiler.qrcode_gen import encode_matrix, qr_terminal, _reed_solomon, _mask_bit

# frozen from reedsolo.RSCodec(10) over the exact byte-mode encoding of "A"
RS_VECTOR_DATA = [64, 20, 16, 236, 17, 236, 17, 236, 17, 236, 17, 236, 17, 236, 17, 236]
RS_VECTOR_ECC10 = [107, 112, 244, 24, 163, 122, 17, 95, 52, 252]

# the spec's format information strings for ec level M, masks 0-7
FORMAT_TABLE_M = {
    0: 0b101010000010010, 1: 0b101000100100101, 2: 0b101111001111100, 3: 0b101101101001011,
    4: 0b100010111111001, 5: 0b100000011001110, 6: 0b100111110010111, 7: 0b100101010100000,
}


def _read_format(grid):
    bits = 0
    positions = []
    for i in range(6):
        positions.append((i, 8))
    positions.append((7, 8))
    positions.append((8, 8))
    positions.append((8, 7))
    for i in range(9, 15):
        positions.append((8, 14 - i))
    for i, (r, c) in enumerate(positions):
        bits |= grid[r][c] << i
    return bits


def test_reed_solomon_matches_frozen_reference():
    assert _reed_solomon(list(RS_VECTOR_DATA), 10) == RS_VECTOR_ECC10


def test_format_bits_match_spec_table_for_every_mask():
    # replicate the encoder's bch computation for each mask and compare with
    # the spec table — a single bit error here makes every qr unreadable
    for mask, expected in FORMAT_TABLE_M.items():
        data = mask  # level M contributes zero high bits
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        assert ((data << 10) | rem) ^ 0x5412 == expected, f"mask {mask}"


def test_function_patterns_are_exact():
    grid, size = encode_matrix("A")
    assert size == 21  # "A" fits version 1
    # finder pattern top-left: the 7x7 bullseye
    expected_finder = [
        [1, 1, 1, 1, 1, 1, 1],
        [1, 0, 0, 0, 0, 0, 1],
        [1, 0, 1, 1, 1, 0, 1],
        [1, 0, 1, 1, 1, 0, 1],
        [1, 0, 1, 1, 1, 0, 1],
        [1, 0, 0, 0, 0, 0, 1],
        [1, 1, 1, 1, 1, 1, 1],
    ]
    assert [row[:7] for row in grid[:7]] == expected_finder
    # timing patterns alternate starting with 1 at column/row 8
    assert all(grid[6][i] == ((i + 1) % 2) for i in range(8, size - 8))
    assert all(grid[i][6] == ((i + 1) % 2) for i in range(8, size - 8))
    # the dark module is always dark, row 4*ver+9 col 8
    assert grid[13][8] == 1


def test_format_bits_in_matrix_are_valid():
    grid, size = encode_matrix("http://192.168.1.42:8000/")
    bits = _read_format(grid)
    assert bits in FORMAT_TABLE_M.values(), f"format bits {bits:015b} not a valid level-M format string"


def test_data_roundtrip_through_zigzag():
    # the strongest decoder-free check there is: read the matrix back through
    # the inverse placement, unmask with the format-specified mask, and the
    # exact codewords must emerge — data first, then error correction that
    # recomputes to itself
    grid, size = encode_matrix("A")
    fmt = _read_format(grid)
    mask = {v: k for k, v in FORMAT_TABLE_M.items()}[fmt]

    func = [[False] * size for _ in range(size)]

    def mark(r0, c0, h, w):
        for r in range(r0, r0 + h):
            for c in range(c0, c0 + w):
                if 0 <= r < size and 0 <= c < size:
                    func[r][c] = True

    # function regions: finder+separator squares, timing lines, format row/col
    mark(-1, -1, 9, 9)
    mark(-1, size - 8, 9, 9)
    mark(size - 8, -1, 9, 9)
    mark(6, 0, 1, size)
    mark(0, 6, size, 1)
    mark(8, 0, 1, 9)
    mark(0, 8, 9, 1)
    mark(8, size - 8, 1, 8)
    mark(size - 7, 8, 7, 1)
    mark(size - 8, 8, 1, 1)  # the dark module is function, not data
    bits = []
    right = size - 1
    upward = True
    while right >= 1:
        if right == 6:
            right -= 1
        for vert in range(size):
            r = (size - 1 - vert) if upward else vert
            for c in (right, right - 1):
                if not func[r][c]:
                    b = grid[r][c]
                    if _mask_bit(mask, r, c):
                        b ^= 1
                    bits.append(b)
        upward = not upward
        right -= 2
    codewords = []
    for i in range(0, len(bits) - 7, 8):
        v = 0
        for b in bits[i:i + 8]:
            v = (v << 1) | b
        codewords.append(v)
    assert codewords[:16] == RS_VECTOR_DATA
    assert codewords[16:26] == RS_VECTOR_ECC10


def test_version_scales_with_payload():
    _, small = encode_matrix("A")
    _, big = encode_matrix("http://192.168.100.200:8000/index.html")
    assert big > small


def test_terminal_render_has_quiet_zone_and_half_height():
    art = qr_terminal("http://10.0.0.1:8000/", color=False)
    lines = art.split("\n")
    _, size = encode_matrix("http://10.0.0.1:8000/")
    # quiet zone 2 modules each side: width is size + 4, rows pair into half-blocks
    assert all(len(line) == size + 4 for line in lines)
    assert len(lines) == (size + 4 + 1) // 2


def test_payload_too_long_fails_loudly():
    try:
        encode_matrix("x" * 300)
    except ValueError:
        return
    raise AssertionError("a 300-byte payload must refuse rather than truncate")
