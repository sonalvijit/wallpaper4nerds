# InstaFetch — Local Network Edition

A Flask application for downloading Instagram media you own or have permission to save. The first engine uses Instaloader. It removes Instagram tracking query strings from submitted URLs and displays downloaded images/videos as browser previews. It does not attempt to access private accounts or bypass platform access controls.

## Requirements

- Windows 10/11
- Python 3.10+
- A trusted private Wi-Fi network

## 1. Install

Open PowerShell in this folder:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## 2. Configure access

Set two long, different secrets in the same PowerShell window:

```powershell
$env:INSTA_FETCH_KEY = "your-long-random-access-key"
$env:INSTA_FETCH_SECRET = "a-different-long-random-secret"
```

Optional download location:

```powershell
$env:INSTA_FETCH_DOWNLOAD_DIR = "D:\InstaFetch\downloads"
```

These environment variables apply to the current PowerShell session. Set them again in a new terminal, or configure them as Windows user environment variables.

## 3. Start the server

```powershell
python app.py
```

Open `http://127.0.0.1:5000` on the server PC and sign in using `INSTA_FETCH_KEY`.

## 4. Connect another device

Find the Windows PC's local IPv4 address:

```powershell
ipconfig
```

On another device connected to the same trusted Wi-Fi network, open:

```text
http://YOUR-PC-IP:5000
```

Enter the same access key.

If Windows Firewall prompts you, allow Python only on **Private networks**. Do not expose port 5000 to public networks or configure router port forwarding. This development server uses HTTP, so use it only on a trusted private LAN.

## Project structure

```text
instafetch/
├── app.py
├── downloader/
│   ├── base.py
│   ├── registry.py
│   ├── validators.py
│   └── instaloader_engine.py
├── templates/
├── static/
├── downloads/
└── requirements.txt
```

## Current MVP limitations

- One download job at a time.
- Job state is in memory and resets when the server restarts.
- Download history and configurable delay settings are not implemented yet.
- Progress currently reports stages, not exact byte-level progress.
- Media previews are served inline from the local server; downloads remain available as separate links.
- Instagram may rate-limit or change access requirements. If a download fails, check the server console. Do not try to bypass private-account restrictions or access controls.

## Security notes

- Keep the access key private.
- Use only a trusted private network.
- Do not run Flask debug mode on a network-accessible server.
- Do not expose this development server directly to the internet.
- Download only media you own or have permission to save.
