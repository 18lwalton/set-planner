import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from flask import Flask, jsonify, render_template, request, send_file
from mutagen import File as MutagenFile

from bpm_detect import get_detected_bpm

app = Flask(__name__)

DATA_DIR = Path(__file__).parent / "data" / "setlists"
AUDIO_DIR = Path(__file__).parent / "data" / "audio_files"
DATA_DIR.mkdir(parents=True, exist_ok=True)
AUDIO_DIR.mkdir(parents=True, exist_ok=True)

AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".flac", ".aac", ".ogg"}

current_setlist = {"name": "", "tracks": []}


def parse_duration(value: str) -> int:
    value = value.strip()
    if not value:
        raise ValueError("Duration is required")

    if ":" in value:
        parts = value.split(":")
        if len(parts) == 2:
            minutes, seconds = parts
            return int(minutes) * 60 + int(seconds)
        if len(parts) == 3:
            hours, minutes, seconds = parts
            return int(hours) * 3600 + int(minutes) * 60 + int(seconds)
        raise ValueError(f"Invalid duration format: {value}")

    seconds = int(value)
    if seconds < 0:
        raise ValueError("Duration must be positive")
    return seconds


def format_duration(seconds: int) -> str:
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def parse_bpm(value: str) -> int:
    value = value.strip().lower().replace("bpm", "").strip()
    if not value:
        raise ValueError("BPM is required")
    bpm = int(value)
    if bpm <= 0 or bpm > 300:
        raise ValueError("BPM must be between 1 and 300")
    return bpm


def split_track_line(line: str) -> list[str]:
    if "|" in line:
        return [part.strip() for part in line.split("|")]
    if "\t" in line:
        return [part.strip() for part in line.split("\t")]
    if "," in line:
        return [part.strip() for part in line.split(",")]
    return re.split(r"\s{2,}", line.strip())


def parse_track_line(line: str) -> dict:
    parts = split_track_line(line.strip())
    if len(parts) < 2:
        raise ValueError("Expected at least name and duration")

    name = parts[0].strip()
    if not name:
        raise ValueError("Track name is required")

    duration_seconds = parse_duration(parts[1])
    bpm = parse_bpm(parts[2]) if len(parts) > 2 and parts[2] else None

    track = {"name": name, "duration_seconds": duration_seconds}
    if bpm is not None:
        track["bpm"] = bpm
    return track


def parse_paste(text: str) -> tuple[list[dict], list[str]]:
    tracks = []
    warnings = []

    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        try:
            tracks.append(parse_track_line(line))
        except ValueError as exc:
            warnings.append(f"Line {line_number} skipped — {exc}")

    return tracks, warnings


def compute_stats(tracks: list[dict]) -> dict:
    total_seconds = sum(track["duration_seconds"] for track in tracks)
    bpms = [track["bpm"] for track in tracks if track.get("bpm") is not None]

    stats = {
        "total_seconds": total_seconds,
        "total_formatted": format_duration(total_seconds),
        "track_count": len(tracks),
        "avg_bpm": round(sum(bpms) / len(bpms)) if bpms else None,
        "min_bpm": min(bpms) if bpms else None,
        "max_bpm": max(bpms) if bpms else None,
    }
    return stats


def display_name_from_path(path: Path) -> str:
    return path.stem.replace("_", " ").strip()


def read_audio_metadata(path: Path) -> dict:
    name = display_name_from_path(path)
    duration_seconds = 0
    bpm = None

    audio = MutagenFile(path)
    if audio is not None and audio.info is not None:
        duration_seconds = int(audio.info.length)

    if audio is not None and audio.tags:
        title = _first_tag(audio.tags, ["TIT2", "TITLE", "\xa9nam"])
        artist = _first_tag(audio.tags, ["TPE1", "ARTIST", "\xa9ART"])
        if title and artist:
            name = f"{artist} - {title}"
        elif title:
            name = title

        bpm = extract_bpm_from_tags(audio.tags)

    if bpm is None:
        bpm = get_detected_bpm(path)

    return {"name": name, "duration_seconds": duration_seconds, "bpm": bpm}


def _tag_text(value) -> str | None:
    if value is None:
        return None
    if hasattr(value, "text"):
        parts = value.text
        if parts:
            return str(parts[0]).strip()
    if isinstance(value, list) and value:
        return str(value[0]).strip()
    text = str(value).strip()
    return text or None


def _parse_bpm_number(raw: str) -> int | None:
    try:
        bpm = int(float(str(raw).strip()))
    except ValueError:
        match = re.search(r"(\d{2,3}(?:\.\d+)?)", str(raw))
        if not match:
            return None
        bpm = int(float(match.group(1)))
    if 1 <= bpm <= 300:
        return bpm
    return None


def extract_bpm_from_tags(tags) -> int | None:
    for key in ("TBPM", "tmpo", "BPM"):
        if key in tags:
            bpm = _parse_bpm_number(_tag_text(tags[key]) or "")
            if bpm is not None:
                return bpm

    for key in tags.keys():
        key_str = str(key)
        if key_str.startswith("TXXX:"):
            label = key_str.split(":", 1)[-1].upper()
            if "BPM" in label or label == "TEMPO":
                bpm = _parse_bpm_number(_tag_text(tags[key]) or "")
                if bpm is not None:
                    return bpm

    for key in tags.keys():
        key_str = str(key)
        if key_str.startswith(("COMM", "TXXX:")) or "COMMENT" in key_str.upper():
            text = _tag_text(tags[key])
            if text and re.search(r"\bbpm\b", text, re.I):
                match = re.search(r"(\d{2,3}(?:\.\d+)?)\s*bpm", text, re.I)
                if match:
                    bpm = _parse_bpm_number(match.group(1))
                    if bpm is not None:
                        return bpm

    return None


def _first_tag(tags, keys: list[str]):
    for key in keys:
        if key in tags:
            text = _tag_text(tags.get(key))
            if text:
                return text
    return None


def list_audio_library() -> list[dict]:
    items = []
    for path in sorted(AUDIO_DIR.iterdir()):
        if not path.is_file() or path.suffix.lower() not in AUDIO_EXTENSIONS:
            continue
        meta = read_audio_metadata(path)
        item = {
            "filename": path.name,
            "name": meta["name"],
            "duration_seconds": meta["duration_seconds"],
            "duration_formatted": format_duration(meta["duration_seconds"]),
        }
        if meta.get("bpm") is not None:
            item["bpm"] = meta["bpm"]
        items.append(item)
    return items


def safe_audio_path(filename: str) -> Path:
    if not filename or filename != Path(filename).name:
        raise ValueError("Invalid audio file")

    path = (AUDIO_DIR / filename).resolve()
    if not path.is_relative_to(AUDIO_DIR.resolve()):
        raise ValueError("Invalid audio file")
    if not path.exists() or not path.is_file():
        raise ValueError("Audio file not found")
    return path


def serialize_setlist(setlist: dict) -> dict:
    tracks = []
    for track in setlist["tracks"]:
        item = {
            "name": track["name"],
            "duration_seconds": track["duration_seconds"],
            "duration_formatted": format_duration(track["duration_seconds"]),
        }
        if track.get("bpm") is not None:
            item["bpm"] = track["bpm"]
        if track.get("audio_file"):
            item["audio_file"] = track["audio_file"]
            item["audio_url"] = f"/api/audio/{quote(track['audio_file'])}"
        tracks.append(item)

    return {
        "name": setlist.get("name", ""),
        "tracks": tracks,
        "stats": compute_stats(setlist["tracks"]),
    }


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "setlist"


def setlist_path(slug: str) -> Path:
    return DATA_DIR / f"{slug}.json"


def list_saved_setlists() -> list[dict]:
    saved = []
    for path in sorted(DATA_DIR.glob("*.json")):
        with path.open(encoding="utf-8") as handle:
            data = json.load(handle)
        saved.append(
            {
                "slug": path.stem,
                "name": data.get("name", path.stem),
                "created_at": data.get("created_at"),
                "track_count": len(data.get("tracks", [])),
            }
        )
    return saved


def build_export_text(setlist: dict) -> str:
    lines = [setlist.get("name") or "Untitled Set", ""]
    for index, track in enumerate(setlist["tracks"], start=1):
        duration = format_duration(track["duration_seconds"])
        bpm = track.get("bpm")
        bpm_text = f"  {bpm} BPM" if bpm is not None else ""
        lines.append(f"{index}. {track['name']}  ({duration}){bpm_text}")

    stats = compute_stats(setlist["tracks"])
    lines.extend(["", f"Total tracks: {stats['track_count']}", f"Total time: {stats['total_formatted']}"])
    if stats["avg_bpm"] is not None:
        lines.append(f"Average BPM: {stats['avg_bpm']}")
    return "\n".join(lines) + "\n"

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/set")
def get_set():
    return jsonify(serialize_setlist(current_setlist))


@app.route("/api/library")
def get_library():
    return jsonify(list_audio_library())


@app.route("/api/library/add", methods=["POST"])
def add_from_library():
    data = request.get_json(silent=True) or {}
    filename = (data.get("filename") or "").strip()

    if not filename:
        return jsonify({"error": "Pick a track from the library"}), 400

    try:
        path = safe_audio_path(filename)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    meta = read_audio_metadata(path)
    if meta["duration_seconds"] <= 0:
        return jsonify({"error": "Could not read track duration"}), 400

    track = {
        "name": meta["name"],
        "duration_seconds": meta["duration_seconds"],
        "audio_file": filename,
    }
    if meta.get("bpm") is not None:
        track["bpm"] = meta["bpm"]

    current_setlist["tracks"].append(track)
    return jsonify(serialize_setlist(current_setlist))


@app.route("/api/audio/<path:filename>")
def serve_audio(filename: str):
    try:
        path = safe_audio_path(filename)
    except ValueError:
        return jsonify({"error": "Audio file not found"}), 404

    return send_file(path)


@app.route("/api/tracks", methods=["POST"])
def add_track():
    data = request.get_json(silent=True) or {}

    try:
        name = (data.get("name") or "").strip()
        if not name:
            return jsonify({"error": "Track name is required"}), 400

        duration_seconds = parse_duration(data.get("duration", ""))
        track = {"name": name, "duration_seconds": duration_seconds}

        bpm_value = data.get("bpm")
        if bpm_value not in (None, ""):
            track["bpm"] = parse_bpm(str(bpm_value))

        current_setlist["tracks"].append(track)
        return jsonify(serialize_setlist(current_setlist))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/tracks/<int:index>", methods=["DELETE"])
def delete_track(index: int):
    if index < 0 or index >= len(current_setlist["tracks"]):
        return jsonify({"error": "Track not found"}), 404

    current_setlist["tracks"].pop(index)
    return jsonify(serialize_setlist(current_setlist))


@app.route("/api/clear", methods=["POST"])
def clear_set():
    current_setlist["name"] = ""
    current_setlist["tracks"] = []
    return jsonify(serialize_setlist(current_setlist))


@app.route("/api/import", methods=["POST"])
def import_tracks():
    data = request.get_json(silent=True) or {}
    text = data.get("text", "")

    if not text.strip():
        return jsonify({"error": "Paste some tracks to import"}), 400

    tracks, warnings = parse_paste(text)
    if not tracks and warnings:
        return jsonify({"error": warnings[0], "warnings": warnings}), 400

    current_setlist["tracks"].extend(tracks)
    payload = serialize_setlist(current_setlist)
    payload["warnings"] = warnings
    payload["imported_count"] = len(tracks)
    return jsonify(payload)


@app.route("/api/setlists")
def get_setlists():
    return jsonify(list_saved_setlists())


@app.route("/api/setlists/<slug>")
def load_setlist(slug: str):
    path = setlist_path(slug)
    if not path.exists():
        return jsonify({"error": "Setlist not found"}), 404

    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)

    current_setlist["name"] = data.get("name", slug)
    current_setlist["tracks"] = data.get("tracks", [])
    return jsonify(serialize_setlist(current_setlist))


@app.route("/api/save", methods=["POST"])
def save_setlist():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or current_setlist.get("name") or "").strip()

    if not name:
        return jsonify({"error": "Set name is required"}), 400
    if not current_setlist["tracks"]:
        return jsonify({"error": "Add at least one track before saving"}), 400

    slug = slugify(name)
    payload = {
        "name": name,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "tracks": current_setlist["tracks"],
    }

    with setlist_path(slug).open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)

    current_setlist["name"] = name
    return jsonify({"slug": slug, "setlist": serialize_setlist(current_setlist)})


@app.route("/api/export")
def export_current():
    if not current_setlist["tracks"]:
        return jsonify({"error": "Nothing to export — add some tracks first"}), 400

    filename = f"{slugify(current_setlist.get('name') or 'setlist')}.txt"
    content = build_export_text(current_setlist)
    return send_file(
        io.BytesIO(content.encode("utf-8")),
        mimetype="text/plain",
        as_attachment=True,
        download_name=filename,
    )


@app.route("/api/export/<slug>")
def export_saved(slug: str):
    path = setlist_path(slug)
    if not path.exists():
        return jsonify({"error": "Setlist not found"}), 404

    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)

    filename = f"{slug}.txt"
    content = build_export_text(data)
    return send_file(
        io.BytesIO(content.encode("utf-8")),
        mimetype="text/plain",
        as_attachment=True,
        download_name=filename,
    )


@app.errorhandler(404)
def not_found(_error):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Not found"}), 404
    return render_template("index.html"), 404


@app.errorhandler(500)
def server_error(_error):
    return jsonify({"error": "Something went wrong. Please try again."}), 500
