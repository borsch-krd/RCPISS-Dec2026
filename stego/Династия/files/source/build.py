"""Build the portrait karaoke MP4 at 30 fps using a user-supplied recording.

Example: py build.py --audio song.m4a --output ../release/Династия.mp4
Pillow and FFmpeg are required. Provide --ffmpeg and --ffprobe if not in PATH.
"""

import argparse
import json
import math
import shutil
import subprocess
import sys
import tempfile
import wave
from array import array
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

W, H, FPS = 780, 1688, 30
DURATION = 15
BASE = Path(__file__).resolve().parent
LYRIC_X, LYRIC_W, LYRIC_TOP, LYRIC_BOTTOM = 57, 674, 306, 1144
ANCHOR_Y, ROW_HEIGHT, LYRIC_GAP = 468, 70, 108
FONT_DIR = Path('C:/Windows/Fonts')
WHITE = (252, 249, 244)
GLYPHS = {
    'T':('11111','00100','00100','00100','00100','00100','00100'),
    'R':('11110','10001','10001','11110','10100','10010','10001'),
    'A':('01110','10001','10001','11111','10001','10001','10001'),
    'C':('01111','10000','10000','10000','10000','10000','01111'),
    'E':('11111','10000','10000','11110','10000','10000','11111'),
    '7':('11111','00001','00010','00100','01000','01000','01000'),
    'K':('10001','10010','10100','11000','10100','10010','10001'),
    'H':('10001','10001','10001','11111','10001','10001','10001'),
    '3':('11110','00001','00001','01110','00001','00001','11110'),
}
FIRST, SECOND = 'TRACE7K', 'E3CH7K'
PILOT_FRAMES = 6
COLUMN_FRAMES = 3
FREQUENCIES = (3300, 3750, 4200, 4650, 5100, 5550, 6000)
# An independently chosen pad for each of the 30 visible data columns.
# Row 0 occupies bit 0 in both the lamp column and the tone chord.
MASKS = (
    (70, 17, 84, 96, 23),
    (82, 62, 94, 86, 98),
    (124, 95, 71, 39, 25),
    (121, 81, 93, 50, 35),
    (104, 7, 123, 6, 48),
    (109, 66, 114, 85, 78),
)

def pilot_start(second):
    return second - COLUMN_FRAMES - PILOT_FRAMES * len(FREQUENCIES)

def write_stereo_key(path, second):
    sample_rate = 44100
    samples_per_frame = sample_rate // FPS
    samples = array('h', [0]) * (sample_rate * DURATION * 2)
    events = [(pilot_start(second) + i * PILOT_FRAMES, PILOT_FRAMES, 1 << i)
              for i in range(len(FREQUENCIES))]
    for letter, masks in enumerate(MASKS):
        for col, mask in enumerate(masks):
            events.append((second + (letter * 6 + col) * COLUMN_FRAMES, COLUMN_FRAMES, mask))
    for frame, frames, mask in events:
        offset = frame * samples_per_frame
        length = frames * samples_per_frame
        bands = [freq for i, freq in enumerate(FREQUENCIES) if mask & (1 << i)]
        ramp = round(.009 * sample_rate)
        for n in range(length):
            edge = min(1, n / ramp, (length - 1 - n) / ramp)
            envelope = (1 - math.cos(math.pi * edge)) / 2
            chord = sum(math.sin(math.tau * freq * n / sample_rate) for freq in bands)
            level = round(32767 * .012 * envelope * chord)
            p = 2 * (offset + n)
            samples[p] = level
            samples[p + 1] = -level
    if sys.byteorder != 'little':
        samples.byteswap()
    with wave.open(str(path), 'wb') as out:
        out.setparams((2, 2, sample_rate, 0, 'NONE', 'not compressed'))
        out.writeframes(samples.tobytes())

def clamp(t, lo=0, hi=1):
    return max(lo, min(hi, t))

def ease(t):
    t = clamp(t)
    return t*t*(3-2*t)

@lru_cache(maxsize=32)
def font(kind, size):
    return ImageFont.truetype(str(FONT_DIR / (kind + '.ttf')), size)

def time_label(seconds):
    total = max(0, math.floor(seconds))
    return f'{total//60}:{total%60:02d}'

def text_at(image, xy, string, face, color=WHITE, anchor='lm'):
    ImageDraw.Draw(image).text(xy, string, font=face, fill=color, anchor=anchor)

def rounded_image(image, size, radius):
    image = ImageOps.fit(image.convert('RGB'), (size, size), method=Image.Resampling.LANCZOS)
    shape = Image.new('L', (size*3, size*3))
    ImageDraw.Draw(shape).rounded_rectangle((0,0,size*3-1,size*3-1),radius=radius*3,fill=255)
    return image, shape.resize((size,size),Image.Resampling.LANCZOS)

class DrawSymbols:
    """Rasterize the fixed system controls at double resolution for smooth edges."""
    def __init__(self, image):
        self.d = ImageDraw.Draw(image)
    def box(self, box, radius=0, fill=None, outline=None, width=1):
        self.d.rounded_rectangle(tuple(round(t*2) for t in box), radius=round(radius*2),
            fill=fill,outline=outline,width=round(width*2))
    def circle(self, box, fill=None, outline=None, width=1):
        self.d.ellipse(tuple(round(t*2) for t in box),fill=fill,outline=outline,width=round(width*2))
    def line(self, points, color, width=1):
        pp=[(round(x*2),round(y*2)) for x,y in points]
        self.d.line(pp,fill=color,width=round(width*2),joint='curve')
    def polygon(self, points, color):
        self.d.polygon([(round(x*2),round(y*2)) for x,y in points],fill=color)
    def arc(self, cx, cy, radius, start, end, color, width):
        pts=[(cx+radius*math.cos(math.radians(start+(end-start)*i/24)),
              cy+radius*math.sin(math.radians(start+(end-start)*i/24))) for i in range(25)]
        self.line(pts,color,width)
    def tri(self, x, y, direction, w, h, color):
        # Rounded corners match the playback-button silhouette.
        verts=[(x-w*direction,y-h),(x+w*direction,y),(x-w*direction,y+h)]
        curve=[]
        def towards(a,b,l):
            dist=math.dist(a,b)
            return tuple(v+(u-v)*l/dist for v,u in zip(a,b))
        for i,v in enumerate(verts):
            q=towards(v,verts[i-1],3.5);r=towards(v,verts[(i+1)%3],3.5)
            for j in range(7):
                a=j/6
                curve.append(tuple((1-a)**2*b+2*a*(1-a)*c+a*a*d for b,c,d in zip(q,v,r)))
        self.polygon(curve,color)

def controls(cover):
    hi=Image.new('RGBA',(2*W,2*H))
    v=DrawSymbols(hi)
    fg=(255,253,249,250)
    soft=(255,248,239,166)
    faint=(255,248,238,68)
    # Status bar, sheet handle and header actions.
    v.box((306,28,474,72),radius=22,fill=(17,13,15,255))
    for i in range(4):
        v.box((590+i*9,63-i*4,596+i*9,68),radius=1.4,fill=fg)
    for rad in (17,11,5.5):v.arc(650,70,rad,226,314,fg,3.3)
    v.circle((647.7,65,652.3,69.5),fill=fg)
    v.box((683,50,722,69),radius=4,outline=(255,254,248,186),width=1.5)
    v.box((687,53,718,66),radius=2.3,fill=fg)
    v.box((725,56,728,63),radius=1.5,fill=(255,254,248,167))
    v.box((352,105,428,113),radius=4,fill=(255,248,236,121))
    for cx in (617,697):v.circle((cx-27,185,cx+27,239),fill=(255,248,243,28))
    points=[]
    for i in range(10):
        angle=-math.pi/2+i*math.pi/5; rr=14 if i%2==0 else 6.2
        points.append((617+rr*math.cos(angle),211.5+rr*math.sin(angle)))
    v.line(points+[points[0]],fg,2.5)
    for dx in (-10,0,10):v.circle((697+dx-2.8,212-2.8,697+dx+2.8,212+2.8),fill=fg)
    # Main transport.
    for cx,di in ((185,-1),(595,1)):
        v.tri(cx-13.5,1340,di,14.8,19,fg)
        v.tri(cx+13.5,1340,di,14.8,19,fg)
    v.box((370,1317,384,1363),radius=4,fill=fg)
    v.box((396,1317,410,1363),radius=4,fill=fg)
    # System volume.
    def speaker(cx,cy,scale,loud):
        pts=[(-10,-4),(-5,-4),(2,-10),(2,10),(-5,4),(-10,4)]
        v.polygon([(cx+x*scale,cy+y*scale) for x,y in pts],soft)
        if loud:
            for rad in (7.5,13,18):
                v.arc(cx+1*scale,cy,rad*scale,-53,53,soft,2.2*scale)
    speaker(66,1476,1,False);speaker(709,1476,1,True)
    v.box((104,1471,670,1480),radius=4.5,fill=faint)
    v.box((104,1471,477,1480),radius=4.5,fill=(255,248,238,171))
    # Lyrics, playback destination, queue.
    v.box((148,1542,204,1592),radius=10,fill=(255,246,239,210))
    v.polygon([(157,1586),(157,1601),(172,1589)],(255,246,239,210))
    for i in (0,1):
        xx=161+i*14
        v.box((xx,1555,xx+8,1568),radius=2,fill=(85,55,57,255))
        v.line([(xx+7,1565),(xx+4,1574),(xx,1576)],(85,55,57,255),2.6)
    # AirPlay/push to audio destination, thin concentric arcs and central triangle.
    for rad in (22,15,8):v.arc(390,1562,rad,123,417,soft,2.6)

    v.polygon([(390,1566),(376,1588),(404,1588)],soft)
    for i in range(3):
        yy=1552+11*i
        v.circle((577,yy-2,581,yy+2),fill=soft)
        v.box((589,yy-1.8,620,yy+1.8),radius=1.5,fill=soft)
    v.box((250,1657,530,1666),radius=5,fill=(255,250,248,235))
    cm=hi.resize((W,H),Image.Resampling.LANCZOS)
    art,artmask=rounded_image(cover,104,12)
    cm.paste(art,(55,161),artmask)
    text_at(cm,(62,57),'9:41',font('seguisb',33),fg)
    text_at(cm,(186,192),'ДИНАСТИЯ',font('segoeuib',36),fg)
    text_at(cm,(186,235),'VILLIAN, madk1d',font('segoeui',30),(255,247,242,183))
    return cm

class Atmosphere:
    def __init__(self,cover):
        self.layers=[]
        for p in (0.,1.45,2.9,4.35):
            low=Image.new('RGB',(80,168))
            pix=low.load()
            for y in range(168):
                for x in range(80):
                    u,v=x/80,y/168
                    base=(46,24,37)
                    # Four broad fields sample the deep red carpet, warm highlights and violet shadows.
                    fields=[(.13+.16*math.sin(p),.06+.06*math.cos(p),.63,.47,(62,22,6)),
                        (.89+.10*math.cos(p),.36+.11*math.sin(p),.54,.53,(63,13,16)),
                        (.47+.23*math.sin(p+.6),1.03+.16*math.cos(p),.63,.38,(13,18,22))]
                    c=[float(z) for z in base]
                    for cx,cy,sx,sy,diff in fields:
                        k=math.exp(-((u-cx)/sx)**2-((v-cy)/sy)**2)
                        for j in range(3):c[j]+=k*diff[j]
                    pix[x,y]=tuple(round(q) for q in c)
            foundation=low.resize((222,480),Image.Resampling.BICUBIC)
            swatch=ImageOps.fit(cover,(222,480),centering=(.5+.18*math.sin(p),.5))
            swatch=swatch.filter(ImageFilter.GaussianBlur(31))
            self.layers.append(Image.blend(foundation,swatch,.22))
    def frame(self,t):
        q=t/7.6;i=int(q);a=self.layers[i%4];b=self.layers[(i+1)%4]
        return Image.blend(a,b,ease(q-i)).resize((W,H),Image.Resampling.BILINEAR)


@dataclass
class Word:
    text: str
    start: float
    end: float
    x: int
    row: int
    width: int

@dataclass
class Phrase:
    words: list
    mask: Image.Image
    top: int
    height: int

def phrases_from(spec):
    face = font('segoeuib', 57)
    space = face.getlength(' ')
    phrases = []
    top=0
    for entry in spec['lines']:
        words=[]
        right=0.
        row=0
        for item in entry['words']:
            width=face.getlength(item['text'])
            x=right+space if right else 0
            if x+width>LYRIC_W and right:
                x=0;row+=1
            words.append(Word(item['text'],float(item['start']),float(item['end']),round(x),row,round(width)))
            right=x+width
        if not words:
            raise ValueError('Empty lyric phrase')
        height=(row+1)*ROW_HEIGHT
        mask=Image.new('L',(LYRIC_W,height))
        for w in words:
            ImageDraw.Draw(mask).text((w.x,55+w.row*ROW_HEIGHT),w.text,font=face,fill=255,anchor='ls')
        phrases.append(Phrase(words,mask,top,height))
        top+=height+LYRIC_GAP
    return phrases

def draw_signal(layer,x,top,mask,separator):
    x,top=round(x),round(top)
    d=ImageDraw.Draw(layer)
    # The mint glint is a visual anchor, independent of the lit row pattern.
    d.rounded_rectangle((x-10,top,x+10,top+55),radius=6,fill=(50,35,43,239),
                        outline=(237,218,213,120),width=1)
    if separator:
        d.line((x-6,top+3,x+6,top+3),fill=(242,173,139,255),width=2)
    for r in range(7):
        on=bool(mask & (1 << r))
        cy=top+7+r*6
        d.rounded_rectangle((x-5,cy-1,x+5,cy+1),radius=1,
                            fill=(255,247,226,255) if on else (88,68,79,255))
    d.rounded_rectangle((x-6,top+48,x+6,top+51),radius=1,fill=(77,214,193,255))

def find_second(lines):
    hits=[w.start for s in lines for w in s.words
          if 'династия' in w.text.casefold() and pilot_start(round(w.start*FPS))>=30+len(FIRST)*18
          and round(w.start*FPS)+len(SECOND)*18<=DURATION*FPS]
    if not hits:
        raise ValueError('No suitable occurrence of the title within the track excerpt.')
    return round(hits[0]*FPS)

class Player:
    def __init__(self, spec, cover, full_duration, audio_offset):
        self.phrases=phrases_from(spec)
        self.second=find_second(self.phrases)
        self.background=Atmosphere(cover)
        self.chrome=controls(cover)
        self.full_duration=full_duration
        self.audio_offset=audio_offset
        # Fade lyrics at both edges of the scroll view without changing the background.
        fade=Image.new('L',(1,LYRIC_BOTTOM-LYRIC_TOP))
        fade.putdata([round(255*clamp(min(i/49,(fade.height-1-i)/63))) for i in range(fade.height)])
        self.edge=fade.resize((W,fade.height))
    def lyric_layer(self, n,t):
        lines=self.phrases
        active=max((i for i,s in enumerate(lines) if s.words[0].start<=t),default=0)
        offset=0.
        for previous,current in zip(lines,lines[1:]):
            factor=ease((t-current.words[0].start+.19)/.43)
            offset+=(current.top-previous.top)*factor
        box=Image.new('RGBA',(W,LYRIC_BOTTOM-LYRIC_TOP))
        signal_position=None
        for i,ln in enumerate(lines):
            y=round(ANCHOR_Y+ln.top-offset)-LYRIC_TOP
            if y+ln.height<0 or y>box.height:continue
            if i==active:
                # Full text remains legible during breaths. The active mask wipes across each word.
                shadowalpha=135
            else:
                distance=abs(ln.top-offset)
                shadowalpha=round(123-34*min(1.,distance/570))
            base=Image.new('RGBA',ln.mask.size,(253,245,241,0))
            base.putalpha(ln.mask.point(lambda k:round(k*shadowalpha/255)))
            box.alpha_composite(base,(LYRIC_X,y))
            if i!=active:continue
            sungmask=Image.new('L',ln.mask.size)
            sung_draw=ImageDraw.Draw(sungmask)
            head=0
            for w in ln.words:
                if t<w.start:break
                frac=clamp((t-w.start)/(w.end-w.start))
                x_tip=w.x+round(w.width*frac)
                if x_tip>w.x:
                    sung_draw.rectangle((w.x,w.row*ROW_HEIGHT,x_tip,(w.row+1)*ROW_HEIGHT-1),fill=255)
                head=x_tip
            sungmask=ImageChops.multiply(ln.mask,sungmask)
            white=Image.new('RGBA',ln.mask.size,WHITE+(0,))
            white.putalpha(sungmask)
            box.alpha_composite(white,(LYRIC_X,y))
            signal_position=(LYRIC_X+head,y+ln.height+4)
        if signal_position:
            pilot_frame=n-pilot_start(self.second)
            if 0<=pilot_frame<PILOT_FRAMES*len(FREQUENCIES):
                draw_signal(box,*signal_position,1 << (pilot_frame//PILOT_FRAMES),False)
            for st,body in ((30,FIRST),(self.second,SECOND)):
                k=n-st
                if 0<=k<len(body)*6*COLUMN_FRAMES:
                    letter,col=divmod(k//COLUMN_FRAMES,6)
                    mask=0
                    if col<5:
                        glyph=GLYPHS[body[letter]]
                        mask=sum((row[col]=='1') << r for r,row in enumerate(glyph))
                        if st==self.second:
                            mask^=MASKS[letter][col]
                    draw_signal(box,*signal_position,mask,col==5)
        box.putalpha(ImageChops.multiply(box.getchannel('A'),self.edge))
        return box
    def render(self,n):
        t=n/FPS
        im=self.background.frame(t)
        lyr=self.lyric_layer(n,t)
        im.paste(lyr,(0,LYRIC_TOP),lyr)
        im.paste(self.chrome,(0,0),self.chrome)
        elapsed=min(self.full_duration,t+self.audio_offset)
        x=round(55+(W-110)*elapsed/self.full_duration)
        d=ImageDraw.Draw(im)
        d.rounded_rectangle((55,1210,W-55,1218),radius=4,fill=(157,127,129))
        d.rounded_rectangle((55,1210,max(x,60),1218),radius=4,fill=(244,229,223))
        for px,s,anchor in ((55,time_label(elapsed),'lm'),(W-55,'−'+time_label(self.full_duration-elapsed),'rm')):
            text_at(im,(px,1241),s,font('seguisb',22),(215,189,190),anchor)
        return im

def media_duration(probe,music):
    items=json.loads(subprocess.check_output([probe,'-v','error','-show_entries','format=duration','-of','json',str(music)]))
    return float(items['format']['duration'])

def render(args):
    ff=args.ffmpeg or shutil.which('ffmpeg')
    probe=args.ffprobe or shutil.which('ffprobe')
    if not ff or not probe:
        raise SystemExit('Specify FFmpeg and ffprobe with --ffmpeg and --ffprobe.')
    spec=json.loads(args.timing.read_text(encoding='utf-8-sig'))
    if spec['durationSeconds']!=DURATION:
        raise ValueError('Timing must cover exactly 15 seconds')
    start=float(spec['sourceStart'])
    length=media_duration(probe,args.audio)
    if start+DURATION>length:
        raise ValueError('Selected excerpt exceeds source runtime')
    if args.output.exists():
        raise SystemExit('Output already exists. Choose a new --output destination.')
    with Image.open(args.cover) as img:
        cover=img.convert('RGB')
    player=Player(spec,cover,length,start)
    if args.contact:
        thumbnails=[]
        for n in (0,69,139,214,285,350,441):
            image=player.render(n).resize((234,506),Image.Resampling.LANCZOS)
            thumbnails.append(image)
        sheet=Image.new('RGB',(4*234,2*506))
        for i,thumb in enumerate(thumbnails):sheet.paste(thumb,((i%4)*234,(i//4)*506))
        sheet.save(args.contact)
    out=args.output.resolve()
    out.parent.mkdir(parents=True,exist_ok=True)
    # Stage beside the target for a same-volume, all-or-nothing rename on Windows.
    with tempfile.NamedTemporaryFile(prefix='.karaoke-',suffix='.mp4',dir=out.parent,
                                     delete=False) as holder:
        tmp=Path(holder.name)
    try:
        with tempfile.TemporaryDirectory() as work:
            key=Path(work)/'stereo.wav'
            write_stereo_key(key,player.second)
            mix=('[1:a:0]volume=-6dB,afade=t=in:d=0.025,afade=t=out:st=14.64:d=0.16[music];'
                 '[music][2:a:0]amix=inputs=2:normalize=0:duration=first[audio]')
            cmd=[ff,'-hide_banner','-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgb24',
                 '-s',f'{W}x{H}','-framerate',str(FPS),'-i','pipe:0',
                 '-ss',str(start),'-i',str(args.audio),'-i',str(key),
                 '-filter_complex',mix,'-map','0:v:0','-map','[audio]',
                 '-map_metadata','-1','-map_chapters','-1','-t',str(DURATION),
                 '-c:v','libx264','-threads','5','-preset','veryfast','-crf','17','-pix_fmt','yuv420p',
                 '-c:a','aac','-b:a','224k','-movflags','+faststart',str(tmp)]
            with subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
                for n in range(DURATION*FPS):
                    proc.stdin.write(player.render(n).tobytes())
                proc.stdin.close()
                if proc.wait():
                    raise RuntimeError('FFmpeg failed to encode the movie')
        metadata=json.loads(subprocess.check_output([probe,'-v','error','-show_entries',
            'stream=codec_type,codec_name,width,height,nb_frames,r_frame_rate,duration:format=duration',
            '-of','json',str(tmp)]))
        video,audio=metadata['streams']
        if not (video['codec_name']=='h264' and video['nb_frames']=='450'
                and video['r_frame_rate']=='30/1' and audio['codec_name']=='aac'
                and abs(float(audio['duration'])-DURATION)<.002
                and float(metadata['format']['duration'])==DURATION):
            raise RuntimeError(f'Unexpected export metadata: {metadata}')
        tmp.rename(out)
        print(f'Exported 450 frames, second payload starts at frame {player.second}')
    finally:
        tmp.unlink(missing_ok=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--audio',type=Path,required=True)
    ap.add_argument('--cover',type=Path,default=BASE/'album-art.jpg')
    ap.add_argument('--timing',type=Path,default=BASE/'timing-final.json')
    ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--ffmpeg')
    ap.add_argument('--ffprobe')
    ap.add_argument('--contact',type=Path,help='Optional seven-frame check sheet for the organizer')
    render(ap.parse_args())
