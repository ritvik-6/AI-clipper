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

## Options
- `--provider groq|gemini|ollama|anthropic`
- `--llm MODEL_NAME`
- `--whisper tiny|base|small|medium|large-v3`
- `--mode blur|crop`
- `--min` / `--max` clip length in seconds
