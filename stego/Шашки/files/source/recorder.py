"""Render paired random optical screens on the side channel of a playable MP4."""
import argparse
import hashlib
import json
import os
import tempfile
import subprocess
from pathlib import Path

import numpy as np


RATE = 48_000
ROWS = 11
COLS = 15
STEP = 1344  # 28 ms
START = 1536  # 32 ms
HALF = RATE // 2
FREQUENCIES = 8400 - 120 * np.arange(ROWS)
BASE = Path(__file__).resolve().parent
HEX = "0123456789ABCDEF"
PUNCH = (
    "111101101101111","010110010010111","111001111100111","111001111001111",
    "101101111001001","111100111001111","111100111101111","111001010010010",
    "111101111101111","111101111001111","010101111101101","110101110101110",
    "111100100100111","110101101101110","111100110100111","111100110100100",
)
GLYPHS = {ch:np.asarray(list(map(int, glyph)),dtype=np.uint8).reshape(5,3)
          for ch,glyph in zip(HEX,PUNCH)}


def artwork(top, bottom):
    image = np.zeros((ROWS,COLS),dtype=np.uint8)
    for y,word in [(0,top),(6,bottom)]:
        for i,ch in enumerate(word):
            image[y:y+5,4*i:4*i+3]=GLYPHS[ch]
    return image


def table_for(rng):
    pool = np.delete(np.arange(65536), [0x06AC,0xCAFE])
    table = np.array([f"{v:04X}" for v in rng.choice(pool, size=336, replace=False)]).reshape(6,2,28)
    table[0,:,0]=["CAFE","06AC"]
    return table


def fetch_audio(source, ffmpeg):
    data = subprocess.check_output([ffmpeg,"-v","error","-i",str(source),"-map","0:a:0",
                                   "-ac","2","-ar",str(RATE),"-c:a","pcm_f32le","-f","f32le","pipe:1"])
    samples = np.frombuffer(data,dtype="<f4").reshape(-1,2)
    if len(samples)<84*RATE or len(samples)>84*RATE+2048:
        raise RuntimeError(f"Expected a 6x14-second take, decoded {len(samples)} samples")
    return samples[:84*RATE].copy()


def clear_bands(side):
    frequency = np.fft.rfftfreq(len(side),1/RATE)
    keep = np.ones_like(frequency)
    for shift in (0,3000):
        # Cosine skirts leave the existing false inscriptions in their original buses.
        lo,hi=FREQUENCIES[-1]+shift-100,FREQUENCIES[0]+shift+100
        dist=np.maximum(lo-frequency,frequency-hi)
        keep*=.5-.5*np.cos(np.pi*np.clip(dist/120.,0.,1.))
    return np.fft.irfft(np.fft.rfft(side)*keep,n=len(side))


def oscillators():
    freq = np.r_[FREQUENCIES, FREQUENCIES+3000]
    t=np.arange(HALF)/RATE
    phases=np.mod(np.arange(2*ROWS)**2*.427,2*np.pi)
    return np.sin(2*np.pi*freq[:,None]*t+phases[:,None])


def edge_envelope(length,rim):
    env=np.ones(length)
    env[:rim]=np.sin(np.linspace(0,np.pi/2,rim,endpoint=False))**2
    env[-rim:]=env[:rim][::-1]
    return env


def print_pages(music,table,rng):
    side=(music[:,0]-music[:,1])*.5
    clean=clear_bands(side)
    mid=(music[:,0]+music[:,1])*.5
    osc=oscillators()
    edge=edge_envelope(STEP,100)
    index_len=768
    index_edge=edge_envelope(index_len,96)
    carrier=np.zeros(len(side),dtype=np.float32)
    for tick in range(168):
        begin=tick*HALF
        group,position=divmod(tick,28)
        art=artwork(*table[group,:,position])
        first=rng.integers(0,2,art.shape,dtype=np.uint8)
        both=np.vstack((first,first^art))
        level=np.sqrt(np.mean(music[begin:begin+HALF]**2))
        tone_strength=.00155+.012*level
        segment=carrier[begin:begin+HALF]
        segment[:index_len]=.68*tone_strength*np.sum(osc[:,:index_len],axis=0)*index_edge
        for i in range(COLS):
            start=START+STEP*i
            tones=osc[both[:,i].astype(bool),start:start+STEP]
            segment[start:start+STEP]=tone_strength*edge*tones.sum(axis=0)
    side=clean+carrier
    result=np.stack([mid+side,mid-side],axis=1)
    gain=min(1.,.980/np.max(np.abs(result)))
    result*=gain
    info={"peak":float(np.max(np.abs(result))),"gain":float(gain),"music_rms":float(np.sqrt(np.mean(music**2))),
          "ink_rms":float(np.sqrt(np.mean(carrier**2))),"ink_to_music_db":float(20*np.log10(np.sqrt(np.mean(carrier**2)/np.mean(music**2))))}
    return result.astype("<f4"),info



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path, help="A source MP4 containing the tournament video track.")
    parser.add_argument("output", type=Path, help="Destination MP4. Must be a new file.")
    parser.add_argument("--original-audio", type=Path, default=BASE / "base-audio.m4a",
                        help="Original AAC soundtrack, with the tournament timing.")
    parser.add_argument("--ffmpeg", default="ffmpeg", help="Path to an FFmpeg executable.")
    args = parser.parse_args()
    if args.output.exists():
        parser.exit(1, f"File already exists: {args.output}\n")

    seed = int((BASE / "private/seed.hex").read_text(encoding="ascii").strip(), 16)
    rng = np.random.default_rng(seed)
    table = table_for(rng)
    press = json.loads((BASE / "private/press.json").read_text(encoding="utf-8"))
    if table.tolist() != press["table"]:
        raise ValueError("The seed and the tournament word table disagree.")
    music = fetch_audio(args.original_audio, args.ffmpeg)
    soundtrack, _ = print_pages(music, table, rng)
    credits = (BASE / "credits.txt").read_text(encoding="utf-8-sig").strip()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as directory:
        temp = Path(directory) / "render.mp4"
        subprocess.run([
            args.ffmpeg, "-nostdin", "-v", "error", "-i", str(args.video),
            "-f", "f32le", "-ar", str(RATE), "-ac", "2", "-i", "pipe:0",
            "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
            "-metadata", "title=Перевал 06", "-metadata", "artist=Айдамир Мугу",
            "-metadata", "comment=" + credits, "-c:v", "copy", "-c:a", "aac", "-b:a", "384k",
            "-aac_ms", "1", "-aac_is", "0", "-aac_pns", "0", "-aac_tns", "0",
            "-t", "84", "-movflags", "+faststart", str(temp),
        ], input=soundtrack.tobytes(), check=True)
        with temp.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != "d2d14b4741a1d4cc59e26386258fcb1e579f7de38229459078b403de7e068759":
            raise ValueError(f"Render differs from the tournament MP4: {digest}. See README.md for tool versions.")
        with args.output.open("xb"):
            pass
        try:
            os.replace(temp, args.output)
        except OSError:
            args.output.unlink()
            raise
    print(f"{args.output}  SHA-256 {digest}")


if __name__ == "__main__":
    main()
