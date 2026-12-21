"""Generate the image card (attack-chain diagram or key-facts tiles) with Pillow."""
import io

from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 720
BOLD = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
        "DejaVuSans-Bold.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "arialbd.ttf"]
REG = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf",
       "DejaVuSans.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf", "arial.ttf"]

CAT_COLORS = {"Breach": (239, 68, 68), "Ransomware": (249, 115, 22), "Vulnerability": (245, 158, 11),
              "Malware": (168, 85, 247), "Scam": (236, 72, 153), "Outage": (96, 165, 250),
              "Arrest": (34, 197, 94), "Other": (148, 163, 184)}
STATUS_COLORS = {"Ongoing": (239, 68, 68), "Contained": (245, 158, 11), "Patched": (34, 197, 94),
                 "Unknown": (148, 163, 184)}


def _font(size: int, bold: bool = True):
    for path in (BOLD if bold else REG):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _wrap(draw, text, font, max_w):
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial, font=font) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _pill(draw, xy, text, color, font, text_color=(255, 255, 255)):
    x, y = xy
    w = draw.textlength(text, font=font) + 36
    h = font.size + 18
    draw.rounded_rectangle([x, y, x + w, y + h], radius=h // 2, fill=color)
    draw.text((x + 18, y + 8), text, font=font, fill=text_color)
    return w


def render(story: dict, update: bool = False, badge: str | None = None) -> bytes:
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):  # vertical gradient
        t = y / H
        d.line([(0, y), (W, y)], fill=(int(10 + 12 * t), int(14 + 16 * t), int(26 + 26 * t)))
    for x in range(0, W, 48):  # faint grid
        d.line([(x, 0), (x, H)], fill=(24, 32, 54), width=1)
    for y in range(0, H, 48):
        d.line([(0, y), (W, y)], fill=(24, 32, 54), width=1)

    cat_c = CAT_COLORS.get(story["category"], CAT_COLORS["Other"])
    d.rectangle([0, 0, 14, H], fill=cat_c)

    d.text((60, 44), "CYBER SECURITY STORIES", font=_font(24), fill=(148, 163, 184))
    px = 1220
    pf = _font(22)
    label = story["category"].upper()
    pw = d.textlength(label, font=pf) + 36
    _pill(d, (px - pw, 36), label, cat_c, pf)
    badge_text = badge or ("UPDATE" if update else None)
    if badge_text:
        uw = d.textlength(badge_text, font=pf) + 36
        _pill(d, (px - pw - uw - 14, 36), badge_text, (59, 130, 246), pf)

    # headline: shrink until it fits in 3 lines
    size, lines = 60, []
    while size >= 38:
        hf = _font(size)
        lines = _wrap(d, story["headline"], hf, 1150)
        if len(lines) <= 3:
            break
        size -= 4
    y = 120
    for ln in lines[:3]:
        d.text((60, y), ln, font=hf, fill=(248, 250, 252))
        y += int(size * 1.25)

    # body: attack chain or key facts
    top = 420
    steps, facts = story.get("chain_steps"), story.get("key_facts") or []
    if steps:
        d.text((60, top - 46), "HOW IT HAPPENED", font=_font(22), fill=cat_c)
        n = len(steps)
        gap = 44
        bw = (1160 - gap * (n - 1)) / n
        sf, nf = _font(23), _font(20)
        for i, step in enumerate(steps):
            x0 = 60 + i * (bw + gap)
            d.rounded_rectangle([x0, top, x0 + bw, top + 150], radius=16, fill=(30, 41, 70), outline=cat_c, width=2)
            d.ellipse([x0 + 14, top + 14, x0 + 48, top + 48], fill=cat_c)
            d.text((x0 + 31, top + 31), str(i + 1), font=nf, fill=(15, 23, 42), anchor="mm")
            ty = top + 62
            for ln in _wrap(d, step, sf, bw - 28)[:3]:
                d.text((x0 + 14, ty), ln, font=sf, fill=(226, 232, 240))
                ty += 30
            if i < n - 1:
                ax = x0 + bw + 8
                ay = top + 75
                d.polygon([(ax, ay - 14), (ax + gap - 16, ay), (ax, ay + 14)], fill=cat_c)
    elif facts:
        d.text((60, top - 46), "KEY FACTS", font=_font(22), fill=cat_c)
        n = len(facts)
        gap = 28
        bw = (1160 - gap * (n - 1)) / n
        ff = _font(28)
        for i, fact in enumerate(facts):
            x0 = 60 + i * (bw + gap)
            d.rounded_rectangle([x0, top, x0 + bw, top + 150], radius=16, fill=(30, 41, 70), outline=cat_c, width=2)
            ty = top + 24
            for ln in _wrap(d, fact, ff, bw - 36)[:3]:
                d.text((x0 + 18, ty), ln, font=ff, fill=(226, 232, 240))
                ty += 38

    # footer
    sc = STATUS_COLORS.get(story["status"], STATUS_COLORS["Unknown"])
    shown = story.get("status_label") or ("Developing" if story["status"] == "Unknown" else story["status"])
    label = "STATUS: " + shown.upper()
    _pill(d, (60, 630), label, sc, _font(24), text_color=(15, 23, 42))
    hf2 = _font(26)
    handle = "@cybersecuritystories"
    d.text((1220 - d.textlength(handle, font=hf2), 640), handle, font=hf2, fill=(148, 163, 184))

    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def render_stats(counts: dict, total: int, top: list[str], title: str) -> bytes:
    """Weekly infographic: bars per category + top headlines."""
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=(int(10 + 12 * t), int(14 + 16 * t), int(26 + 26 * t)))
    d.rectangle([0, 0, 14, H], fill=(59, 130, 246))
    d.text((60, 44), "CYBER SECURITY STORIES", font=_font(24), fill=(148, 163, 184))
    d.text((60, 90), title, font=_font(50), fill=(248, 250, 252))
    d.text((60, 160), f"{total} stories covered", font=_font(30, False), fill=(148, 163, 184))

    cats = sorted(counts.items(), key=lambda kv: -kv[1])[:6]
    mx = max([v for _, v in cats] or [1])
    y = 230
    for name, n in cats:
        color = CAT_COLORS.get(name, CAT_COLORS["Other"])
        d.text((60, y + 4), name, font=_font(26), fill=(226, 232, 240))
        bw = int(480 * n / mx)
        d.rounded_rectangle([290, y, 290 + max(bw, 12), y + 40], radius=10, fill=color)
        d.text((290 + max(bw, 12) + 14, y + 4), str(n), font=_font(26), fill=(248, 250, 252))
        y += 62

    d.text((860, 230), "TOP STORIES", font=_font(24), fill=(59, 130, 246))
    ty = 276
    sf = _font(24, False)
    for i, head in enumerate(top[:3], 1):
        for j, ln in enumerate(_wrap(d, head, sf, 360)[:4]):
            d.text((860, ty), (f"{i}. " if j == 0 else "    ") + ln, font=sf, fill=(226, 232, 240))
            ty += 30
        ty += 18
    hf = _font(26)
    handle = "@cybersecuritystories"
    d.text((1220 - d.textlength(handle, font=hf), 660), handle, font=hf, fill=(148, 163, 184))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()
