import os
import secrets
import threading
import uuid
from pathlib import Path
from queue import Queue, Empty
from urllib.parse import urlparse

from flask import Flask, jsonify, redirect, render_template, request, session, url_for, send_from_directory, abort
from downloader.registry import get_engine
from downloader.validators import validate_instagram_url

BASE_DIR = Path(__file__).resolve().parent
DOWNLOAD_DIR = Path(os.getenv("INSTA_FETCH_DOWNLOAD_DIR", BASE_DIR / "downloads")).resolve()
DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

ACCESS_KEY = os.getenv("INSTA_FETCH_KEY", "").strip()
SECRET_KEY = os.getenv("INSTA_FETCH_SECRET", "").strip()
if not ACCESS_KEY:
    raise RuntimeError("Set INSTA_FETCH_KEY before starting InstaFetch.")
if not SECRET_KEY:
    raise RuntimeError("Set INSTA_FETCH_SECRET before starting InstaFetch.")

app = Flask(__name__)
app.secret_key = SECRET_KEY
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024

jobs = {}
job_queue = Queue()
jobs_lock = threading.Lock()
worker_started = False

def is_authenticated():
    return session.get("authenticated") is True

def worker():
    while True:
        job_id = job_queue.get()
        try:
            with jobs_lock:
                job = jobs.get(job_id)
                if not job:
                    continue
                job["status"] = "running"
                job["message"] = "Preparing downloader…"

            def progress(message):
                with jobs_lock:
                    if job_id in jobs:
                        jobs[job_id]["message"] = str(message)[:250]

            try:
                engine = get_engine()
                target = DOWNLOAD_DIR / job_id
                target.mkdir(parents=True, exist_ok=True)
                result = engine.download(
                    job["url"],
                    target,
                    progress=progress
                )
                with jobs_lock:
                    jobs[job_id].update(
                        status="completed",
                        message="Download completed.",
                        files=result.get("files", []),
                        folder=job_id
                    )
            except Exception as exc:
                # Keep technical details in the server console, not in the browser.
                app.logger.exception("Download job %s failed", job_id)
                with jobs_lock:
                    jobs[job_id].update(
                        status="failed",
                        message=f"Download failed: {type(exc).__name__}. Check the server console."
                    )
        finally:
            job_queue.task_done()

def start_worker_once():
    global worker_started
    with jobs_lock:
        if not worker_started:
            thread = threading.Thread(target=worker, daemon=True, name="instafetch-worker")
            thread.start()
            worker_started = True

@app.before_request
def require_login():
    allowed = {"login", "static"}
    if request.endpoint not in allowed and not is_authenticated():
        return redirect(url_for("login"))

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        supplied = request.form.get("access_key", "")
        if secrets.compare_digest(supplied, ACCESS_KEY):
            session.clear()
            session["authenticated"] = True
            return redirect(url_for("index"))
        return render_template("login.html", error="Incorrect access key.")
    return render_template("login.html")

@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.get("/")
def index():
    return render_template("index.html")

@app.post("/api/jobs")
def create_job():
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()
    try:
        # Store and pass only the canonical Instagram URL (no tracking query string).
        url = validate_instagram_url(url)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400

    with jobs_lock:
        if any(j["status"] in ("queued", "running") for j in jobs.values()):
            return jsonify(error="A download is already queued or running. Please wait for it to finish."), 409
        job_id = uuid.uuid4().hex
        jobs[job_id] = {
            "id": job_id,
            "url": url,
            "status": "queued",
            "message": "Waiting for the downloader…",
            "files": [],
            "folder": None
        }
    start_worker_once()
    job_queue.put(job_id)
    return jsonify(id=job_id), 202

@app.get("/api/jobs/<job_id>")
def job_status(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return jsonify(error="Job not found."), 404
        return jsonify(job)

@app.get("/media/<job_id>/<path:filename>")
def preview_file(job_id, filename):
    """Serve completed media inline so the browser can preview images/videos."""
    with jobs_lock:
        job = jobs.get(job_id)
        if not job or job["status"] != "completed":
            abort(404)
    folder = (DOWNLOAD_DIR / job_id).resolve()
    requested = (folder / filename).resolve()
    if folder not in requested.parents or not requested.is_file():
        abort(404)
    return send_from_directory(folder, filename, as_attachment=False, conditional=True)

@app.get("/downloads/<job_id>/<path:filename>")
def download_file(job_id, filename):
    with jobs_lock:
        job = jobs.get(job_id)
        if not job or job["status"] != "completed":
            abort(404)
    folder = (DOWNLOAD_DIR / job_id).resolve()
    requested = (folder / filename).resolve()
    if folder not in requested.parents or not requested.is_file():
        abort(404)
    return send_from_directory(folder, filename, as_attachment=True)

@app.get("/health")
def health():
    return jsonify(status="ok", app="InstaFetch")

if __name__ == "__main__":
    start_worker_once()
    # Accessible to devices on the same network. Use a trusted private Wi-Fi network.
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=False, threaded=True)
