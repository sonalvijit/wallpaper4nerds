"""Launch the InstaFetch application from the repository root.

Usage: py server.py
Configuration is read from instafetch/.env before the app is imported.
"""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parent
APP_DIR = ROOT_DIR / "instafetch"
ENV_FILE = APP_DIR / ".env"
VENV_PYTHON = APP_DIR / ".venv" / "Scripts" / "python.exe"


def exif_text_segment(title: str, comment: str) -> bytes:
    """Build a JPEG EXIF APP1 segment containing Windows Title/Comment tags."""
    fields = [
        (0x9C9B, title.encode("utf-16le") + b"\0\0"),  # XPTitle
        (0x9C9C, comment.encode("utf-16le") + b"\0\0"),  # XPComment
    ]
    ifd_offset = 8
    data_offset = ifd_offset + 2 + len(fields) * 12 + 4
    entries = []
    extra = bytearray()
    for tag, value in fields:
        entries.append(struct.pack("<HHII", tag, 1, len(value), data_offset + len(extra)))
        extra.extend(value)

    tiff = bytearray(b"II" + struct.pack("<HI", 42, ifd_offset))
    tiff.extend(struct.pack("<H", len(fields)))
    tiff.extend(b"".join(entries))
    tiff.extend(struct.pack("<I", 0))  # no next IFD
    tiff.extend(extra)
    payload = b"Exif\0\0" + tiff
    segment_length = len(payload) + 2
    if segment_length > 65535:
        raise ValueError("EXIF metadata is too long for a JPEG file.")
    return b"\xff\xe1" + struct.pack(">H", segment_length) + payload


def write_jpeg_metadata(path: Path, text: str) -> None:
    """Set JPEG Title and Comment tags, replacing any existing EXIF APP1 block."""
    data = path.read_bytes()
    if not data.startswith(b"\xff\xd8"):
        return

    new_exif = exif_text_segment(text, text)
    chunks = [data[:2], new_exif]
    position = 2
    while position < len(data):
        marker_start = position
        if data[position] != 0xFF:
            chunks.append(data[position:])
            break
        while position < len(data) and data[position] == 0xFF:
            position += 1
        if position >= len(data):
            chunks.append(data[marker_start:])
            break
        marker = data[position]
        position += 1
        if marker == 0xDA:  # Start of image data: the remaining bytes are opaque.
            chunks.append(data[marker_start:])
            break
        if marker in (0xD8, 0xD9, 0x01) or 0xD0 <= marker <= 0xD7:
            chunks.append(data[marker_start:position])
            continue
        if position + 2 > len(data):
            chunks.append(data[marker_start:])
            break
        segment_length = struct.unpack(">H", data[position:position + 2])[0]
        end = position + segment_length
        if segment_length < 2 or end > len(data):
            chunks.append(data[marker_start:])
            break
        segment = data[marker_start:end]
        is_existing_exif = marker == 0xE1 and data[position + 2:end].startswith(b"Exif\0\0")
        if not is_existing_exif:
            chunks.append(segment)
        position = end

    temporary = path.with_name(path.name + ".metadata-tmp")
    temporary.write_bytes(b"".join(chunks))
    os.replace(temporary, path)


def enable_large_preview(app) -> None:
    """Add a same-page, full-size image dialog to completed download previews."""
    from flask import request

    enhancement = """
<style>
#instafetch-image-viewer{width:min(96vw,1500px);height:min(94vh,1000px);max-width:none;max-height:none;padding:48px 16px 16px;border:0;border-radius:12px;background:transparent;color:#fff}
#instafetch-image-viewer::backdrop{background:rgba(5,8,15,.28);backdrop-filter:blur(14px) brightness(.72);-webkit-backdrop-filter:blur(14px) brightness(.72)}
#instafetch-image-viewer img{display:block;width:100%;height:100%;object-fit:contain}
#instafetch-image-close{position:absolute;right:10px;top:8px;border:0;border-radius:8px;background:#fff;color:#172033;padding:7px 12px;font-size:18px;cursor:pointer}
.media-preview.image-can-open{cursor:zoom-in}
</style>
<dialog id="instafetch-image-viewer" aria-label="Image preview"><button id="instafetch-image-close" type="button" aria-label="Close image preview">×</button><img alt=""></dialog>
<script>
(()=>{const dialog=document.getElementById('instafetch-image-viewer'),large=dialog.querySelector('img');
document.addEventListener('click',event=>{const thumb=event.target.closest('.media-preview');if(!thumb||thumb.tagName!=='IMG')return;event.preventDefault();large.src=thumb.currentSrc||thumb.src;large.alt=thumb.alt||'';dialog.showModal()});
document.getElementById('instafetch-image-close').addEventListener('click',()=>dialog.close());
dialog.addEventListener('click',event=>{if(event.target===dialog)dialog.close()});
const urlInput=document.getElementById('url'),fetchButton=document.getElementById('start');
if(urlInput&&fetchButton){urlInput.addEventListener('paste',()=>setTimeout(()=>{if(urlInput.value.trim()&&!fetchButton.disabled)fetchButton.click()},80))}
const signOutForm=[...document.querySelectorAll('.topbar form')].find(form=>/sign\s*out/i.test(form.innerText||''));
if(signOutForm)signOutForm.remove();
})();
</script>
"""

    @app.after_request
    def add_image_viewer(response):
        if request.path == "/" and response.mimetype == "text/html":
            page = response.get_data(as_text=True)
            if "</body>" in page:
                response.set_data(page.replace("</body>", enhancement + "</body>", 1))
        return response


def enable_download_metadata() -> None:
    """Attach the source URL and post author to each downloaded JPEG."""
    from downloader.instaloader_engine import InstaloaderEngine
    from downloader.validators import validate_instagram_url

    def download_with_metadata(self, url, destination, progress):
        import instaloader

        canonical_url = validate_instagram_url(url)
        shortcode = canonical_url.rstrip("/").split("/")[-1]
        progress("Connecting to Instagram using Instaloader…")
        loader = instaloader.Instaloader(
            dirname_pattern=str(destination / "{target}"),
            filename_pattern="{date_utc}_UTC",
            download_pictures=True,
            download_videos=True,
            download_video_thumbnails=False,
            download_geotags=False,
            download_comments=False,
            save_metadata=False,
            compress_json=False,
            post_metadata_txt_pattern="",
        )
        progress("Retrieving post metadata…")
        post = instaloader.Post.from_shortcode(loader.context, shortcode)
        author = getattr(post, "owner_username", "")
        metadata = f"Original Post: {canonical_url} Author: @{author}" if author else f"Original Post: {canonical_url}"
        progress("Downloading permitted media…")
        loader.download_post(post, target=shortcode)

        files = [path for path in destination.rglob("*") if path.is_file()]
        if not files:
            raise RuntimeError("No media files were returned.")
        for path in files:
            if path.suffix.lower() in (".jpg", ".jpeg"):
                write_jpeg_metadata(path, metadata)
        return {
            "files": [str(path.relative_to(destination)).replace("\\", "/") for path in files]
        }

    InstaloaderEngine.download = download_with_metadata


def load_env_file(path: Path) -> None:
    """Load basic KEY=VALUE settings, preserving variables already in the shell."""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return

    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("\"", "'"):
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


def main() -> None:
    if not APP_DIR.is_dir():
        raise SystemExit(f"InstaFetch folder was not found: {APP_DIR}")

    # Prefer the dependencies installed for InstaFetch when its virtual
    # environment is present, while keeping the requested `py server.py` entry.
    if VENV_PYTHON.is_file() and Path(sys.executable).resolve() != VENV_PYTHON.resolve():
        os.execv(os.fspath(VENV_PYTHON), [os.fspath(VENV_PYTHON), os.fspath(Path(__file__).resolve()), *sys.argv[1:]])

    load_env_file(ENV_FILE)
    sys.path.insert(0, os.fspath(APP_DIR))

    try:
        import app as instafetch  # noqa: PLC008 - app.py is the Flask application module
    except RuntimeError as exc:
        raise SystemExit(f"{exc}\nCheck that INSTA_FETCH_KEY and INSTA_FETCH_SECRET are set in {ENV_FILE}.") from exc

    enable_large_preview(instafetch.app)
    enable_download_metadata()
    instafetch.start_worker_once()
    host = os.getenv("INSTA_FETCH_HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "5000"))
    print(f"InstaFetch is running at http://127.0.0.1:{port}")
    print("For another device on your trusted local network, use this PC's local IP address.")
    instafetch.app.run(host=host, port=port, debug=False, threaded=True)


if __name__ == "__main__":
    main()
