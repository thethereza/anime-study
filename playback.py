"""Media details and seekable browser preview streams."""
from functools import lru_cache
import json
import math
import subprocess


def details(path):
    stat = path.stat()
    return cached_details(path, stat.st_size, stat.st_mtime_ns)


@lru_cache(maxsize=512)
def cached_details(path, size, modified):
    try:
        raw = subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
            stderr=subprocess.DEVNULL, timeout=6,
        )
        info = json.loads(raw)
        video = next(s for s in info["streams"] if s["codec_type"] == "video"
                     and not s.get("disposition", {}).get("attached_pic"))
        duration = float(info["format"]["duration"])
        if not math.isfinite(duration) or duration <= 0:
            return None
    except (OSError, ValueError, KeyError, StopIteration, subprocess.SubprocessError):
        return None
    tracks = []
    for stream in info["streams"]:
        if stream["codec_type"] == "audio":
            tags = stream.get("tags", {})
            labels = [tags.get("language"), tags.get("title")]
            tracks.append({"index": len(tracks), "label": " · ".join(filter(None, labels)),
                           "japanese": tags.get("language", "").lower() in {"jpn", "ja", "japanese"}})
    default_track = next((t["index"] for t in tracks if t["japanese"]), 0)
    width, height = video["width"], video["height"]
    rotation = next((s.get("rotation", 0) for s in video.get("side_data_list", []) if "rotation" in s), 0)
    if rotation % 180:
        width, height = height, width
    return dict(duration=duration, width=width, height=height, tracks=tracks,
                default_track=default_track)


def stream_video(video, track, start):
    """Emit short MP4 fragments. A new request starts playback at a new offset."""
    args = [
        "ffmpeg", "-nostdin", "-v", "error", "-ss", str(start), "-re",
        "-i", str(video), "-map", "0:V:0", "-map", f"0:a:{track}",
        "-vf", "scale=min(960\\,iw):-2", "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
        "-pix_fmt", "yuv420p", "-force_key_frames", "expr:gte(t,n_forced*1)",
        "-c:a", "aac", "-ac", "2", "-movflags", "+frag_keyframe+empty_moov+default_base_moof",
        "-f", "mp4", "pipe:1",
    ]
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as child:
        try:
            while chunk := child.stdout.read1(65536):
                yield chunk
        finally:
            if child.poll() is None:
                child.kill()
