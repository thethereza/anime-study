#!/usr/bin/env python3
"""Produce a private-data-free showcase using original art and the real renderer."""
from pathlib import Path
import math
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image,ImageDraw,ImageFont
from expanded import ExpandedLayout
from render import fontpath

ROOT=Path(__file__).resolve().parents[1]


def scene():
    im=Image.new('RGB',(1280,720));d=ImageDraw.Draw(im)
    for y in range(720):
        t=min(y/610,1)
        a,b=(30,47,88),(249,167,134)
        d.line((0,y,1279,y),fill=tuple(round(a[i]*(1-t)+b[i]*t) for i in range(3)))
    d.ellipse((846,158,1024,336),fill='#ffd6a3')
    for x,y,r in [(100,95,2),(236,143,2),(690,60,2),(1130,100,2),(740,140,1)]:d.ellipse((x-r,y-r,x+r,y+r),fill='#e1e4ed')
    d.polygon([(0,360),(150,280),(300,385),(480,252),(700,380),(970,285),(1280,365),(1280,620),(0,620)],fill='#786886')
    d.polygon([(0,440),(220,385),(410,450),(600,340),(820,448),(1050,380),(1280,435),(1280,620),(0,620)],fill='#4b586e')
    # A quiet platform, rails and lit station windows.
    d.rectangle((0,485,1280,720),fill='#263c4f')
    d.polygon([(0,545),(1280,505),(1280,720),(0,720)],fill='#43546a')
    d.polygon([(0,598),(1280,548),(1280,566),(0,620)],fill='#d0aa8c')
    for y in (650,680):d.line((0,y,1280,y-48),fill='#192b3e',width=8)
    for x in range(0,1280,65):d.line((x,654-x*.037,x+18,690-x*.037),fill='#9a8a8e',width=5)
    d.rectangle((70,292,326,500),fill='#35475b')
    d.polygon([(38,294),(355,294),(314,262),(92,262)],fill='#1c3143')
    for x in (99,188):
        d.rounded_rectangle((x,325,x+71,415),radius=3,fill='#efd19d')
        d.line((x+35,325,x+35,415),fill='#6f6370',width=4)
    d.rectangle((99,439,294,470),fill='#a4cfca')
    face=ImageFont.truetype(fontpath('DejaVu Sans:style=Bold'),19)
    d.text((196,453),'HOSHIZORA',font=face,anchor='mm',fill='#24394a')
    # Bench and a pair of original simplified characters.
    d.rounded_rectangle((820,465,1160,485),radius=5,fill='#b07867')
    d.rectangle((837,485,850,565),fill='#263749');d.rectangle((1125,485,1138,555),fill='#263749')
    d.rounded_rectangle((823,408,1158,447),radius=5,fill='#c09074')
    for x in (845,1130):d.line((x,410,x,483),fill='#263749',width=8)
    # Standing character, coat, hair and face: artwork is entirely procedural.
    d.polygon([(570,387),(625,379),(669,446),(642,539),(550,539),(550,432)],fill='#729b9e')
    d.polygon([(560,532),(596,534),(591,610),(564,610)],fill='#243449')
    d.polygon([(606,531),(638,531),(655,610),(625,610)],fill='#243449')
    d.ellipse((552,605,595,620),fill='#202d40');d.ellipse((620,605,665,620),fill='#202d40')
    d.ellipse((563,309,640,395),fill='#f2c3a7')
    d.pieslice((555,296,648,390),180,360,fill='#202b40')
    d.polygon([(556,337),(568,309),(635,314),(647,359),(628,336),(618,349),(606,331),(590,352),(578,334),(565,366)],fill='#202b40')
    d.line((584,363,590,363),fill='#39414e',width=3);d.line((613,363,619,363),fill='#39414e',width=3)
    d.arc((591,371,613,387),5,170,fill='#ad7773',width=2)
    d.polygon([(577,388),(596,405),(610,391),(622,418),(581,421)],fill='#e9c8ab')
    d.line((566,426,528,486),fill='#729b9e',width=24);d.ellipse((517,476,539,498),fill='#f2c3a7')
    # Seated companion.
    d.polygon([(927,393),(981,395),(1007,478),(967,511),(903,480)],fill='#b98498')
    d.polygon([(918,477),(951,481),(936,557),(902,557)],fill='#304257')
    d.polygon([(956,479),(985,483),(1014,551),(982,560)],fill='#304257')
    d.ellipse((912,326,984,402),fill='#edbca5')
    d.pieslice((902,312,995,406),175,365,fill='#49384b')
    d.polygon([(906,347),(924,328),(980,333),(992,380),(974,352),(958,363),(941,343),(929,367),(912,391)],fill='#49384b')
    d.line((932,370,938,370),fill='#39414e',width=3);d.line((958,370,964,370),fill='#39414e',width=3)
    # A foreground cherry branch, petals and a readable source subtitle.
    d.line((0,50,290,122,420,188),fill='#342c42',width=14)
    for x,y in [(63,73),(132,88),(211,107),(293,133),(365,166),(229,80),(322,114)]:
        for j in range(5):
            px=x+math.cos(j*math.tau/5)*15;py=y+math.sin(j*math.tau/5)*15
            d.ellipse((px-11,py-9,px+11,py+9),fill='#eab9c5')
        d.ellipse((x-3,y-3,x+3,y+3),fill='#f4d99f')
    subtitle=ImageFont.truetype(fontpath('DejaVu Sans:style=Bold'),34)
    d.text((640,674),'Are you okay now?',anchor='mm',font=subtitle,fill='white',stroke_width=3,stroke_fill='#152638')
    return im


def main():
    out=ROOT/'docs/images';out.mkdir(parents=True,exist_ok=True)
    source=scene();layout=ExpandedLayout(1280,720)
    cue=dict(id=1,start=.5,end=3.25,ja='もう大丈夫？',english='Are you okay now?',groups=[
        dict(ja='もう',romaji='mō',gloss='now'),dict(ja='大丈夫？',romaji='daijōbu?',gloss='okay?')],
        word_analysis=dict(words=[dict(ja='もう',reading='mō',meaning='now / already',group=1),
            dict(ja='大丈夫',reading='daijōbu',meaning='okay / all right',group=2)],
            forms=[dict(reading='daijōbu?',meaning='Rising intonation makes this a question.')],
            roles=['time / context','state / question'],warning=''))
    panel=layout.panel(cue,layout.pages(cue)[0]);panel.alpha_composite(source.convert('RGBA'),(0,0))
    panel.convert('RGB').save(out/'output-expanded.png')
    source.save(out/'source-scene.png')
    print('Wrote original source artwork and actual expanded-renderer output.')


if __name__=='__main__':main()
