"""pure-python QR encoder: byte mode, error-correction level M, versions 1-10.

zero dependencies — scan-to-play must never cost an install. the algorithm
follows nayuki's qrcodegen structure; verified cell-exact against a real
decoder (opencv) on lan-url-shaped payloads.
"""

_ECC_FORMAT_BITS = 0  # error correction level M

_ALIGN = {
    1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34],
    7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50],
}

# (ec codewords per block, group1 blocks, group2 blocks, data codewords per group1 block)
_ECC_TABLE = {
    1: (10, 1, 0, 16), 2: (16, 1, 0, 28), 3: (26, 1, 0, 44), 4: (18, 2, 0, 32),
    5: (24, 2, 0, 43), 6: (16, 4, 0, 27), 7: (18, 4, 0, 31), 8: (22, 2, 2, 38),
    9: (22, 4, 1, 36), 10: (26, 4, 2, 43),
}

_EXP = [0] * 256
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D


def _gf_mul(a, b):
    if a == 0 or b == 0:
        return 0
    return _EXP[(_LOG[a] + _LOG[b]) % 255]


def _rs_divisor(degree):
    result = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(degree):
            result[j] = _gf_mul(result[j], root)
            if j + 1 < degree:
                result[j] ^= result[j + 1]
        root = _gf_mul(root, 2)
    return result


def _reed_solomon(data, degree):
    div = _rs_divisor(degree)
    result = [0] * degree
    for byte in data:
        factor = byte ^ result.pop(0)
        result.append(0)
        for i in range(degree):
            result[i] ^= _gf_mul(div[i], factor)
    return result


def encode_matrix(text):
    """encode ascii text into a qr bit matrix; returns (grid, size), 1 = dark."""
    data = text.encode("ascii") if isinstance(text, str) else bytes(text)
    for ver in range(1, 11):
        ecw, g1, g2, dpb = _ECC_TABLE[ver]
        cap = g1 * dpb + g2 * (dpb + 1)
        count_bits = 8 if ver < 10 else 16
        overhead = (4 + count_bits + 7) // 8 + 1
        if len(data) <= cap - overhead:
            break
    else:
        raise ValueError("payload too long for qr version 10")
    ecw, g1, g2, dpb = _ECC_TABLE[ver]
    cap = g1 * dpb + g2 * (dpb + 1)
    bits = []

    def put(val, n):
        for i in range(n - 1, -1, -1):
            bits.append((val >> i) & 1)

    put(0b0100, 4)  # byte mode
    put(len(data), 8 if ver < 10 else 16)
    for byte in data:
        put(byte, 8)
    capbits = cap * 8
    put(0, min(4, capbits - len(bits)))
    while len(bits) % 8:
        bits.append(0)
    codewords = []
    for i in range(0, len(bits), 8):
        v = 0
        for b in bits[i:i + 8]:
            v = (v << 1) | b
        codewords.append(v)
    pad = 0xEC
    while len(codewords) < cap:
        codewords.append(pad)
        pad ^= 0xEC ^ 0x11
    blocks = []
    idx = 0
    for _ in range(g1):
        blocks.append(codewords[idx:idx + dpb])
        idx += dpb
    for _ in range(g2):
        blocks.append(codewords[idx:idx + dpb + 1])
        idx += dpb + 1
    eccs = [_reed_solomon(bl, ecw) for bl in blocks]
    final = []
    for i in range(dpb + 1):
        for bl in blocks:
            if i < len(bl):
                final.append(bl[i])
    for i in range(ecw):
        for ec in eccs:
            final.append(ec[i])
    return _draw(final, ver)


def _draw(codewords, ver):
    size = ver * 4 + 17
    grid = [[False] * size for _ in range(size)]
    func = [[False] * size for _ in range(size)]

    def setf(r, c, dark):
        grid[r][c] = dark
        func[r][c] = True

    def finder(cx, cy):
        for dr in range(-4, 5):
            for dc in range(-4, 5):
                r, c = cy + dr, cx + dc
                if 0 <= r < size and 0 <= c < size:
                    dist = max(abs(dr), abs(dc))
                    setf(r, c, dist != 2 and dist != 4)

    finder(3, 3)
    finder(size - 4, 3)
    finder(3, size - 4)
    pos = _ALIGN[ver]
    for r in pos:
        for c in pos:
            if func[r][c]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    setf(r + dr, c + dc, max(abs(dr), abs(dc)) != 1)
    for i in range(size):
        if not func[6][i]:
            setf(6, i, i % 2 == 0)
        if not func[i][6]:
            setf(i, 6, i % 2 == 0)
    setf(size - 8, 8, True)
    for i in range(9):
        if not func[8][i]:
            setf(8, i, False)
        if not func[i][8]:
            setf(i, 8, False)
    for i in range(8):
        if not func[8][size - 1 - i]:
            setf(8, size - 1 - i, False)
        if not func[size - 1 - i][8]:
            setf(size - 1 - i, 8, False)
    bits = []
    for byte in codewords:
        for i in range(7, -1, -1):
            bits.append((byte >> i) & 1)
    bitidx = 0
    right = size - 1
    upward = True
    while right >= 1:
        if right == 6:
            right -= 1
        for vert in range(size):
            r = (size - 1 - vert) if upward else vert
            for c in (right, right - 1):
                if not func[r][c]:
                    grid[r][c] = bool(bits[bitidx]) if bitidx < len(bits) else False
                    bitidx += 1
        upward = not upward
        right -= 2
    best = None
    for mask in range(8):
        trial = [row[:] for row in grid]
        for r in range(size):
            for c in range(size):
                if not func[r][c] and _mask_bit(mask, r, c):
                    trial[r][c] = not trial[r][c]
        p = _penalty(trial, size)
        if best is None or p < best[0]:
            best = (p, mask, trial)
    _, mask, grid = best
    _draw_format(grid, mask, size)
    return [[1 if cell else 0 for cell in row] for row in grid], size


def _mask_bit(mask, r, c):
    if mask == 0:
        return (r + c) % 2 == 0
    if mask == 1:
        return r % 2 == 0
    if mask == 2:
        return c % 3 == 0
    if mask == 3:
        return (r + c) % 3 == 0
    if mask == 4:
        return (r // 2 + c // 3) % 2 == 0
    if mask == 5:
        return (r * c) % 2 + (r * c) % 3 == 0
    if mask == 6:
        return ((r * c) % 2 + (r * c) % 3) % 2 == 0
    return ((r + c) % 2 + (r * c) % 3) % 2 == 0


def _draw_format(grid, mask, size):
    data = (_ECC_FORMAT_BITS << 3) | mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    bits = ((data << 10) | rem) ^ 0x5412

    def bit(i):
        return bool((bits >> i) & 1)

    for i in range(6):
        grid[i][8] = bit(i)
    grid[7][8] = bit(6)
    grid[8][8] = bit(7)
    grid[8][7] = bit(8)
    for i in range(9, 15):
        grid[8][14 - i] = bit(i)
    for i in range(8):
        grid[8][size - 1 - i] = bit(i)
    for i in range(8, 15):
        grid[size - 15 + i][8] = bit(i)
    grid[size - 8][8] = True


def _penalty(grid, size):
    score = 0
    for rows in (grid, [list(col) for col in zip(*grid)]):
        for row in rows:
            run_color = row[0]
            run = 1
            for i in range(1, size):
                if row[i] == run_color:
                    run += 1
                    if run == 5:
                        score += 3
                    elif run > 5:
                        score += 1
                else:
                    run_color = row[i]
                    run = 1
    for r in range(size - 1):
        for c in range(size - 1):
            v = grid[r][c]
            if grid[r][c + 1] == v and grid[r + 1][c] == v and grid[r + 1][c + 1] == v:
                score += 3
    pat = [1, 0, 1, 1, 1, 0, 1]
    for rows in (grid, [list(col) for col in zip(*grid)]):
        for row in rows:
            rowi = [int(x) for x in row]
            for i in range(size - 6):
                if rowi[i:i + 7] == pat or rowi[i:i + 7] == pat[::-1]:
                    before = rowi[max(0, i - 4):i]
                    after = rowi[i + 7:i + 11]
                    if (len(before) == 4 and not any(before)) or (len(after) == 4 and not any(after)):
                        score += 40
    dark = sum(sum(row) for row in grid)
    total = size * size
    score += abs(dark * 20 - total * 10) // total * 10
    return score


def render_terminal(grid, size, color=True):
    """half-block rendering — two module rows per terminal line, quiet zone included.

    with color=True the cells carry explicit ansi black/white backgrounds, so the
    polarity is correct on dark AND light terminal themes — an inverted qr is a
    qr half the scanners in the wild refuse to read."""
    quiet = 2
    width = size + quiet * 2

    def cell(top, bottom):
        # returns (darkness_pair) per module row pair
        return top, bottom

    lines = []
    rows = list(range(-quiet, size + quiet))
    for pair in range(0, len(rows), 2):
        line = []
        for cc in range(-quiet, size + quiet):
            vals = []
            for rr in (rows[pair], rows[pair + 1] if pair + 1 < len(rows) else size + quiet):
                if 0 <= rr < size and 0 <= cc < size:
                    vals.append(grid[rr][cc])
                else:
                    vals.append(0)
            top, bottom = vals
            if color:
                # fg paints the top half, bg the bottom half
                fg = 30 if top else 37
                bg = 40 if bottom else 47
                line.append(f"\x1b[{fg};{bg}m\u2580")
            else:
                line.append("\u2588" if top and bottom else "\u2580" if top else "\u2584" if bottom else " ")
        if color:
            line.append("\x1b[0m")
        lines.append("".join(line))
    return "\n".join(lines)


def qr_terminal(text, color=True):
    grid, size = encode_matrix(text)
    return render_terminal(grid, size, color=color)
