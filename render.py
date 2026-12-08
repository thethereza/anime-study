"""Lay out the four layers and encode a video with a dedicated study band."""

from functools import lru_cache
import os
import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from media import probe, read, encode_progress

BG = "#14212c"
WHITE = "#fff9eb"
MINT = "#8de5d3"
MUTED = "#c8d5df"


def fontpath(name):
    path = subprocess.check_output(["fc-match", "-f", "%{file}", name], text=True)
    if not Path(path).is_file():
        raise ValueError("Install Noto Sans CJK JP or pass --font and --latin")
    return path


def wrap(text, font, limit):
    lines = []
    for word in text.split():
        if font.getlength(word) > limit:
            raise ValueError(f"Phrase exceeds panel width: {word}")
        if lines and font.getlength(lines[-1] + " " + word) <= limit:
            lines[-1] += " " + word
        else:
            lines.append(word)
    return lines


class Layout:
    def __init__(self, width, jp, latin, show_japanese=True, style="band"):
        self.show_japanese = show_japanese
        self.style = style
        self.width = width
        self.fonts = [
            ImageFont.truetype(p, round(s * width / 960))
            for p, s in [(jp, 30), (latin, 20), (latin, 21), (latin, 25)]
        ]
        self.unit = width / 960

    def arrange(self, cue):
        rows = [[]]
        widths = [0]
        gap = round(26 * self.unit)
        limit = self.width - round(72 * self.unit)
        for g in cue["groups"]:
            texts = [g["ja"], g["romaji"], g["gloss"]]
            first = 0 if self.show_japanese else 1
            w = max(f.getlength(t) for f, t in zip(self.fonts[first:3], texts[first:]))
            if w > limit:
                raise ValueError(f"Shorten group in cue {cue['id']}")
            if rows[-1] and widths[-1] + gap + w > limit:
                rows.append([])
                widths.append(0)
            if rows[-1]:
                widths[-1] += gap
            rows[-1].append((w, texts))
            widths[-1] += w
        english = wrap(cue["english"], self.fonts[-1], limit)
        if len(rows) > 2 or len(english) > 2:
            raise ValueError(f"Split cue {cue['id']} for readability")
        return rows, widths, english

    def panel(self, plan, nrows, nlines):
        u = self.unit
        first = 0 if self.show_japanese else 1
        pitches = [34, 24, 25][first:]
        row_height = sum(pitches) + 3
        height = 2 * round((8 + nrows * row_height + nlines * 30 + 4) * u / 2)
        outlined = self.style == "outline"
        im = Image.new("RGBA", (self.width, height), (0, 0, 0, 0) if outlined else BG)
        if plan is None:
            return im
        rows, widths, english = plan
        draw = ImageDraw.Draw(im)
        def label(x, y, text, font, color):
            draw.text((x, y), text, font=font, anchor="mm",
                      fill="black" if outlined else color,
                      stroke_width=max(1,round(2*u)) if outlined else 0,
                      stroke_fill="white" if outlined else None)

        for n, (row, total) in enumerate(zip(rows, widths)):
            x = (self.width-total)/2
            for w, texts in row:
                y = (5 + (n + nrows-len(rows)) * row_height) * u
                for text, font, color, pitch in zip(texts[first:], self.fonts[first:3],
                                                    [WHITE,MINT,MUTED][first:], pitches):
                    label(x+w/2, y+pitch*u/2, text, font, color)
                    y += pitch*u
                x += w+26*u
        for n, text in enumerate(english):
            label(self.width/2, (8+nrows*row_height+30*(n+.5))*u, text, self.fonts[-1], WHITE)
        return im


@lru_cache(maxsize=3)
def video_encoder(preference=None):
    preference = preference or os.environ.get("ANIME_VIDEO_ENCODER", "libx264")
    if preference not in {"libx264", "h264_nvenc", "auto"}:
        raise ValueError("Choose auto, h264_nvenc, or libx264 as the video encoder")
    if preference == "libx264":
        return preference
    try:
        tested = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=s=256x144:r=1",
             "-frames:v", "1", "-c:v", "h264_nvenc", "-f", "null", "-"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
        )
        if tested.returncode == 0:
            return "h264_nvenc"
    except (OSError, subprocess.TimeoutExpired):
        pass
    if preference == "h264_nvenc":
        raise ValueError("NVENC could not initialize on the selected GPU")
    return "libx264"


def render(video, cues, out, width=960, jp=None, latin=None, trim=0, track=0, show_japanese=True, style="band", bottom_offset=0, english_only_ids=(), progress=None, warnings=None):
    from annotate import validate

    validate(cues, cues, english_only_ids=english_only_ids)
    if style == "expanded":
        if trim or bottom_offset:
            raise ValueError("Expanded layout preserves the complete picture; use no trim or offset")
        from expanded import render_expanded
        return render_expanded(video,cues,out,width,latin,track,progress,warnings)
    if width < 480 or width % 2 or not 0 <= trim < 0.5:
        raise ValueError("Use even width >=480, trim in [0,.5)")
    if style not in ("band","outline") or bottom_offset < 0 or (bottom_offset and style != "outline"):
        raise ValueError("Bottom offset requires outline style and a nonnegative pixel count")
    source_width, h, duration = probe(video)
    if cues[-1]["end"] > duration + 0.05:
        raise ValueError("Cue exceeds video")
    layout = Layout(
        width, jp or fontpath("Noto Sans CJK JP"), latin or fontpath("DejaVu Sans"), show_japanese, style
    )
    plans = [layout.arrange(c) for c in cues]
    nrows = max(len(p[0]) for p in plans)
    nlines = max(len(p[2]) for p in plans)
    with tempfile.TemporaryDirectory() as temp:
        d = Path(temp)
        panel = layout.panel(None, nrows, nlines)
        panel.save(d / "blank.png")
        manifest = []
        cursor = 0

        def add(file, seconds):
            if seconds > 0:
                manifest.extend([f"file '{file}'", f"duration {seconds:.6f}"])

        for i, (cue, plan) in enumerate(zip(cues, plans)):
            add("blank.png", cue["start"] - cursor)
            file = f"cue{i}.png"
            layout.panel(plan, nrows, nlines).save(d / file)
            add(file, cue["end"] - cue["start"])
            cursor = cue["end"]
        add("blank.png", duration - cursor)
        manifest.append("file 'blank.png'")
        (d / "list.txt").write_text("\n".join(manifest) + "\n")
        vh = 2 * int(h * (1 - trim) / 2)
        base = f"[0:v:0]crop=iw:{vh}:0:0,scale={width}:-2,setsar=1"
        if style == "band":
            base += f",pad=iw:ih+{panel.height}:0:0"
        elif panel.height + bottom_offset > round(vh * width / source_width):
            raise ValueError("Text and bottom offset exceed picture height")
        filters = base + f"[v];[v][1:v]overlay=0:H-h-{bottom_offset}:eof_action=repeat"
        tmp = d / "encoded.mp4"
        encoder = video_encoder()
        encoder_options = (["-preset", "p4", "-cq", "19", "-b:v", "0"] if encoder == "h264_nvenc"
                           else ["-crf", "19"])
        command = [
                "ffmpeg", "-nostdin", "-progress", "pipe:1", "-nostats",
                "-v",
                "error",
                "-y",
                "-i",
                video,
                "-f",
                "concat",
                "-safe",
                "1",
                "-i",
                str(d / "list.txt"),
                "-filter_complex",
                filters,
                "-map",
                f"0:a:{track}?",
                "-c:a",
                "aac",
                "-c:v",
                encoder,
                *encoder_options,
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(tmp),
            ]
        encode_progress(command, duration, progress or (lambda percent, detail: None))
        shutil.copyfile(tmp, out)


def display_options(parser):
    parser.add_argument("--hide-japanese", action="store_true", help="Show only romaji, glosses and natural English")
    parser.add_argument("--style", choices=["expanded","band","outline"], default="band")
    parser.add_argument("--bottom-offset", type=int, default=0, help="Raise outlined captions by this many output pixels")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("video")
    p.add_argument("study")
    p.add_argument("out")
    p.add_argument("--width", type=int)
    p.add_argument("--font")
    p.add_argument("--latin")
    p.add_argument("--trim-bottom", type=float, default=0)
    p.add_argument("--track", type=int, default=0)
    display_options(p)
    a = p.parse_args()
    render(
        a.video, read(a.study), a.out, a.width or (1920 if a.style=="expanded" else 960), a.font, a.latin, a.trim_bottom, a.track, not a.hide_japanese, a.style, a.bottom_offset
    )
