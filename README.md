### Audio Crawler

Small CLI to extract the list of songs from a video URL (YouTube or Facebook) by downloading audio, sampling, and recognizing via the AudD API.

#### Prerequisites
- Python 3.9+
- FFmpeg installed and available in PATH
  - Windows: download from `https://www.gyan.dev/ffmpeg/builds/`, add `bin` to PATH
- AudD API key: `https://audd.io/`

#### Setup
```bash
python -m venv .venv
. .venv/Scripts/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env  # or manually create .env
# Edit .env and set AUDD_API_KEY
```

#### CLI Usage
```bash
python -m app.main --url "<video_url>" --interval 15 --duration 6 --max-samples 200 --out out/songs.json
```

- `--interval`: seconds between sample starts
- `--duration`: seconds per sample window
- `--max-samples`: safety cap
- Outputs JSON and CSV next to the specified output path

#### Web App (Django)
- Minimal web UI with background processing and polling

Setup database and run server:
```bash
# Activate venv and install deps as above
python manage.py migrate
python manage.py runserver 0.0.0.0:8000
```

Open `http://localhost:8000` and paste a YouTube or Facebook URL. You'll be redirected to a job page that polls for status and shows results when done.

Notes:
- Ensure `AUDD_API_KEY` is set in `.env` (loaded by app code)
- Optional: set `DJANGO_SECRET_KEY` in environment for production
- If Facebook needs cookies, set `YTDLP_OPTS` with yt-dlp flags, e.g. `--cookies C:\path\cookies.txt`

#### Notes
- This uses `yt-dlp` to support YouTube and Facebook reels/shorts. If a site blocks downloads, provide cookies to `yt-dlp` by setting `YTDLP_OPTS` env var with `--cookies` path.
- Ensure FFmpeg is installed; `pydub` relies on it.
