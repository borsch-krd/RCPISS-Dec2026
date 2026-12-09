"""Recover the fragmented camera recording using MP4 timing and AVC POC."""
from pathlib import Path
import argparse
import hashlib
import json
import math
import re
import struct
from mp4 import atoms, find, tracks, avc_parameters, presentation_numbers, frame_number

def recover(card, out):
    image = card.read_bytes()
    sector = struct.unpack_from('<H', image, 11)[0]
    cluster = sector * image[13]
    reserved = struct.unpack_from('<H', image, 14)[0]
    roots = struct.unpack_from('<H', image, 17)[0]
    fat_sectors = struct.unpack_from('<H', image, 22)[0]
    data_start = sector * (reserved + image[16]*fat_sectors + (roots*32+sector-1)//sector)
    if sector != 512 or not 512 <= cluster <= 32768:
        raise ValueError('Unsupported FAT geometry')
    candidates=[]
    for match in re.finditer(b'moov',image):
        pos=match.start()-4
        if pos<0:continue
        size=struct.unpack_from('>I',image,pos)[0]
        if not 100<size<2_000_000 or pos+size>len(image):continue
        chunk=image[pos:pos+size]
        try:
            parsed=tracks(chunk)
            video=next(t for t in parsed if t['kind']==b'vide')
            width=avc_parameters(find(chunk,b'moov'))
            expected=presentation_numbers(video)
        except (ValueError, StopIteration, IndexError, AssertionError,struct.error):
            continue
        candidates.append((chunk,video,width,expected))
    if len(candidates)!=1:
        raise ValueError(f'Expected one valid AVC index; got {len(candidates)}')
    moov,video,width,expected=candidates[0]
    if len(set(expected))!=len(expected):
        raise ValueError('POC wraps: this index needs additional reference analysis')
    by_poc={poc:i for i,poc in enumerate(expected)}
    differences=[b-a for a,b in zip(video['offsets'],video['offsets'][1:])]
    block=math.gcd(*differences)
    within=video['offsets'][0]%block
    sample_sizes=set(video['sizes'])
    if len(sample_sizes)!=1:
        raise ValueError('This recording uses fixed-size AVC samples')
    sample_size=sample_sizes.pop()
    located={}
    for base in range(data_start,len(image)-block+1,cluster):
        pos=base+within
        length=struct.unpack_from('>I',image,pos)[0]
        if not 1<=length<=sample_size-4:continue
        if image[pos+4]&31 not in (1,5,6,9):continue
        try:
            poc=frame_number(image[pos:pos+sample_size],width)
        except (ValueError,IndexError,struct.error):
            continue
        if poc not in by_poc:continue
        index=by_poc[poc]
        if index in located:
            raise ValueError(f'Ambiguous physical sample for decode index {index}')
        located[index]=base
    if len(located)!=len(expected):
        missing=sorted(set(range(len(expected)))-located.keys())
        raise ValueError(f'Missing decode-order samples: {missing}')
    output=bytearray(len(expected)*block)
    for index,base in located.items():
        output[index*block:(index+1)*block]=image[base:base+block]
    # Read the original mdat length from its own header. Physical location does
    # not give logical file offsets after fragmentation.
    logical=0
    while True:
        size,kind=struct.unpack_from('>I4s',output,logical)
        if size<8:raise ValueError('Invalid recording header')
        if kind==b'mdat':
            tail=logical+size
            break
        logical+=size
        if logical>block:raise ValueError('Missing mdat')
    if tail!=len(output):raise ValueError('Unexpected media extent')
    output.extend(moov)
    out.mkdir(parents=True,exist_ok=True)
    target=out/'MVI_0067.mp4';target.write_bytes(output)
    result=dict(frames=len(expected),block_bytes=block,avc_sample_bytes=sample_size,
                poc_bits=width[1],sha256=hashlib.sha256(output).hexdigest(),
                recovered_bytes=len(output),output=target.name)
    (out/'recovery.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('card',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    print(json.dumps(recover(args.card,args.output),indent=2))
