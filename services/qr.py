"""Pure-Python ISO/IEC 18004 QR Code SVG generator (Byte mode, Level M) with zero dependencies."""

# GF(256) with primitive polynomial 0x11D
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gf_mul(a, b):
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _rs_generator_poly(degree):
    poly = [1]
    for i in range(degree):
        nxt = [0] * (len(poly) + 1)
        factor = _EXP[i]
        for j, coef in enumerate(poly):
            nxt[j] ^= coef
            nxt[j + 1] ^= _gf_mul(coef, factor)
        poly = nxt
    return poly


def _rs_encode(data_bytes, ec_count):
    gen = _rs_generator_poly(ec_count)
    buf = list(data_bytes) + [0] * ec_count
    for i in range(len(data_bytes)):
        lead = buf[i]
        if lead != 0:
            for j in range(1, len(gen)):
                buf[i + j] ^= _gf_mul(gen[j], lead)
    return buf[len(data_bytes):]


# Level M capacities & block structure for Versions 1..10:
# (max_byte_capacity, total_data_cw, ec_cw_per_block, g1_blocks, g1_data_cw, g2_blocks, g2_data_cw)
_VERSION_SPEC_M = {
    1: (14, 16, 10, 1, 16, 0, 0),
    2: (26, 28, 16, 1, 28, 0, 0),
    3: (42, 44, 26, 1, 44, 0, 0),
    4: (62, 64, 18, 2, 32, 0, 0),
    5: (84, 86, 24, 2, 43, 0, 0),
    6: (106, 108, 16, 4, 27, 0, 0),
    7: (122, 124, 18, 4, 31, 0, 0),
    8: (152, 154, 22, 2, 38, 2, 39),
    9: (180, 182, 22, 3, 36, 2, 37),
    10: (213, 216, 26, 4, 43, 1, 44),
}

_ALIGNMENT_POSITIONS = {
    1: [],
    2: [6, 18],
    3: [6, 22],
    4: [6, 26],
    5: [6, 30],
    6: [6, 34],
    7: [6, 22, 38],
    8: [6, 24, 42],
    9: [6, 26, 46],
    10: [6, 28, 50],
}

# Precomputed 15-bit format strings for Level M (00) + mask 0..7
_FORMAT_STRINGS_M = [
    0x5412, 0x5125, 0x5E7C, 0x5B4B, 0x45F9, 0x40CE, 0x4F97, 0x4AA0,
]

# Precomputed 18-bit version strings for Versions 7..10
_VERSION_STRINGS = {
    7: 0x07C94,
    8: 0x085BC,
    9: 0x09A99,
    10: 0x0A4D3,
}


def _select_version(byte_len):
    for ver in range(1, 11):
        if byte_len <= _VERSION_SPEC_M[ver][0]:
            return ver
    raise ValueError('Payload too long for QR Version 1-10.')


def _encode_codewords(payload_bytes, version):
    _, total_data, ec_per_block, g1_b, g1_d, g2_b, g2_d = _VERSION_SPEC_M[version]
    cc_bits = 8 if version <= 9 else 16

    bits = []

    def push(val, width):
        for shift in range(width - 1, -1, -1):
            bits.append((val >> shift) & 1)

    push(0b0100, 4)  # Byte mode indicator
    push(len(payload_bytes), cc_bits)
    for b in payload_bytes:
        push(b, 8)

    # Terminator up to 4 bits
    remaining = total_data * 8 - len(bits)
    push(0, min(4, remaining))
    while len(bits) % 8 != 0:
        bits.append(0)

    data_cw = []
    for i in range(0, len(bits), 8):
        byte_val = 0
        for j in range(8):
            byte_val = (byte_val << 1) | bits[i + j]
        data_cw.append(byte_val)

    pad_bytes = (0xEC, 0x11)
    pad_idx = 0
    while len(data_cw) < total_data:
        data_cw.append(pad_bytes[pad_idx % 2])
        pad_idx += 1

    # Split into blocks and compute Reed-Solomon EC
    data_blocks = []
    ec_blocks = []
    offset = 0
    for _ in range(g1_b):
        blk = data_cw[offset:offset + g1_d]
        offset += g1_d
        data_blocks.append(blk)
        ec_blocks.append(_rs_encode(blk, ec_per_block))
    for _ in range(g2_b):
        blk = data_cw[offset:offset + g2_d]
        offset += g2_d
        data_blocks.append(blk)
        ec_blocks.append(_rs_encode(blk, ec_per_block))

    interleaved = []
    max_data_len = max(len(b) for b in data_blocks)
    for i in range(max_data_len):
        for blk in data_blocks:
            if i < len(blk):
                interleaved.append(blk[i])
    for i in range(ec_per_block):
        for ec in ec_blocks:
            interleaved.append(ec[i])

    out_bits = []
    for cw in interleaved:
        for shift in range(7, -1, -1):
            out_bits.append((cw >> shift) & 1)
    return out_bits


def _create_base_matrix(version):
    size = version * 4 + 17
    matrix = [[None] * size for _ in range(size)]
    reserved = [[False] * size for _ in range(size)]

    def set_mod(r, c, val):
        matrix[r][c] = 1 if val else 0
        reserved[r][c] = True

    def place_finder(top, left):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if 0 <= r < size and 0 <= c < size:
                    in_outer = 0 <= dr <= 6 and 0 <= dc <= 6
                    is_border = dr in (0, 6) or dc in (0, 6)
                    is_inner = 2 <= dr <= 4 and 2 <= dc <= 4
                    set_mod(r, c, in_outer and (is_border or is_inner))

    place_finder(0, 0)
    place_finder(0, size - 7)
    place_finder(size - 7, 0)

    # Timing patterns
    for i in range(8, size - 8):
        val = (i % 2 == 0)
        set_mod(6, i, val)
        set_mod(i, 6, val)

    # Alignment patterns
    pos = _ALIGNMENT_POSITIONS[version]
    for r_center in pos:
        for c_center in pos:
            if (r_center <= 8 and c_center <= 8) or (r_center <= 8 and c_center >= size - 9) or (r_center >= size - 9 and c_center <= 8):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    val = max(abs(dr), abs(dc)) != 1
                    set_mod(r_center + dr, c_center + dc, val)

    # Dark module
    set_mod(size - 8, 8, True)

    # Reserve format info strips
    for i in range(9):
        if i != 6:
            reserved[8][i] = True
            reserved[i][8] = True
    for i in range(size - 8, size):
        reserved[8][i] = True
    for i in range(size - 7, size):
        reserved[i][8] = True

    # Version info for v >= 7
    if version >= 7:
        ver_bits = _VERSION_STRINGS[version]
        for i in range(18):
            bit = (ver_bits >> i) & 1
            r = i // 3
            c = size - 11 + (i % 3)
            set_mod(r, c, bit)
            set_mod(c, r, bit)

    return matrix, reserved


def _apply_data_and_mask(base_matrix, reserved, data_bits, mask_id):
    size = len(base_matrix)
    mat = [row[:] for row in base_matrix]

    def mask_fn(r, c):
        if mask_id == 0:
            return (r + c) % 2 == 0
        if mask_id == 1:
            return r % 2 == 0
        if mask_id == 2:
            return c % 3 == 0
        if mask_id == 3:
            return (r + c) % 3 == 0
        if mask_id == 4:
            return ((r // 2) + (c // 3)) % 2 == 0
        if mask_id == 5:
            return ((r * c) % 2) + ((r * c) % 3) == 0
        if mask_id == 6:
            return (((r * c) % 2) + ((r * c) % 3)) % 2 == 0
        return (((r + c) % 2) + ((r * c) % 3)) % 2 == 0

    bit_idx = 0
    upward = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        row_range = range(size - 1, -1, -1) if upward else range(size)
        for r in row_range:
            for dc in (0, -1):
                c = col + dc
                if not reserved[r][c]:
                    bit = data_bits[bit_idx] if bit_idx < len(data_bits) else 0
                    bit_idx += 1
                    mat[r][c] = bit ^ (1 if mask_fn(r, c) else 0)
        upward = not upward
        col -= 2

    # Write format info bits (MSB first = bit 14 down to bit 0)
    fmt = _FORMAT_STRINGS_M[mask_id]
    # Top-left horizontal & vertical
    h_coords = [0, 1, 2, 3, 4, 5, 7, 8]
    for i, c in enumerate(h_coords):
        mat[8][c] = (fmt >> (14 - i)) & 1
    v_coords = [7, 5, 4, 3, 2, 1, 0]
    for i, r in enumerate(v_coords):
        mat[r][8] = (fmt >> (6 - i)) & 1

    # Bottom-left vertical (bits 14..8) & top-right horizontal (bits 7..0)
    for i in range(7):
        mat[size - 1 - i][8] = (fmt >> (14 - i)) & 1
    for i in range(8):
        mat[8][size - 8 + i] = (fmt >> (7 - i)) & 1

    return mat


def _penalty_score(mat):
    size = len(mat)
    score = 0

    # Rule 1: 5+ consecutive same color in row/col
    for line in mat + [[mat[r][c] for r in range(size)] for c in range(size)]:
        run = 1
        for i in range(1, size):
            if line[i] == line[i - 1]:
                run += 1
                if run == 5:
                    score += 3
                elif run > 5:
                    score += 1
            else:
                run = 1

    # Rule 2: 2x2 blocks
    for r in range(size - 1):
        for c in range(size - 1):
            v = mat[r][c]
            if v == mat[r][c + 1] == mat[r + 1][c] == mat[r + 1][c + 1]:
                score += 3

    # Rule 4: dark module ratio
    dark = sum(sum(row) for row in mat)
    total = size * size
    pct = (dark * 100) // total
    score += min(abs(pct - 50) // 5, 10) * 10
    return score


def generate_qr_matrix(text):
    """Return a 2D matrix of 0/1 modules for the given UTF-8 text."""
    payload = text.encode('utf-8')
    version = _select_version(len(payload))
    data_bits = _encode_codewords(payload, version)
    base, reserved = _create_base_matrix(version)

    best_mat = None
    best_score = None
    for mask_id in range(8):
        candidate = _apply_data_and_mask(base, reserved, data_bits, mask_id)
        score = _penalty_score(candidate)
        if best_score is None or score < best_score:
            best_score = score
            best_mat = candidate
    return best_mat


def generate_qr_svg(text, box_size=5, border=3):
    """Render a crisp inline SVG string encoding `text` as a scannable QR code."""
    mat = generate_qr_matrix(text)
    size = len(mat)
    dim = (size + 2 * border) * box_size
    rects = []
    for r, row in enumerate(mat):
        for c, val in enumerate(row):
            if val:
                x = (c + border) * box_size
                y = (r + border) * box_size
                rects.append(f'<rect x="{x}" y="{y}" width="{box_size}" height="{box_size}"/>')
    paths = ''.join(rects)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {dim} {dim}" '
        f'width="{dim}" height="{dim}" role="img" aria-label="UPI Payment QR Code">'
        f'<rect width="100%" height="100%" fill="#ffffff"/>'
        f'<g fill="#111111">{paths}</g>'
        f'</svg>'
    )
