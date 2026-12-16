# =============================================================================
# === backend/apps/organizations/logo.py ===
# =============================================================================
"""
G33-1 (16 Des 2026) — the company logo: whatever HR uploads becomes one small, clean PNG.

normalize(raw) opens the picture (PNG, JPG or WEBP only: never SVG, which can carry scripts), turns it upright,
cuts away an empty transparent border, shrinks it to MAX_SIDE and writes a NEW PNG. Nothing of the uploaded file
itself is kept (no metadata, no hidden payload). A picture we cannot use raises LogoError with a sentence for HR.

data_url(org) is how the logo reaches the browser: inside the normal logged-in answers (organizations/mine/ and the
slips), because an <img> cannot send the login token and uploads are never public. It is small (about 200 KB at
most), and a missing file only means "no logo": a slip must always print.
"""
import base64
import io
import logging

from PIL import Image, ImageOps

log = logging.getLogger(__name__)

MAX_UPLOAD = 5 * 1024 * 1024            # what HR may send
MAX_PIXELS = 25_000_000                 # checked before the picture is unpacked into memory
MIN_SIDE, MAX_SIDE = 64, 480            # longest side; 480 px is sharp at 25 mm on paper
MAX_STORED = 200 * 1024                 # above this: 256 colours, which no logo notices
FORMATS = ("PNG", "JPEG", "WEBP")


class LogoError(ValueError):
    """A logo that can't be used; the message is for HR."""


def normalize(raw):
    if not raw:
        raise LogoError("File logo kosong. Pilih file lain.")
    if len(raw) > MAX_UPLOAD:
        raise LogoError("File logo lebih dari 5 MB. Pilih gambar yang lebih kecil.")
    try:
        img = Image.open(io.BytesIO(raw), formats=FORMATS)
        pixels = img.width * img.height
    except Exception:
        raise LogoError("File ini bukan gambar PNG, JPG atau WEBP.") from None
    if pixels > MAX_PIXELS:
        raise LogoError("Ukuran gambar terlalu besar. Kecilkan dulu, mis. 1000 x 1000 piksel.")
    try:
        img.draft("RGB", (2 * MAX_SIDE, 2 * MAX_SIDE))      # a big JPG is unpacked small: less memory, same result
        img = ImageOps.exif_transpose(img)
        see_through = "A" in img.getbands() or "transparency" in img.info
        img = img.convert("RGBA" if see_through else "RGB")
    except Exception:
        raise LogoError("Gambar ini rusak atau tidak lengkap. Pilih file lain.") from None
    if see_through:
        box = img.getchannel("A").getbbox()
        if box is None:
            raise LogoError("Gambar ini kosong (transparan semua). Pilih file lain.")
        img = img.crop(box)
    if max(img.size) < MIN_SIDE:
        raise LogoError(f"Logo terlalu kecil dan akan buram. Pakai gambar paling sedikit {MIN_SIDE} piksel.")
    img.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    img.info.clear()
    data = _png(img)
    if len(data) > MAX_STORED:
        data = _png(img.quantize(256, method=Image.Quantize.FASTOCTREE))
    return data


def _png(img):
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()


def data_url(organization):
    if not organization.logo:
        return None
    try:
        with organization.logo.storage.open(organization.logo.name, "rb") as f:
            return "data:image/png;base64," + base64.b64encode(f.read()).decode("ascii")
    except OSError:
        log.warning("Logo file missing for organization %s: %s", organization.pk, organization.logo.name)
        return None
