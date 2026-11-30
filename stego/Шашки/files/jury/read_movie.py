"""Read both carbon copies from the AAC track. The decoder needs only the MP4."""
import argparse
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw


RATE=48000
ROWS=11
COLS=15
ALPHABET="0123456789ABCDEF"
STAMP=np.array([list(map(int,s)) for s in (
    "111101101101111","010110010010111","111001111100111","111001111001111",
    "101101111001001","111100111001111","111100111101111","111001010010010",
    "111101111101111","111101111001111","010101111101101","110101110101110",
    "111100100100111","110101101101110","111100110100111","111100110100100",
)]).reshape(16,5,3)


def audio(path,ffmpeg):
    raw=subprocess.check_output([ffmpeg,"-v","error","-i",str(path),"-map","0:a:0",
                                 "-ar",str(RATE),"-ac","2","-f","f32le","pipe:1"])
    return np.frombuffer(raw,dtype="<f4").reshape(-1,2)


def recover(samples):
    side=(samples[:,0]-samples[:,1])*.5
    n=1200
    freq=np.r_[np.arange(8400,7199,-120),np.arange(11400,10199,-120)]
    osc=(np.exp(-2j*np.pi*np.outer(np.arange(n)/RATE,freq))*np.hanning(n)[:,None]).astype(np.complex64)
    ticks=np.arange(168)[:,None,None]*24000
    windows=ticks+1536+72+1344*np.arange(COLS)[None,:,None]+np.arange(n)[None,None,:]
    scales=np.abs(side[windows] @ osc).reshape(168,COLS,2,ROWS).transpose(0,2,3,1)
    limits=np.quantile(scales,[.25,.75],axis=(2,3))
    threshold=(limits[0]+limits[1])*.5
    binary=scales>threshold[:,:,None,None]
    stamps=binary[:,0]^binary[:,1]
    table=np.empty((6,2,28),dtype="<U4")
    nearest_margin=15
    total_errors=0
    for tick,grid in enumerate(stamps):
        ep,slot=divmod(tick,28)
        for row,y in enumerate((0,6)):
            result=[]
            for x in (0,4,8,12):
                dist=np.count_nonzero(STAMP!=grid[y:y+5,x:x+3],axis=(1,2))
                order=np.argsort(dist)
                nearest_margin=min(nearest_margin,int(dist[order[1]]-dist[order[0]]))
                total_errors+=int(dist[order[0]])
                result.append(ALPHABET[order[0]])
            table[ep,row,slot]="".join(result)
    guards=int(stamps[:,5,:].sum()+stamps[:,:,3::4].sum())
    return table,stamps,binary,{"reader_recovered":int(table.size),"best_glyph_pixel_errors":total_errors,
        "guard_pixel_errors":guards,"minimum_glyph_cost_gap":nearest_margin,
        "min_tone_quartile_ratio":float(np.min(limits[1]/np.maximum(1e-6,limits[0])))}


def contact(stamps,out):
    # Rows follow the road; each sector shows the two actual recovered words.
    scale=3
    wide,high=COLS*scale,ROWS*scale
    sheet=Image.new("RGB",(46+28*(wide+4),28+6*(high+12)),"#1d2527")
    draw=ImageDraw.Draw(sheet)
    for slot in range(28):
        draw.text((48+slot*(wide+4),6),str(slot),fill="#d5ccb2")
    for tick,mask in enumerate(stamps):
        ep,slot=divmod(tick,28)
        if slot==0:
            draw.text((9,33+ep*(high+12)),f"{ep+1:02}",fill="white")
        tile=Image.fromarray(np.where(mask,226,15).astype(np.uint8)).resize((wide,high),Image.Resampling.NEAREST).convert("RGB")
        sheet.paste(tile,(46+slot*(wide+4),28+ep*(high+12)))
    sheet.save(out)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("movie",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--check",type=Path,help="Optional private build manifest for bit-exact QA")
    p.add_argument("--ffmpeg",default=shutil.which("ffmpeg") or
                   "ffmpeg")
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    table,stamps,binary,metrics=recover(audio(a.movie,a.ffmpeg))
    contact(stamps,a.out/"readback.png")
    metrics["calibration"]=table[0,:,0].tolist()
    if a.check:
        expected=np.asarray(json.loads(a.check.read_text(encoding="utf-8"))["table"])
        metrics["exact_words"]=int((expected==table).sum())
        if metrics["exact_words"]!=336:
            print("Mismatch sample",np.argwhere(expected!=table)[:12].tolist())
    (a.out/"readback.json").write_text(json.dumps({"table":table.tolist(),**metrics},indent=2),encoding="utf-8")
    print(metrics)
    if a.check and (metrics["exact_words"]!=336 or metrics["guard_pixel_errors"] or metrics["best_glyph_pixel_errors"]):
        raise SystemExit(1)


if __name__=="__main__":
    main()
