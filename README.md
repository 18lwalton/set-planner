# Set Planner

A small Flask app for planning DJ sets — add tracks manually or paste a list, see total set time and BPM flow, save setlists locally, and export as text.

## Setup

```bash
cd ~/Documents/set-planner
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

**Also required:** [ffmpeg](https://ffmpeg.org/) for automatic BPM detection when tags are missing. Install to `~/bin` or anywhere on your PATH — MP3s stay local and are never committed to git.

## Run

```bash
flask --app app run --debug
```

Open **http://127.0.0.1:5000** in your browser.

## Paste format

One track per line. These all work:

```
Artist - Track | 5:30 | 128
Another Track | 330 | 120
Track name, 4:15, 124 bpm
```

## Features

- Add tracks with name, duration (`mm:ss` or seconds), and optional BPM
- **Add from library** — drop MP3s in `data/audio_files/`, auto-fills name, duration, and BPM (from tags or ffmpeg analysis)
- **Play tracks** in the browser (library tracks only)
- Paste bulk imports with flexible separators (`|`, comma, tab)
- Live stats: total time, average BPM, BPM range
- BPM flow chart (Chart.js)
- Save and load setlists (stored as JSON in `data/setlists/`)
- Export current set as a `.txt` file

**Note:** Drop your own MP3s in `data/audio_files/` locally — they are gitignored and won't be pushed to GitHub.

## Project structure

```
set-planner/
├── app.py              # Flask routes and parsing logic
├── requirements.txt
├── data/
│   ├── audio_files/    # Put MP3s here for library + playback
│   └── setlists/       # Saved sets (created automatically)
├── templates/
│   └── index.html
└── static/
    ├── style.css
    └── app.js
```
