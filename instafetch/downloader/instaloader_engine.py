from pathlib import Path
from downloader.base import DownloaderEngine
from downloader.validators import validate_instagram_url

class InstaloaderEngine(DownloaderEngine):
    name = "instaloader"

    def download(self, url: str, destination: Path, progress):
        validate_instagram_url(url)
        try:
            import instaloader
        except ImportError as exc:
            raise RuntimeError("Instaloader is not installed.") from exc

        shortcode = url.rstrip("/").split("/")[-1].split("?")[0]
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
            post_metadata_txt_pattern=""
        )
        progress("Retrieving post metadata…")
        post = instaloader.Post.from_shortcode(loader.context, shortcode)
        progress("Downloading permitted media…")
        # Instaloader handles video posts and carousel sidecars.
        loader.download_post(post, target=shortcode)

        files = [
            str(p.relative_to(destination)).replace("\\", "/")
            for p in destination.rglob("*")
            if p.is_file()
        ]
        if not files:
            raise RuntimeError("No media files were returned.")
        return {"files": files}
