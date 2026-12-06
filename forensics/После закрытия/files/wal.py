from pathlib import Path
import struct, sqlite3, tempfile

def wal_checksum(data, state, order):
    if len(data) % 8:
        raise ValueError('Invalid checksum input')
    s0, s1 = state
    words = struct.unpack(order + str(len(data) // 4) + 'I', data)
    for i in range(0, len(words), 2):
        s0 = s0 + words[i] + s1 & 4294967295
        s1 = s1 + words[i + 1] + s0 & 4294967295
    return (s0, s1)

def key_snapshots(db, include_wal=True):
    image = bytearray(db.read_bytes())
    snapshots = []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'historical.sqlite'

        def read_keys(commit, frame):
            copy = image[:commit] if commit else bytearray(image)
            copy[18:20] = b'\x01\x01'
            path.write_bytes(copy)
            connection = sqlite3.connect(path.as_uri() + '?immutable=1', uri=True)
            assert connection.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
            rows = connection.execute('SELECT key_id,key_material FROM keyring').fetchall()
            connection.close()
            snapshots.append((frame, rows))
        read_keys(None, 0)
        if include_wal:
            wal = Path(str(db) + '-wal').read_bytes()
            magic, version, pagesize = struct.unpack('>III', wal[:12])
            if magic not in (931071618, 931071619) or version != 3007000:
                raise ValueError('Invalid WAL header')
            order = '<' if magic == 931071618 else '>'
            checksum = wal_checksum(wal[:24], (0, 0), order)
            assert checksum == struct.unpack('>II', wal[24:32])
            salt = wal[16:24]
            for frame, off in enumerate(range(32, len(wal), 24 + pagesize), 1):
                header = wal[off:off + 24]
                page = wal[off + 24:off + 24 + pagesize]
                if len(header) != 24 or len(page) != pagesize:
                    raise ValueError('Truncated WAL')
                if header[8:16] != salt:
                    raise ValueError('Wrong WAL salt')
                checksum = wal_checksum(header[:8] + page, checksum, order)
                if checksum != struct.unpack('>II', header[16:24]):
                    raise ValueError('WAL frame checksum failed')
                page_no, commit_pages = struct.unpack('>II', header[:8])
                end = page_no * pagesize
                if len(image) < end:
                    image.extend(bytes(end - len(image)))
                image[(page_no - 1) * pagesize:end] = page
                if commit_pages:
                    read_keys(commit_pages * pagesize, frame)
    return snapshots
