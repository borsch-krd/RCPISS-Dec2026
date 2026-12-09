from pathlib import Path, PureWindowsPath
from collections import defaultdict
import struct, subprocess, os, sys, re, json, hashlib, base64, zipfile, io, xml.etree.ElementTree as ET
from Crypto.Cipher import AES
from pypdf import PdfReader
from wal import key_snapshots

def run(tool, *args):
    converted = []
    for arg in args:
        if isinstance(arg, Path):
            p = arg.resolve().as_posix()
            arg = '/mnt/' + p[0].lower() + p[2:] if os.name == 'nt' else p
        converted.append(str(arg))
    prefix = ['wsl', '-d', 'Ubuntu', '--exec'] if os.name == 'nt' else []
    r = subprocess.run(prefix + [tool] + converted, capture_output=True, timeout=60)
    if r.returncode:
        raise RuntimeError(r.stderr.decode(errors='replace'))
    return r.stdout

def extract_disk(image, out):
    out.mkdir(parents=True, exist_ok=True)
    with image.open('rb') as f:
        mbr = f.read(512)
    assert mbr[510:512] == b'U\xaa'
    partitions = [struct.unpack_from('<B3sB3sII', mbr, 446 + i * 16) for i in range(4)]
    offset = next((v[4] for v in partitions if v[2] in (4, 6, 14)))
    listing = run('fls', '-r', '-p', '-o', offset, image).decode()
    (out / 'fls.txt').write_text(listing, encoding='utf-8')
    entries = []
    for line in listing.splitlines():
        if ':\t' not in line:
            continue
        prefix, path = line.split(':\t', 1)
        inode = prefix.split()[-1]
        entries.append((path, '*' in prefix, inode))
    files = {}
    names = {'CLIENT/CLIENT.DB': 'client.sqlite', 'CLIENT/CLIENT.DB-WAL': 'client.sqlite-wal', 'CLIENT/CLIENT.LOG': 'client.log', 'CLIENT/LAUNCH.ENV': 'launch.env', 'CLIENT/CAPSULE.TXT': 'capsule.txt'}
    for original, filename in names.items():
        entry = next((e for e in entries if e[0].upper() == original and (not e[1])))
        data = run('icat', '-o', offset, image, entry[2])
        dest = out / filename
        dest.write_bytes(data)
        files[filename] = dest
    expected = PureWindowsPath(re.search('SSLKEYLOGFILE=(.+)', files['launch.env'].read_text()).group(1).strip()).name
    entry = next((e for e in entries if e[1] and PureWindowsPath(e[0]).name.upper()[1:] == expected.upper()[1:]))
    keylog = run('icat', '-r', '-o', offset, image, entry[2])
    (out / 'session.keys').write_bytes(keylog)
    if b'CLIENT_TRAFFIC_SECRET_0 ' not in keylog:
        raise ValueError('Deleted key log incomplete')
    return {'offset': offset, 'deleted_keylog_inode': entry[2], 'keylog_bytes': len(keylog)}

def decode_h2(capture, keylog, out):
    keypath = keylog.resolve().as_posix()
    keypath = '/mnt/' + keypath[0].lower() + keypath[2:] if os.name == 'nt' else keypath
    xml = run('tshark', '-r', capture, '-d', 'tcp.port==18443,tls', '-o', 'tls.keylog_file:' + keypath, '-Y', 'http2', '-T', 'pdml')
    root = ET.fromstring(xml)
    streams = defaultdict(lambda: {'request': bytearray(), 'response': bytearray(), 'paths': []})

    def get(node, name):
        element = node.find('.//field[@name="' + name + '"]')
        return element

    def shown(node, name):
        v = get(node, name)
        return None if v is None else v.get('show')
    for packet in root.findall('packet'):
        src = shown(packet, 'ip.src')
        for proto in packet.findall('proto[@name="http2"]'):
            for frame in proto.findall('field[@name="http2.stream"]'):
                sid = int(shown(frame, 'http2.streamid') or '0')
                if not sid:
                    continue
                record = streams[sid]
                kind = int(shown(frame, 'http2.type'))
                method = shown(frame, 'http2.headers.method')
                path = shown(frame, 'http2.headers.path')
                status = shown(frame, 'http2.headers.status')
                if method:
                    record['method'] = method
                    record['client'] = src
                if path:
                    record['path'] = path
                if status:
                    record['status'] = int(status)
                if kind == 0:
                    direction = 'request' if src == record.get('client') else 'response'
                    whole = get(frame, 'http2.body.reassembled.data')
                    part = get(frame, 'http2.data.data')
                    if whole is not None:
                        record[direction] = bytearray.fromhex(whole.get('value'))
                    elif part is not None:
                        record[direction].extend(bytes.fromhex(part.get('value')))
    if not streams:
        raise ValueError('No decrypted HTTP2 streams')
    (out / 'http2.pdml').write_bytes(xml)
    return streams

def choose(streams):
    feed = next((s for s in streams.values() if s.get('method') == 'GET' and s.get('path', '').startswith('/v2/events?ticket=047')))
    events = [json.loads(line) for line in bytes(feed['response']).splitlines() if line.strip()]
    if len({e['seq'] for e in events}) != len(events):
        raise ValueError('Duplicate event sequence')
    terminal = {}
    for e in sorted(events, key=lambda e: e['seq']):
        terminal[e['operation_id']] = e
    accepted = [e for e in terminal.values() if e.get('ticket') == '047' and e.get('state') == 'persisted']
    if len(accepted) != 1:
        raise ValueError('Ambiguous persisted revision')
    event = accepted[0]
    for sid, s in streams.items():
        if s.get('method') != 'POST' or not s.get('path', '').startswith('/v2/tickets/047/'):
            continue
        queue = json.loads(s['response'])
        if queue['operation_id'] != event['operation_id']:
            continue
        raw = bytes(s['request'])
        if hashlib.sha256(raw).hexdigest() != event['capsule_sha256']:
            raise ValueError('Capsule digest mismatch')
        capsule = json.loads(raw)
        if capsule['object_id'] != event['object_id'] or capsule['revision'] != event['revision']:
            raise ValueError('Event/capsule mismatch')
        return (sid, event, capsule, raw, events)
    raise ValueError('Persisted operation absent from request streams')

def solve(folder, out):
    out.mkdir(parents=True, exist_ok=True)
    extracted = out / 'disk'
    disk = extract_disk(folder / 'desk.img', extracted)
    streams = decode_h2(folder / 'uplink.pcapng', extracted / 'session.keys', out)
    sid, event, capsule, raw, events = choose(streams)
    keys = key_snapshots(extracted / 'client.sqlite')
    candidates = {key: frame for frame, rows in keys for keyid, key in rows if keyid == capsule['key_id']}
    if not candidates:
        raise ValueError('Committed historical key not found')
    for key, frame in candidates.items():
        c = AES.new(key, AES.MODE_GCM, nonce=base64.b64decode(capsule['nonce']))
        c.update(f"{capsule['object_id']}/{capsule['revision']}".encode())
        plaintext = c.decrypt_and_verify(base64.b64decode(capsule['payload']), base64.b64decode(capsule['tag']))
        keyframe = frame
    with zipfile.ZipFile(io.BytesIO(plaintext)) as z:
        if z.testzip() is not None:
            raise ValueError('ZIP checksum error')
        pdf = z.read('receipt.pdf')
    content = '\n'.join((p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages))
    operator = re.search('Оператор\\s+([A-Za-z0-9]+)', content).group(1).lower()
    digest = hashlib.sha256(pdf).hexdigest()
    flag = f'RCPISS{{047_{operator}_{digest[:12]}}}'
    (out / 'receipt.pdf').write_bytes(pdf)
    (out / 'capsule.json').write_bytes(raw)
    (out / 'receipt.txt').write_text(content, encoding='utf-8')
    metrics = {**disk, 'flag': flag, 'request_stream': sid, 'persisted_event': event, 'queued_status': streams[sid]['status'], 'all_events': events, 'wal_commits': [f for f, _ in keys], 'key_commit': keyframe, 'pdf_sha256': digest}
    (out / 'analysis.json').write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding='utf-8')
    return metrics
if __name__ == '__main__':
    r = solve(Path(sys.argv[1]), Path(sys.argv[2]))
    print(json.dumps(r, ensure_ascii=False, indent=2))
