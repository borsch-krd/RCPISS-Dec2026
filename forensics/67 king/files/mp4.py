"""Small ISO BMFF/AVC parser used by the builder and the public solver."""
import struct
CONTAINERS = {b'moov', b'trak', b'mdia', b'minf', b'stbl'}

def atoms(data):
    pos = 0
    while pos < len(data):
        if len(data) - pos < 8:
            raise ValueError('Truncated box header')
        size, kind = struct.unpack_from('>I4s', data, pos)
        if size < 8 or pos + size > len(data):
            raise ValueError(f'Invalid {kind!r} box at {pos}')
        yield (kind, data[pos + 8:pos + size])
        pos += size

def box(kind, payload):
    return struct.pack('>I4s', len(payload) + 8, kind) + payload

def ints(data):
    return list(struct.unpack('>' + str(len(data) // 4) + 'I', data))

def find(data, target):
    for kind, body in atoms(data):
        if kind == target:
            return body
        if kind in CONTAINERS:
            result = find(body, target)
            if result is not None:
                return result
    return None

def tracks(movie):
    moov = find(movie, b'moov')
    result = []
    for kind, body in atoms(moov):
        if kind != b'trak':
            continue
        handler = find(body, b'hdlr')[8:12]
        stsz = ints(find(body, b'stsz'))
        sizes = [stsz[1]] * stsz[2] if stsz[1] else stsz[3:]
        chunk_offsets = ints(find(body, b'stco'))[2:]
        mapping = ints(find(body, b'stsc'))[2:]
        mapping = [mapping[i:i + 3] for i in range(0, len(mapping), 3)]
        offsets = []
        index = 0
        for chunk, offset in enumerate(chunk_offsets, 1):
            row = max((r for r in mapping if r[0] <= chunk), key=lambda r: r[0])
            for _ in range(row[1]):
                offsets.append(offset)
                offset += sizes[index]
                index += 1
        assert len(offsets) == len(sizes)
        result.append(dict(kind=handler, body=body, sizes=sizes, offsets=offsets))
    return result

class Bits:

    def __init__(self, data):
        self.data = data
        self.pos = 0

    def read(self, n):
        if self.pos + n > len(self.data) * 8:
            raise ValueError('Truncated bitstream')
        value = 0
        for _ in range(n):
            value = value << 1 | self.data[self.pos // 8] >> 7 - self.pos % 8 & 1
            self.pos += 1
        return value

    def ue(self):
        zeros = 0
        while self.read(1) == 0:
            zeros += 1
            if zeros > 31:
                raise ValueError('Invalid Exp-Golomb integer')
        return (1 << zeros) - 1 + self.read(zeros)

def rbsp(data):
    return data.replace(b'\x00\x00\x03', b'\x00\x00')

def avc_parameters(moov):
    pos = moov.index(b'avcC')
    size = struct.unpack_from('>I', moov, pos - 4)[0]
    cfg = moov[pos + 4:pos - 4 + size]
    assert cfg[4] & 3 == 3
    n = struct.unpack_from('>H', cfg, 6)[0]
    sps = cfg[8:8 + n]
    bits = Bits(rbsp(sps[1:]))
    profile = bits.read(8)
    bits.read(16)
    bits.ue()
    if profile not in (66, 77):
        raise ValueError('This task uses baseline/main AVC')
    frame_bits = bits.ue() + 4
    poc_type = bits.ue()
    if poc_type != 0:
        raise ValueError('This stream must carry explicit POC')
    poc_bits = bits.ue() + 4
    return (frame_bits, poc_bits)

def presentation_numbers(track):
    durations = ints(find(track['body'], b'stts'))[2:]
    duration = []
    for i in range(0, len(durations), 2):
        duration.extend([durations[i + 1]] * durations[i])
    composition = ints(find(track['body'], b'ctts'))[2:]
    shifts = []
    for i in range(0, len(composition), 2):
        shifts.extend([composition[i + 1]] * composition[i])
    assert len(shifts) == len(duration) == len(track['sizes'])
    pts = []
    clock = 0
    for step, shift in zip(duration, shifts):
        pts.append(clock + shift)
        clock += step
    first = min(pts)
    quantum = min(duration)
    return [2 * ((v - first) // quantum) for v in pts]

def nals(sample):
    pos = 0
    while pos < len(sample):
        if pos + 4 > len(sample):
            raise ValueError('Incomplete AVC length')
        size = struct.unpack_from('>I', sample, pos)[0]
        if size < 1 or pos + 4 + size > len(sample):
            raise ValueError('Incomplete NAL unit')
        yield sample[pos + 4:pos + 4 + size]
        pos += 4 + size

def frame_number(sample, width):
    found = []
    for nal in nals(sample):
        if nal[0] & 31 not in (1, 5):
            continue
        b = Bits(rbsp(nal[1:]))
        first_mb, slice_type, pps = (b.ue(), b.ue(), b.ue())
        if first_mb != 0 or slice_type % 5 not in (0, 1, 2) or pps != 0:
            raise ValueError('Unsupported AVC slice')
        frame_width, poc_width = width
        b.read(frame_width)
        if nal[0] & 31 == 5:
            b.ue()
        found.append(b.read(poc_width))
    if len(found) != 1:
        raise ValueError('Expected exactly one progressive slice')
    return found[0]
