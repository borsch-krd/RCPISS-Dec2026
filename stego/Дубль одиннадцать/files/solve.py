from pathlib import Path
from collections import defaultdict
import wave, configparser, binascii, json, sys
import numpy as np
from PIL import Image
import zxingcpp

def restore_finders(matrix):
    result = matrix.copy()
    size = len(matrix)
    for y, x in [(0, 0), (0, size - 8), (size - 8, 0)]:
        result[y:y + 8, x:x + 8] = 0
    for y, x in [(0, 0), (0, size - 7), (size - 7, 0)]:
        for j in range(7):
            for i in range(7):
                result[y + j, x + i] = int(i in (0, 6) or j in (0, 6) or (2 <= i <= 4 and 2 <= j <= 4))
    return result

def solve(folder, out):
    p = configparser.ConfigParser()
    p.read(folder / 'monitor.ini', encoding='utf-8')
    n = p.getint('engine', 'block')
    origin = p.getint('engine', 'origin')
    size = p.getint('record', 'width')
    bins = p.getint('bank', 'first') + p.getint('bank', 'step') * np.arange(p.getint('bank', 'lanes'))
    pilots = np.array([int(v) for v in p.get('bank', 'reference').split(',')])
    with wave.open(str(folder / 'atelier-take.wav'), 'rb') as w:
        assert w.getnchannels() == 2 and w.getsampwidth() == 2
        audio = np.frombuffer(w.readframes(w.getnframes()), dtype='<i2').reshape(-1, 2).astype(float)
    records = defaultdict(list)
    valid = 0
    bad = 0
    fitted = []
    for off in range(origin, len(audio) - n + 1, n):
        spectrum = np.fft.rfft(audio[off:off + n], axis=0)
        phase = np.angle(spectrum[:, 1] * np.conj(spectrum[:, 0]))
        slope, intercept = np.polyfit(pilots, np.unwrap(phase[pilots]), 1)
        corrected = np.angle(np.exp(1j * (phase[bins] - (slope * bins + intercept))))
        bits = (corrected > 0).astype(np.uint8)
        raw = (int(''.join(map(str, bits[:47])), 2) << 1).to_bytes(6, 'big')
        expected = int(''.join(map(str, bits[47:])), 2)
        if binascii.crc_hqx(raw, 65535) != expected:
            bad += 1
            continue
        gray = int(''.join(map(str, bits[:6])), 2)
        row = gray
        while gray:
            gray >>= 1
            row ^= gray
        if row >= size:
            bad += 1
            continue
        records[row].append(bits[6:47])
        valid += 1
        fitted.append([off // n, float(slope)])
    if len(records) != size:
        raise ValueError(f'Missing rows: {sorted(set(range(size)) - records.keys())}')
    matrix = np.stack([(np.mean(records[i], axis=0) >= 0.5).astype(np.uint8) for i in range(size)])
    restored = restore_finders(matrix)
    out.mkdir(parents=True, exist_ok=True)
    for name, data in [('phase-grid', matrix), ('restored', restored)]:
        image = Image.fromarray(np.pad((1 - data) * 255, 4, constant_values=255).astype(np.uint8)).resize(((size + 8) * 12, (size + 8) * 12), Image.Resampling.NEAREST)
        image.save(out / (name + '.png'))
    flag = zxingcpp.read_barcode(Image.open(out / 'restored.png'))
    if flag is None:
        raise ValueError('Restored matrix is not decodable')
    metrics = {'flag': flag.text, 'valid_records': valid, 'discarded_records': bad, 'rows': len(records), 'copies_per_row': {str(k): len(v) for k, v in records.items()}, 'phase_model': fitted}
    (out / 'analysis.json').write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding='utf-8')
    np.save(out / 'recovered-grid.npy', matrix)
    return metrics
if __name__ == '__main__':
    r = solve(Path(sys.argv[1]), Path(sys.argv[2]))
    print(json.dumps({k: v for k, v in r.items() if k not in ('phase_model', 'copies_per_row')}, ensure_ascii=False, indent=2))
