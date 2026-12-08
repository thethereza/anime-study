"""Render the full original picture with study material beside and below it."""
import math
import json
from pathlib import Path
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFont

from media import probe, encode_progress
from render import fontpath, video_encoder

BG = "#0c1725"
WHITE = "#fff9eb"
MINT = "#8de5d3"
MUTED = "#c8d5df"


class ExpandedLayout:
    def __init__(self, source_width, source_height, width=1920, latin=None):
        if width < 960 or width % 2:
            raise ValueError("Expanded layout requires an even width of at least 960")
        divisor = math.gcd(source_width,source_height)
        rw,rh = source_width//divisor,source_height//divisor
        # Multiples of six keep the canvas and its 2/3 video rectangle even.
        factor = width//(rw*6)*6
        while rw*factor < 960:
            factor+=6
        if rw*factor <= width*1.25:
            self.width,self.height = rw*factor,rh*factor
        else:
            self.width = width
            self.height = round(width*source_height/source_width/2)*2
        self.video_width = self.width//3*2
        self.video_height = self.height//3*2
        self.u = self.width/1920
        self.face = latin or fontpath("DejaVu Sans")
        self.bold = fontpath("DejaVu Sans:style=Bold") if latin is None else latin

    def font(self,size,bold=False):
        return ImageFont.truetype(self.bold if bold else self.face,max(12,round(size*self.u)))

    def text(self,text,width,size,maxlines=2,bold=False):
        for value in range(size,17,-1):
            face=self.font(value,bold)
            lines=[]
            for word in text.split():
                if lines and face.getlength(lines[-1]+" "+word)<=width:
                    lines[-1]+=" "+word
                else:
                    lines.append(word)
            lines=lines or [""]
            if len(lines)<=maxlines and all(face.getlength(t)<=width for t in lines):
                return face,lines
        # Unbroken readings can exceed the column even at the minimum font.
        # A visible continuation hyphen keeps the complete reading on screen.
        lines=[]
        line=""
        for word in text.split():
            if line and face.getlength(line+" "+word)<=width:
                line+=" "+word
                continue
            if line:
                lines.append(line);line=""
            while face.getlength(word)>width:
                cut=next((i for i in range(len(word)-1,0,-1)
                          if face.getlength(word[:i]+"-")<=width),0)
                if not cut:
                    break
                lines.append(word[:cut]+"-");word=word[cut:]
            line=word
        if line:lines.append(line)
        if len(lines)<=maxlines and all(face.getlength(t)<=width for t in lines):
            return face,lines or [""]
        raise ValueError("Shorten study note: "+text[:80])

    def fallback_panel(self,cue):
        """Keep the picture, timing and translation when detailed notes do not fit."""
        im=self.panel()
        draw=ImageDraw.Draw(im);u=self.u
        self.draw_text(draw,"Detailed notes unavailable · see saved analysis",32*u,
                       self.video_height+24*u,self.width-64*u,22,MUTED,2)
        try:
            self.draw_text(draw,cue["english"],32*u,self.video_height+90*u,
                           self.width-64*u,30,WHITE,7)
        except ValueError:
            self.draw_text(draw,"Translation is too long to display; see saved analysis.",
                           32*u,self.video_height+90*u,self.width-64*u,24,WHITE,3)
        return im

    def draw_text(self,draw,text,x,y,width,size,color=WHITE,maxlines=2,bold=False,center=False):
        face,lines=self.text(text,width,size,maxlines,bold)
        pitch=face.size+round(8*self.u)
        for i,line in enumerate(lines):
            draw.text((x+width/2 if center else x,y+i*pitch),line,font=face,fill=color,
                      anchor="mt" if center else "lt")
        return len(lines)*pitch

    def pages(self,cue):
        """Paginate word notes; keep complete phrases rather than clipping text."""
        analysis=cue.get("word_analysis") or {}
        raw_words=analysis.get("words",[])
        words=[dict(reading=w[0],meaning=w[1]) if isinstance(w,list) else w for w in raw_words]
        forms=[dict(reading=f,meaning="") if isinstance(f,str) else f for f in analysis.get("forms",[])]
        groups=cue.get("groups",[])
        roles=analysis.get("roles",[])
        chunks=[groups[i:i+4] for i in range(0,len(groups),4)] or [[]]
        pages=[]
        # Reserve space for up to two short form notes at the bottom of the sidebar.
        form_height=0
        for f in forms:
            for field,size in [("reading",28),("meaning",23)]:
                if f.get(field):
                    face,lines=self.text(f[field],self.width-self.video_width-64*self.u,size,3)
                    form_height+=len(lines)*(face.size+8*self.u)+8*self.u
        form_height+=50*self.u if forms else 0
        available=self.video_height-112*self.u-form_height
        if available<80*self.u:
            raise ValueError("Shorten the conjugation notes")
        first=1
        for group_chunk in chunks:
            last=first+len(group_chunk)
            selected=[w for w in words if "group" not in w or first<=w["group"]<last]
            selected_roles=roles[first-1:last-1] if roles else []
            page_words=[];height=0
            for word in selected:
                wf,wl=self.text(word["reading"],218*self.u,30,2,True)
                mf,ml=self.text(word["meaning"],self.width-self.video_width-298*self.u,27,3)
                row=max(len(wl)*(wf.size+8*self.u),len(ml)*(mf.size+8*self.u))+14*self.u
                if row>available:
                    raise ValueError("Shorten word meaning: "+word["meaning"])
                if page_words and height+row>available:
                    pages.append((group_chunk,selected_roles,page_words,forms));page_words=[];height=0
                page_words.append(word);height+=row
            pages.append((group_chunk,selected_roles,page_words,forms))
            first=last
        return pages

    def panel(self,cue=None,page=None,index=0,total=1):
        im=Image.new("RGBA",(self.width,self.height),BG)
        draw=ImageDraw.Draw(im)
        draw.rectangle((0,0,self.video_width-1,self.video_height-1),fill=(0,0,0,0))
        if cue is None:
            return im
        u=self.u;left=self.video_width;side=self.width-left
        groups,roles,words,forms=page
        self.draw_text(draw,"WORD BREAKDOWN",left+32*u,28*u,side-64*u,24,MUTED,1,True)
        y=88*u
        for word in words:
            a=self.draw_text(draw,word["reading"],left+32*u,y,218*u,30,MINT,2,True)
            b=self.draw_text(draw,word["meaning"],left+266*u,y,side-298*u,27,WHITE,3)
            y+=max(a,b)+14*u
        if not words:
            message="English subtitle only" if not cue.get("groups") else "Word analysis unavailable"
            self.draw_text(draw,message,left+32*u,y,side-64*u,28,MUTED,3)
        if forms:
            # Use the same measured heights as pagination; never overlap word rows.
            height=50*u
            for f in forms:
                for field,size in [("reading",28),("meaning",23)]:
                    if f.get(field):
                        face,lines=self.text(f[field],side-64*u,size,3)
                        height+=len(lines)*(face.size+8*u)+8*u
            y=max(y+12*u,self.video_height-height-20*u)
            self.draw_text(draw,"FORMS",left+32*u,y,side-64*u,22,MUTED,1,True);y+=50*u
            for f in forms:
                for field,size in [("reading",28),("meaning",23)]:
                    if f.get(field):
                        y+=self.draw_text(draw,f[field],left+32*u,y,side-64*u,size,WHITE,3)+8*u
        label="PHRASES → SENTENCE"+(f" · {index+1}/{total}" if total>1 else "")
        self.draw_text(draw,label,32*u,self.video_height+24*u,self.width-64*u,21,MUTED,1,True)
        ef,english=self.text(cue["english"],self.width-96*u,44,2)
        english_y=self.height-len(english)*(ef.size+8*u)-24*u
        if groups:
            cell=self.width/len(groups);limit=cell-48*u
            for size in range(38,19,-1):
                plans=[(self.text(g["romaji"],limit,size,2,True),self.text(g["gloss"],limit,max(20,size-6),2)) for g in groups]
                roman_h=max(len(p[0][1])*(p[0][0].size+8*u) for p in plans)
                gloss_h=max(len(p[1][1])*(p[1][0].size+8*u) for p in plans)
                if self.video_height+72*u+roman_h+gloss_h+42*u<=english_y:
                    break
            else:
                raise ValueError("Too many long phrases; shorten or split this cue")
            for i,g in enumerate(groups):
                x=i*cell+24*u;y=self.video_height+72*u
                self.draw_text(draw,g["romaji"],x,y,limit,size,MINT,2,True,True)
                self.draw_text(draw,g["gloss"],x,y+roman_h+8*u,limit,max(20,size-6),WHITE,2,False,True)
                if i<len(roles):
                    self.draw_text(draw,roles[i],x,y+roman_h+gloss_h+16*u,limit,20,MUTED,1,False,True)
        # Draw at the exact previously measured size.
        for i,line in enumerate(english):
            draw.text((self.width/2,english_y+i*(ef.size+8*u)),line,font=ef,fill=WHITE,anchor="mt")
        return im


def render_expanded(video,cues,out,width=1920,latin=None,track=0,progress=None,warnings=None):
    sw,sh,duration=probe(video)
    if cues[-1]["end"]>duration+.05:
        raise ValueError("Cue exceeds video")
    layout=ExpandedLayout(sw,sh,width,latin)
    audio=json.loads(subprocess.check_output([
        "ffprobe","-v","error","-select_streams",f"a:{track}",
        "-show_entries","stream=codec_name","-of","json",str(video)]))
    codec=audio["streams"][0]["codec_name"] if audio["streams"] else None
    audio_codec="copy" if codec in {"aac","mp3","ac3","eac3","alac"} else "aac"
    with tempfile.TemporaryDirectory() as directory:
        root=Path(directory);layout.panel().save(root/"blank.png")
        manifest=[];cursor=0
        def add(name,seconds):
            if seconds>1e-6:
                manifest.extend([f"file '{name}'",f"duration {seconds:.6f}"])
        for i,cue in enumerate(cues):
            add("blank.png",cue["start"]-cursor)
            try:
                pages=layout.pages(cue)
                panels=[layout.panel(cue,page,j,len(pages)) for j,page in enumerate(pages)]
            except ValueError as exc:
                warning=f"Cue {cue.get('id',i+1)}: simplified display because detailed notes did not fit: {exc}"
                if warnings is not None:warnings.append(warning)
                panels=[layout.fallback_panel(cue)]
            for j,panel in enumerate(panels):
                name=f"cue-{i}-{j}.png"
                panel.save(root/name)
                add(name,(cue["end"]-cue["start"])/len(panels))
            cursor=cue["end"]
        add("blank.png",duration-cursor);manifest.append("file 'blank.png'")
        (root/"list.txt").write_text("\n".join(manifest)+"\n")
        # Contain keeps every source edge visible, including unusual aspect ratios.
        filt=(f"[0:v:0]scale={layout.video_width}:{layout.video_height}:force_original_aspect_ratio=decrease,"
              f"pad={layout.video_width}:{layout.video_height}:(ow-iw)/2:(oh-ih)/2:color={BG},"
              f"setsar=1,pad={layout.width}:{layout.height}:0:0:color={BG}[v];"
              "[v][1:v]overlay=0:0:eof_action=repeat:format=auto[out]")
        encoder=video_encoder()
        options=["-preset","p4","-cq","19","-b:v","0"] if encoder=="h264_nvenc" else ["-preset","fast","-crf","18"]
        command=["ffmpeg","-nostdin","-v","error","-y","-progress","pipe:1","-nostats",
                 "-i",str(video),"-f","concat","-safe","1","-i",str(root/"list.txt"),
                 "-filter_complex",filt,"-map","[out]","-map",f"0:a:{track}?",
                 "-c:a",audio_codec,"-c:v",encoder,*options,"-pix_fmt","yuv420p",
                 "-t",str(duration),"-movflags","+faststart","-f","mp4",str(out)]
        encode_progress(command,duration,progress or (lambda percent,detail:None))
