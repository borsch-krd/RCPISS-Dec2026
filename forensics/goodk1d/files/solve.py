from pathlib import Path
from array import array
import argparse,csv,hashlib,json,os,re,subprocess,wave

def command(tool,*args):
    converted=[]
    for arg in args:
        if isinstance(arg,Path):
            value=arg.resolve().as_posix()
            arg='/mnt/'+value[0].lower()+value[2:] if os.name=='nt' else value
        converted.append(str(arg))
    prefix=['wsl','-d','Ubuntu','--exec'] if os.name=='nt' else []
    return subprocess.run(prefix+[tool]+converted,capture_output=True,check=True,timeout=60).stdout

def project_regions(text):
    result=[]
    for number,time,label in re.findall(r'^\s*MARKER (\d+) ([\d.]+) ("[^"]*"|\S+) 1(?: .*)?$',text,re.M):
        if label!='""':result.append((float(time),label.strip('"'),number))
    return sorted(result)

def solve(image,out):
    out.mkdir(parents=True,exist_ok=True);disk=out/'disk';disk.mkdir(exist_ok=True)
    listing=command('fls','-r','-p',image).decode()
    for line in listing.splitlines():
        m=re.match(r'r/r (\* )?(\d+):\t(.+)',line)
        if not m or 'Volume Label' in line:continue
        deleted,inode,name=m.groups();dest=disk/name
        if deleted:dest=dest.with_name('R'+dest.name[1:])
        if not dest.resolve().is_relative_to(disk.resolve()):raise ValueError('Unsafe file name')
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(command('icat','-r',image,inode))
    rows=list(csv.DictReader((disk/'BOUNCE.CSV').read_text(encoding='utf-8-sig').splitlines()))
    rows.sort(key=lambda r:int(r['disc_position']));last=rows[-1]
    candidates=[]
    for p in disk.iterdir():
        if p.suffix.lower() not in ('.rpp','.rpp-bak'):continue
        text=p.read_text(encoding='utf-8')
        if [r[1] for r in project_regions(text)]==[r['region'] for r in rows]:candidates.append((p,text))
    if len(candidates)!=1:raise ValueError('Ambiguous project revision')
    project,text=candidates[0]
    _,region,number=project_regions(text)[-1]
    marks=re.findall(r'^\s*MARKER '+number+r' ([\d.]+) .*',text,re.M)
    start,end=map(float,marks[:2])
    rate=int(re.search(r'^\s*SAMPLERATE (\d+)',text,re.M)[1]);mix=array('i',[0])*round((end-start)*rate)
    items=[];current=None;depth=0
    for line in text.splitlines():
        s=line.strip()
        if s=='<ITEM':current=[];depth=1;continue
        if current is None:continue
        if s.startswith('<'):depth+=1
        if s=='>':depth-=1
        if depth==0:items.append('\n'.join(current));current=None
        else:current.append(line)
    selected=[]
    for item in items:
        pos=float(re.search(r'\bPOSITION ([\d.]+)',item)[1]);length=float(re.search(r'\bLENGTH ([\d.]+)',item)[1])
        if not start<=pos<end:continue
        takes=re.split(r'(?m)^\s*TAKE( SEL)?\s*$',item);chosen=takes[0]
        for i in range(1,len(takes),2):
            if takes[i]:chosen=takes[i+1]
        offset=float(re.search(r'\bSOFFS ([\d.]+)',chosen)[1])
        name=re.search(r'FILE "([^"]+)"',chosen)[1]
        media=disk/name
        if not media.resolve().is_relative_to(disk.resolve()):raise ValueError('Unsafe media path')
        with wave.open(str(media)) as w:
            if w.getparams()[:3]!=(1,2,rate):raise ValueError('Unsupported PCM format')
            data=array('h',w.readframes(w.getnframes()))
        begin=round(offset*rate);count=round(length*rate);target=round((pos-start)*rate)
        if begin+count>len(data):raise ValueError('Source audio is truncated')
        for i,value in enumerate(data[begin:begin+count]):mix[target+i]+=value
        selected.append(dict(file=name,offset=offset,length=length))
    pcm=array('h',(max(-32768,min(32767,v)) for v in mix)).tobytes()
    digest=hashlib.sha256(pcm).hexdigest()
    if digest!=last['pcm_sha256']:raise ValueError('Rendered PCM differs from export ledger')
    with wave.open(str(out/'last-track.wav'),'wb') as w:
        w.setparams((1,2,rate,0,'NONE','not compressed'));w.writeframes(pcm)
    result=dict(region=region,project=project.name,start=start,end=end,pcm_sha256=digest,items=selected,output='last-track.wav')
    (out/'analysis.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser(description='Recover the last REAPER region from the flash image')
    parser.add_argument('image',type=Path);parser.add_argument('output',type=Path)
    args=parser.parse_args();print(json.dumps(solve(args.image,args.output),indent=2))
