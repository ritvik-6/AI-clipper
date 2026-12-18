# AI Clipper

Turns a long video into short vertical clips with word-highlighted subtitles.
Free stack: faster-whisper + Groq/Gemini/Ollama + ffmpeg.

## Setup
1. Install Python 3.10+ and ffmpeg (must be on PATH)
2. `pip install -r requirements.txt`
3. Copy `.env.example` to `.env` and fill in your key and model
4. List available models: `python clipper.py x --list-models`

## Run
```
python clipper.py video.mp4 --clips 5
python clipper.py "https://..." --clips 3 --mode crop
```
Clips are saved to `./out/`.

## Local token analytics

Open `/analytics` in the local web app to review token use by video job, task,
provider/model, and day. The dashboard defines 1 credit as 100 combined input
and output tokens; credits are a usage unit, not a currency. Detailed analytics
start recording with new model calls and are stored in the local SQLite database.

### Video link returns HTTP 403

The downloader retries temporary failures and tries a compatible single-file
format. If those requests are denied, it automatically retries using your local
Chrome session. Keep Chrome signed in and run the app as the same Windows user.
You can select a different browser explicitly in `.env` if you actually use one:

```
YTDLP_COOKIES_FROM_BROWSER=chrome
```

Keep the browser profile available to the same Windows user running the app.
Cookies are account credentials: do not commit or share them. A browser session
may not work for a hosted deployment, where the server cannot read your local
browser. In that case, upload the video file directly. No downloader can
reliably bypass a host that blocks the server's network address.

For current YouTube support, install Deno once (`winget install --id DenoLand.Deno`)
and reinstall project dependencies (`pip install -r requirements.txt`).
yt-dlp's current YouTube support uses its EJS challenge solver and a JavaScript
runtime; the `default` dependency extra installs the solver scripts.

## Options
- `--provider groq|gemini|ollama|anthropic`
- `--llm MODEL_NAME`
- `--whisper tiny|base|small|medium|large-v3`
- `--mode blur|crop`
- `--min` / `--max` clip length in seconds
