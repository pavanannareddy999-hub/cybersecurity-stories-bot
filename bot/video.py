"""Weekly vertical video (1080x1920): intro, top stories, outro. Narrated with edge-tts when reachable,
otherwise silent. Needs ffmpeg."""
import asyncio
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from .config import env
from .imagecard import CAT_COLORS, STATUS_COLORS, _font, _pill, _wrap

VW, VH = 1080, 1920
VOICE = env("TTS_VOICE") or "en-IN-NeerjaNeural"


def _base() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (VW, VH))
    d = ImageDraw.Draw(img)
    for y in range(VH):
        t = y / VH
        d.line([(0, y), (VW, y)], fill=(int(10 + 12 * t), int(14 + 16 * t), int(26 + 26 * t)))
    d.rectangle([0, 0, VW, 14], fill=(59, 130, 246))
    return img, d


def _centered(d, text, font, y, fill, max_w=900, line_gap=1.3):
    for ln in _wrap(d, text, font, max_w):
        d.text(((VW - d.textlength(ln, font=font)) / 2, y), ln, font=font, fill=fill)
        y += int(font.size * line_gap)
    return y


def slide_intro(n: int) -> Image.Image:
    img, d = _base()
    y = _centered(d, "CYBER SECURITY STORIES", _font(40), 520, (148, 163, 184))
    y = _centered(d, "This week in cybersecurity", _font(84), y + 40, (248, 250, 252))
    _centered(d, f"Top {n} stories explained simply", _font(44, False), y + 40, (148, 163, 184))
    return img


def slide_story(i: int, h: dict) -> Image.Image:
    img, d = _base()
    color = CAT_COLORS.get(h.get("category", "Other"), CAT_COLORS["Other"])
    d.text((80, 150), f"STORY {i}", font=_font(40), fill=(148, 163, 184))
    _pill(d, (80, 230), str(h.get("category", "Other")).upper(), color, _font(36))
    y = 380
    hf = _font(72)
    for ln in _wrap(d, h["headline"], hf, 920)[:5]:
        d.text((80, y), ln, font=hf, fill=(248, 250, 252))
        y += 92
    y += 40
    bf = _font(42, False)
    for ln in _wrap(d, h["simple"], bf, 920)[:9]:
        d.text((80, y), ln, font=bf, fill=(203, 213, 225))
        y += 58
    st = h.get("status_label") or ("Developing" if h.get("status") == "Unknown" else h.get("status", ""))
    _pill(d, (80, 1680), "STATUS: " + str(st).upper(), STATUS_COLORS.get(h.get("status"), STATUS_COLORS["Unknown"]),
          _font(36), text_color=(15, 23, 42))
    return img


def slide_outro() -> Image.Image:
    img, d = _base()
    y = _centered(d, "Follow for daily cyber stories", _font(76), 640, (248, 250, 252))
    y = _centered(d, "@cybersecuritystories", _font(60), y + 50, (59, 130, 246))
    _centered(d, "Educational awareness only", _font(38, False), y + 50, (148, 163, 184))
    return img


def _tts(text: str, path: Path) -> bool:
    try:
        import edge_tts

        async def go():
            await edge_tts.Communicate(text, VOICE).save(str(path))
        asyncio.run(asyncio.wait_for(go(), timeout=60))
        return path.exists() and path.stat().st_size > 1000
    except Exception:  # noqa: BLE001 - narration is optional
        return False


def _duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout.strip()
    return float(out)


def _run(cmd: list[str]) -> None:
    subprocess.run(cmd, capture_output=True, check=True)


def build(items: list[dict], out_path: Path, tts=_tts) -> Path | None:
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe") or not items:
        return None
    slides = [(slide_intro(len(items)), "This week in cybersecurity. Here are the top stories, explained simply.")]
    for i, h in enumerate(items, 1):
        slides.append((slide_story(i, h), f"Story {i}. {h['headline']}. {h['simple']}"))
    slides.append((slide_outro(), "Follow Cyber Security Stories for daily explainers. Stay safe online."))

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        clips = []
        for n, (img, narration) in enumerate(slides):
            png, mp3, clip = td / f"s{n}.png", td / f"s{n}.mp3", td / f"c{n}.mp4"
            img.save(png)
            has_audio = tts(narration, mp3)
            dur = (_duration(mp3) + 0.8) if has_audio else max(4.0, len(narration.split()) / 2.6)
            audio_in = ["-i", str(mp3)] if has_audio else ["-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono"]
            vf = f"fade=t=in:st=0:d=0.4,fade=t=out:st={dur - 0.4:.2f}:d=0.4,format=yuv420p"
            _run(["ffmpeg", "-y", "-loop", "1", "-framerate", "24", "-i", str(png), *audio_in, "-t", f"{dur:.2f}",
                  "-vf", vf, "-r", "24", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                  "-c:a", "aac", "-ar", "24000", "-ac", "1", "-shortest", str(clip)])
            clips.append(clip)
        lst = td / "list.txt"
        lst.write_text("".join(f"file '{c}'\n" for c in clips))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        _run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
              "-movflags", "+faststart", str(out_path)])
    return out_path
