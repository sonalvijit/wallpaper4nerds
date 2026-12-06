"""Run InstaFetch with the local UI and download enhancements enabled.

Start from this folder with: py server.py
"""

from __future__ import annotations

import io
import os
import struct
import sys
import zipfile
from pathlib import Path


APP_DIR = Path(__file__).resolve().parent
ENV_FILE = APP_DIR / ".env"
VENV_PYTHON = APP_DIR / ".venv" / "Scripts" / "python.exe"


def load_env_file(path: Path) -> None:
    """Load basic KEY=VALUE settings without replacing shell variables."""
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
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("\"", "'"):
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


def make_exif_segment(text: str) -> bytes:
    """Return a JPEG EXIF segment with Windows Title and Comment fields."""
    fields = [
        (0x9C9B, text.encode("utf-16le") + b"\0\0"),  # XPTitle
        (0x9C9C, text.encode("utf-16le") + b"\0\0"),  # XPComment
    ]
    ifd_offset = 8
    data_offset = ifd_offset + 2 + len(fields) * 12 + 4
    entries, extra = [], bytearray()
    for tag, value in fields:
        entries.append(struct.pack("<HHII", tag, 1, len(value), data_offset + len(extra)))
        extra.extend(value)
    tiff = bytearray(b"II" + struct.pack("<HI", 42, ifd_offset))
    tiff.extend(struct.pack("<H", len(fields)))
    tiff.extend(b"".join(entries))
    tiff.extend(struct.pack("<I", 0))
    tiff.extend(extra)
    payload = b"Exif\0\0" + tiff
    length = len(payload) + 2
    return b"\xff\xe1" + struct.pack(">H", length) + payload


def set_jpeg_metadata(path: Path, text: str) -> None:
    """Write Title and Comment metadata, replacing an existing EXIF segment."""
    data = path.read_bytes()
    if not data.startswith(b"\xff\xd8"):
        return
    chunks = [data[:2], make_exif_segment(text)]
    pos = 2
    while pos < len(data):
        start = pos
        if data[pos] != 0xFF:
            chunks.append(data[pos:])
            break
        while pos < len(data) and data[pos] == 0xFF:
            pos += 1
        if pos >= len(data):
            chunks.append(data[start:])
            break
        marker = data[pos]
        pos += 1
        if marker == 0xDA:
            chunks.append(data[start:])
            break
        if marker in (0xD8, 0xD9, 0x01) or 0xD0 <= marker <= 0xD7:
            chunks.append(data[start:pos])
            continue
        if pos + 2 > len(data):
            chunks.append(data[start:])
            break
        length = struct.unpack(">H", data[pos:pos + 2])[0]
        end = pos + length
        if length < 2 or end > len(data):
            chunks.append(data[start:])
            break
        is_exif = marker == 0xE1 and data[pos + 2:end].startswith(b"Exif\0\0")
        if not is_exif:
            chunks.append(data[start:end])
        pos = end
    temp_path = path.with_name(path.name + ".metadata-tmp")
    temp_path.write_bytes(b"".join(chunks))
    os.replace(temp_path, path)


def enable_metadata() -> None:
    """Patch the downloader so new JPEGs include their source and author."""
    from downloader.instaloader_engine import InstaloaderEngine
    from downloader.validators import validate_instagram_url

    def download(self, url, destination, progress):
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
        text = f"Original Post: {canonical_url} Author: @{author}" if author else f"Original Post: {canonical_url}"
        progress("Downloading permitted media…")
        loader.download_post(post, target=shortcode)
        files = [path for path in destination.rglob("*") if path.is_file()]
        if not files:
            raise RuntimeError("No media files were returned.")
        for path in files:
            if path.suffix.lower() in (".jpg", ".jpeg"):
                set_jpeg_metadata(path, text)
        return {"files": [str(path.relative_to(destination)).replace("\\", "/") for path in files]}

    InstaloaderEngine.download = download


def enable_page_features(flask_app, app_module) -> None:
    """Add paste-to-fetch, same-page image viewer, and bulk image ZIP download."""
    from flask import abort, request, send_file

    page_addition = r"""
<style>
#instafetch-viewer{position:fixed;inset:0;width:100vw;height:100vh;max-width:none;max-height:none;margin:0;padding:48px 18px 18px;border:0;background:transparent;color:white}
#instafetch-viewer::backdrop{background:rgba(5,8,15,.28);backdrop-filter:blur(14px) brightness(.72);-webkit-backdrop-filter:blur(14px) brightness(.72)}
#instafetch-viewer img{display:block;width:100%;height:100%;object-fit:contain}
.viewer-control{position:absolute;z-index:1;border:0;border-radius:50%;width:44px;height:44px;background:rgba(20,24,32,.78);color:white;font-size:25px;cursor:pointer}
#viewer-close{top:10px;right:10px}#viewer-prev{left:10px;top:50%;transform:translateY(-50%)}#viewer-next{right:10px;top:50%;transform:translateY(-50%)}
#viewer-download{position:absolute;right:18px;bottom:18px;background:#2563eb;color:#fff;padding:10px 15px;border-radius:9px;text-decoration:none;font-weight:700}
.media-preview{cursor:zoom-in}#download-all-images{display:inline-block;margin:10px 0;padding:10px 15px;border-radius:9px;background:#4054c5;color:#fff;text-decoration:none;font-weight:700}
</style>
<dialog id="instafetch-viewer" aria-label="Image preview"><button id="viewer-close" class="viewer-control" type="button" aria-label="Close">×</button><button id="viewer-prev" class="viewer-control" type="button" aria-label="Previous image">‹</button><img id="viewer-image" alt=""><button id="viewer-next" class="viewer-control" type="button" aria-label="Next image">›</button><a id="viewer-download" href="#" download>Download image</a></dialog>
<script>
(()=>{
const dialog=document.getElementById('instafetch-viewer'),large=document.getElementById('viewer-image'),files=document.getElementById('files');let index=0;
const images=()=>[...files.querySelectorAll('.media-card img.media-preview')];
function show(i){const list=images();if(!list.length)return;index=(i+list.length)%list.length;const img=list[index];large.src=img.currentSrc||img.src;large.alt=img.alt||'';document.getElementById('viewer-download').href=img.closest('.media-card').querySelector('.download-link').href}
document.addEventListener('click',event=>{if(!(event.target instanceof Element))return;const img=event.target.closest('.media-card img.media-preview');if(!img)return;event.preventDefault();index=images().indexOf(img);show(index);dialog.showModal()});
document.getElementById('viewer-close').onclick=()=>dialog.close();document.getElementById('viewer-prev').onclick=()=>show(index-1);document.getElementById('viewer-next').onclick=()=>show(index+1);dialog.addEventListener('click',e=>{if(e.target===dialog)dialog.close()});
document.addEventListener('keydown',e=>{if(!dialog.open)return;if(e.key==='ArrowLeft')show(index-1);if(e.key==='ArrowRight')show(index+1)});
const input=document.getElementById('url'),button=document.getElementById('start');if(input&&button)input.addEventListener('paste',()=>setTimeout(()=>{if(input.value.trim()&&!button.disabled)button.click()},100));
const signOut=[...document.querySelectorAll('.topbar form')].find(form=>/sign\s*out/i.test(form.innerText||''));if(signOut)signOut.remove();
new MutationObserver(()=>{let link=document.getElementById('download-all-images');const img=files.querySelector('.media-card img.media-preview');if(!img){if(link)link.remove();return}const match=img.src.match(/\/media\/([^/]+)\//);if(!match)return;if(!link){link=document.createElement('a');link.id='download-all-images';link.textContent='Download all images (.zip)';files.parentNode.insertBefore(link,files)}link.href='/api/jobs/'+encodeURIComponent(match[1])+'/download-all-images'}).observe(files,{childList:true,subtree:true});
})();
</script>
"""

    @flask_app.after_request
    def add_page_features(response):
        if request.path == "/" and response.mimetype == "text/html":
            html = response.get_data(as_text=True)
            if "</body>" in html:
                response.set_data(html.replace("</body>", page_addition + "</body>", 1))
        return response

    image_extensions = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".heic", ".avif"}

    def download_all_images(job_id):
        with app_module.jobs_lock:
            job = app_module.jobs.get(job_id)
            if not job or job.get("status") != "completed":
                abort(404)
            names = list(job.get("files", []))
        root = (app_module.DOWNLOAD_DIR / job_id).resolve()
        archive = io.BytesIO()
        count = 0
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zipped:
            for name in names:
                relative = Path(name)
                if relative.suffix.lower() not in image_extensions:
                    continue
                path = (root / relative).resolve()
                try:
                    path.relative_to(root)
                except ValueError:
                    continue
                if path.is_file():
                    zipped.write(path, arcname=relative.as_posix())
                    count += 1
        if not count:
            abort(404, "This download has no image files.")
        archive.seek(0)
        return send_file(archive, mimetype="application/zip", as_attachment=True,
                         download_name=f"instafetch-{job_id}-images.zip")

    flask_app.add_url_rule("/api/jobs/<job_id>/download-all-images", endpoint="download_all_images",
                           view_func=download_all_images, methods=["GET"])


def main() -> None:
    if VENV_PYTHON.is_file() and Path(sys.executable).resolve() != VENV_PYTHON.resolve():
        os.execv(os.fspath(VENV_PYTHON), [os.fspath(VENV_PYTHON), os.fspath(Path(__file__).resolve()), *sys.argv[1:]])

    load_env_file(ENV_FILE)
    sys.path.insert(0, os.fspath(APP_DIR))
    try:
        import app as instafetch
    except RuntimeError as exc:
        raise SystemExit(f"{exc}\nCheck INSTA_FETCH_KEY and INSTA_FETCH_SECRET in {ENV_FILE}.") from exc

    enable_page_features(instafetch.app, instafetch)
    enable_metadata()
    instafetch.start_worker_once()
    host = os.getenv("INSTA_FETCH_HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "5000"))
    print(f"InstaFetch is running at http://127.0.0.1:{port}")
    instafetch.app.run(host=host, port=port, debug=False, threaded=True)


if __name__ == "__main__":
    main()
