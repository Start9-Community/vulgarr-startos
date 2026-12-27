"""Write a censored .srt sidecar after Vulgarr finishes a Clean audio track.

Polls Vulgarr's SQLite database read-only. Never writes app.db. State lives in
/data/clean_subs/. Run through /entrypoint.sh so files belong to Vulgarr's user.

  (no args)     watch until stopped
  --once        one poll, then exit
  --backfill    rewrite sidecars for every title that already has a Clean track
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sqlite3
import string
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

LOG = logging.getLogger("clean_subs")

DATA_DIR = Path(os.environ.get("CLEAN_SUBS_DATA", "/data"))
DB_PATH = Path(os.environ.get("CLEAN_SUBS_DB", str(DATA_DIR / "app.db")))
STATE_DIR = Path(os.environ.get("CLEAN_SUBS_STATE_DIR", str(DATA_DIR / "clean_subs")))
EMBEDDED_DIR = Path(os.environ.get("CLEAN_SUBS_EMBEDDED", str(DATA_DIR / "embedded_subs")))
POLL_SECONDS = float(os.environ.get("CLEAN_SUBS_POLL", "8"))
HEARTBEAT = STATE_DIR / "heartbeat"
STATE_FILE = STATE_DIR / "state.json"
BACKFILL_FLAG = STATE_DIR / "backfill"

# Same kept-cue window Vulgarr uses when deciding a line was left audible.
KEPT_CUE_TIME_TOLERANCE_SECONDS = 2.0

_KEEP_CHARS = "'"
_STRIP_TABLE = str.maketrans(
    "", "", "".join(c for c in string.punctuation if c not in _KEEP_CHARS)
)
_DASH_CHARS = "-‐‑‒–—―"
_DASH_TO_SPACE_TABLE = str.maketrans({c: " " for c in _DASH_CHARS})
_PLURAL_Y_RE = re.compile(r"[^aeiou]y$", re.IGNORECASE)
_PLURAL_ES_RE = re.compile(r"(s|x|z|ch|sh)$", re.IGNORECASE)
_TIMESTAMP_RE = re.compile(
    r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})"
)
_TAG_RE = re.compile(r"<[^>]+>|\{[^}]+\}")
_CLEAN_SIDECAR_RE = re.compile(r"\.clean\.[^.]+\.srt$", re.IGNORECASE)
_TEXT_CODECS = {"subrip", "srt", "ass", "ssa", "mov_text", "webvtt", "text"}
_IMAGE_CODECS = {"hdmv_pgs_subtitle", "dvd_subtitle", "dvb_subtitle", "xsub"}
_LANG_ALIASES = {"en": ["en", "eng"], "eng": ["en", "eng"]}
_SAFE_TOKEN = re.compile(r"[^A-Za-z0-9._-]+")

SEVERITY_RANK = {"child": 0, "teen": 1}


@dataclass(frozen=True)
class WordTerm:
    term: str
    severity: str
    match_whole_word: bool = True


@dataclass(frozen=True)
class SrtCue:
    index_line: str
    timing_line: str
    text: str
    start_seconds: float


@dataclass
class Config:
    enabled: bool = True
    title: str | None = None
    language: str | None = None
    censor_style: str = "length"
    jellyfin_url: str | None = None
    jellyfin_api_key: str | None = None
    backfill: bool = False


def env_config() -> Config:
    def flag(name: str, default: bool) -> bool:
        raw = os.environ.get(name)
        if raw is None or raw == "":
            return default
        return raw.strip().lower() in {"1", "true", "yes", "on"}

    def opt(name: str) -> str | None:
        raw = (os.environ.get(name) or "").strip()
        return raw or None

    style = (os.environ.get("CLEAN_SUBS_CENSOR_STYLE") or "length").strip().lower()
    if style not in {"asterisks", "length", "muted"}:
        style = "length"
    return Config(
        enabled=flag("CLEAN_SUBS_ENABLED", True),
        title=opt("CLEAN_SUBS_TITLE"),
        language=opt("CLEAN_SUBS_LANGUAGE"),
        censor_style=style,
        jellyfin_url=opt("CLEAN_SUBS_JELLYFIN_URL"),
        jellyfin_api_key=opt("CLEAN_SUBS_JELLYFIN_API_KEY"),
        backfill=flag("CLEAN_SUBS_BACKFILL", False),
    )


def normalize_cue_text(text: str) -> str:
    text = text.translate(_DASH_TO_SPACE_TABLE)
    return text.lower().translate(_STRIP_TABLE)


def strip_markup(text: str) -> str:
    text = _TAG_RE.sub(" ", text)
    text = text.replace("’", "'").replace("‘", "'")
    text = text.replace("“", '"').replace("”", '"')
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"\s+([.,!?;:])", r"\1", text)


def _add_plural_suffix(escaped: str, normalized_term: str) -> str:
    if _PLURAL_Y_RE.search(normalized_term):
        return escaped[:-1] + "(?:y|ies)"
    if _PLURAL_ES_RE.search(normalized_term):
        return escaped + "(?:es)?"
    return escaped + "s?"


def compile_term_pattern(term: str, whole_word: bool) -> re.Pattern[str]:
    normalized = normalize_cue_text(term).strip()
    escaped = re.escape(normalized).replace(r"\ ", r"\s+")
    if whole_word:
        escaped = _add_plural_suffix(escaped, normalized)
        pattern = rf"(?<!\w){escaped}(?!\w)"
    else:
        pattern = escaped
    return re.compile(pattern, re.IGNORECASE)


class Matcher:
    def __init__(self, terms: list[WordTerm]):
        self._compiled = [
            (compile_term_pattern(t.term, t.match_whole_word), t)
            for t in terms
            if t.term.strip()
        ]

    def spans(self, text: str) -> list[tuple[int, int]]:
        normalized = normalize_cue_text(strip_markup(text) if "<" in text or "{" in text else text)
        found: list[tuple[int, int]] = []
        for pattern, _term in self._compiled:
            for match in pattern.finditer(normalized):
                found.append((match.start(), match.end()))
        found.sort()
        return found


def parse_srt(content: str) -> list[SrtCue]:
    content = content.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    cues: list[SrtCue] = []
    for block in re.split(r"\n\s*\n", content.strip()):
        lines = [line for line in block.split("\n") if line.strip() != ""]
        if not lines:
            continue
        timestamp_line_idx = None
        for i, line in enumerate(lines[:2]):
            if _TIMESTAMP_RE.search(line):
                timestamp_line_idx = i
                break
        if timestamp_line_idx is None:
            continue
        match = _TIMESTAMP_RE.search(lines[timestamp_line_idx])
        if not match:
            continue
        start = (
            int(match.group(1)) * 3600
            + int(match.group(2)) * 60
            + int(match.group(3))
            + int(match.group(4)) / 1000.0
        )
        text = "\n".join(lines[timestamp_line_idx + 1 :])
        if not text.strip():
            continue
        index_line = (
            lines[0] if timestamp_line_idx == 1 else str(len(cues) + 1)
        )
        cues.append(
            SrtCue(
                index_line=index_line,
                timing_line=lines[timestamp_line_idx],
                text=text,
                start_seconds=start,
            )
        )
    return cues


def render_srt(cues: list[SrtCue]) -> str:
    blocks = [
        f"{cue.index_line}\n{cue.timing_line}\n{cue.text}" for cue in cues
    ]
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def read_text(path: Path) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError(f"Could not decode subtitle file: {path}")


def _visible_normalized_map(text: str) -> tuple[str, list[int]]:
    """Normalized matching text plus, for each kept character, its index in `text`."""
    chars: list[str] = []
    index_map: list[int] = []
    i = 0
    while i < len(text):
        tag = _TAG_RE.match(text, i)
        if tag:
            i = tag.end()
            continue
        ch = text[i]
        if ch in "’‘":
            ch = "'"
        elif ch in "“”":
            ch = '"'
        dashed = ch.translate(_DASH_TO_SPACE_TABLE)
        lowered = dashed.lower()
        stripped = lowered.translate(_STRIP_TABLE)
        if stripped:
            for out in stripped:
                chars.append(out)
                index_map.append(i)
        i += 1
    # Collapse runs of whitespace the same way matching does after strip_markup,
    # but keep a map entry for the first space so spans still land on the source.
    collapsed: list[str] = []
    collapsed_map: list[int] = []
    prev_space = False
    for ch, idx in zip(chars, index_map):
        if ch.isspace():
            if prev_space or not collapsed:
                continue
            collapsed.append(" ")
            collapsed_map.append(idx)
            prev_space = True
        else:
            collapsed.append(ch)
            collapsed_map.append(idx)
            prev_space = False
    while collapsed and collapsed[-1] == " ":
        collapsed.pop()
        collapsed_map.pop()
    return "".join(collapsed), collapsed_map


def _mask_span(original: str, start: int, end: int, style: str) -> str:
    chunk = original[start : end + 1]
    if style == "muted":
        return "[muted]"
    if style == "asterisks":
        return "****"
    out = []
    for ch in chunk:
        out.append("*" if ch.isalnum() else ch)
    return "".join(out)


def censor_text(text: str, matcher: Matcher, style: str) -> str:
    normalized, index_map = _visible_normalized_map(text)
    if not index_map:
        return text
    spans = matcher.spans(normalized)
    if not spans:
        return text
    replacements: list[tuple[int, int, str]] = []
    occupied = [False] * len(text)
    for start, end in spans:
        if start >= len(index_map) or end <= 0:
            continue
        end = min(end, len(index_map))
        orig_start = index_map[start]
        orig_end = index_map[end - 1]
        if any(occupied[orig_start : orig_end + 1]):
            continue
        for i in range(orig_start, orig_end + 1):
            occupied[i] = True
        replacements.append(
            (orig_start, orig_end, _mask_span(text, orig_start, orig_end, style))
        )
    replacements.sort(reverse=True)
    out = text
    for orig_start, orig_end, masked in replacements:
        out = out[:orig_start] + masked + out[orig_end + 1 :]
    return out


def is_kept_cue(
    cue: SrtCue, kept: list[tuple[float, str]]
) -> bool:
    text = normalize_cue_text(strip_markup(cue.text))
    return any(
        text == kept_text
        and abs(cue.start_seconds - kept_start) <= KEPT_CUE_TIME_TOLERANCE_SECONDS
        for kept_start, kept_text in kept
    )


def censor_srt(
    content: str,
    matcher: Matcher,
    kept: list[tuple[float, str]],
    style: str,
) -> str:
    out: list[SrtCue] = []
    for cue in parse_srt(content):
        text = cue.text if is_kept_cue(cue, kept) else censor_text(cue.text, matcher, style)
        out.append(
            SrtCue(
                index_line=cue.index_line,
                timing_line=cue.timing_line,
                text=text,
                start_seconds=cue.start_seconds,
            )
        )
    return render_srt(out)


def is_clean_sidecar(path: Path) -> bool:
    name = path.name.lower()
    return ".clean." in name and name.endswith(".srt")


def sidecar_path(video_path: Path, title: str, language: str) -> Path:
    safe_title = _SAFE_TOKEN.sub("", title) or "Clean"
    safe_lang = _SAFE_TOKEN.sub("", language) or "vol"
    return video_path.with_name(f"{video_path.stem}.{safe_title}.{safe_lang}.srt")


def _lang_candidates(language: str) -> list[str]:
    return _LANG_ALIASES.get(language, [language])


def find_sidecar_subtitle(video_path: Path, language: str) -> Path | None:
    directory = video_path.parent
    if not directory.exists():
        return None
    stem_lower = video_path.stem.lower()
    lower_index = {
        p.name.lower(): p
        for p in directory.glob("*.srt")
        if p.name.lower().startswith(stem_lower) and not is_clean_sidecar(p)
    }
    langs = _lang_candidates(language)
    candidates: list[str] = []
    for lang in langs:
        candidates.extend(
            [
                f"{video_path.stem}.{lang}.srt",
                f"{video_path.stem}.{lang}.hi.srt",
                f"{video_path.stem}.{lang}.sdh.srt",
            ]
        )
    candidates.append(f"{video_path.stem}.srt")
    for candidate in candidates:
        match = lower_index.get(candidate.lower())
        if match is not None:
            return match
    return None


def cached_embedded_path(video_path: Path, language: str) -> Path | None:
    try:
        st = video_path.stat()
    except OSError:
        return None
    key = hashlib.sha1(
        f"{video_path}|{st.st_size}|{int(st.st_mtime)}".encode()
    ).hexdigest()[:20]
    path = EMBEDDED_DIR / f"{key}.{language}.srt"
    return path if path.exists() else None


def extract_embedded_subtitle(video_path: Path, language: str, dest: Path) -> Path | None:
    ffmpeg = os.environ.get("CLEAN_SUBS_FFMPEG", "ffmpeg")
    ffprobe = os.environ.get("CLEAN_SUBS_FFPROBE", "ffprobe")
    try:
        probe = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-select_streams",
                "s",
                "-show_entries",
                "stream=index,codec_name,codec_type:stream_tags:stream_disposition=forced",
                "-of",
                "json",
                str(video_path),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        LOG.info("ffprobe unavailable or failed for %s: %s", video_path, exc)
        return None
    if probe.returncode != 0:
        return None
    streams = json.loads(probe.stdout or "{}").get("streams", [])
    codes = set(_lang_candidates(language))
    candidates: list[int] = []
    for stream in streams:
        if stream.get("codec_type") != "subtitle":
            continue
        tags = {k.lower(): v for k, v in (stream.get("tags") or {}).items()}
        lang = (tags.get("language") or "").lower()
        if lang and lang not in codes:
            continue
        codec = stream.get("codec_name") or ""
        if codec in _IMAGE_CODECS or codec not in _TEXT_CODECS:
            continue
        if (stream.get("disposition") or {}).get("forced"):
            continue
        candidates.append(stream["index"])
    if not candidates:
        # Fall back to the first text subtitle track of any language.
        for stream in streams:
            codec = stream.get("codec_name") or ""
            if stream.get("codec_type") == "subtitle" and codec in _TEXT_CODECS:
                candidates.append(stream["index"])
                break
    if not candidates:
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg, "-v", "error", "-nostdin", "-y", "-i", str(video_path)]
    cmd += ["-map", f"0:{candidates[0]}", "-c:s", "srt", str(dest)]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    except (OSError, subprocess.TimeoutExpired) as exc:
        LOG.info("ffmpeg extract failed for %s: %s", video_path, exc)
        return None
    if result.returncode != 0 or not dest.exists() or dest.stat().st_size == 0:
        return None
    return dest


def resolve_subtitle_source(
    video_path: Path,
    subtitle_path: str | None,
    language: str,
    work_dir: Path,
) -> Path | None:
    if subtitle_path:
        candidate = Path(subtitle_path)
        if candidate.is_file() and not is_clean_sidecar(candidate):
            return candidate
    sidecar = find_sidecar_subtitle(video_path, language)
    if sidecar is not None:
        return sidecar
    cached = cached_embedded_path(video_path, language)
    if cached is not None:
        return cached
    extracted = work_dir / "embedded.srt"
    return extract_embedded_subtitle(video_path, language, extracted)


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        # mkstemp creates 0600 files; media players and library scans need to read sidecars.
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def connect_ro(db_path: Path) -> sqlite3.Connection:
    uri = f"file:{db_path}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def _json_setting(conn: sqlite3.Connection, key: str, default=None):
    row = conn.execute(
        "SELECT value FROM app_settings WHERE key = ?", (key,)
    ).fetchone()
    if row is None:
        return default
    try:
        return json.loads(row[0])
    except (TypeError, json.JSONDecodeError):
        return row[0] if row[0] is not None else default


def load_state() -> dict:
    if not STATE_FILE.exists():
        return {"initialized": False, "titles": {}}
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"initialized": False, "titles": {}}
    data.setdefault("initialized", False)
    data.setdefault("titles", {})
    return data


def save_state(state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    atomic_write(STATE_FILE, json.dumps(state, indent=2, sort_keys=True) + "\n")


def title_key(row: sqlite3.Row) -> str:
    return f"{row['last_processed_at']}|{row['last_processed_wordlist_version']}"


def most_inclusive_severity(levels: str | None) -> str:
    selected = {part.strip() for part in (levels or "child").split(",") if part.strip()}
    if "child" in selected or not selected:
        return "child"
    if "teen" in selected:
        return "teen"
    return "child"


def load_terms(conn: sqlite3.Connection, min_severity: str) -> list[WordTerm]:
    min_rank = SEVERITY_RANK.get(min_severity, 0)
    rows = conn.execute(
        "SELECT term, severity, enabled, match_whole_word FROM wordlist_entries"
    ).fetchall()
    terms: list[WordTerm] = []
    for row in rows:
        if not row["enabled"]:
            continue
        severity = str(row["severity"])
        if SEVERITY_RANK.get(severity, 0) < min_rank:
            continue
        terms.append(
            WordTerm(
                term=row["term"],
                severity=severity,
                match_whole_word=bool(row["match_whole_word"]),
            )
        )
    return terms


def load_kept(conn: sqlite3.Connection, title_id: int) -> list[tuple[float, str]]:
    try:
        rows = conn.execute(
            "SELECT start_seconds, normalized_text FROM kept_cues WHERE title_id = ?",
            (title_id,),
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    return [(float(row["start_seconds"]), row["normalized_text"]) for row in rows]


def refresh_jellyfin(config: Config) -> None:
    if not config.jellyfin_url or not config.jellyfin_api_key:
        return
    url = config.jellyfin_url.rstrip("/") + "/Library/Refresh"
    request = urllib.request.Request(
        url,
        data=b"",
        method="POST",
        headers={"X-Emby-Token": config.jellyfin_api_key},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            LOG.info("Jellyfin library refresh: HTTP %s", response.status)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        LOG.warning("Jellyfin library refresh failed: %s", exc)


def process_title(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    config: Config,
    settings: dict,
    work_dir: Path,
) -> Path | None:
    video_path = Path(row["video_path"])
    if not video_path.is_file():
        LOG.warning("Video missing for title %s: %s", row["id"], video_path)
        return None
    language = (
        row["subtitle_language"]
        or settings.get("default_subtitle_language")
        or "en"
    )
    source = resolve_subtitle_source(
        video_path, row["subtitle_path"], str(language), work_dir
    )
    if source is None:
        LOG.warning(
            "No subtitle source for title %s (%s); skipping clean sidecar",
            row["id"],
            video_path,
        )
        return None
    title = config.title or settings.get("clean_track_title") or "Clean"
    lang_tag = config.language or settings.get("clean_track_language") or "vol"
    dest = sidecar_path(video_path, str(title), str(lang_tag))
    matcher = Matcher(load_terms(conn, most_inclusive_severity(row["severity_levels"])))
    kept = load_kept(conn, int(row["id"]))
    censored = censor_srt(read_text(source), matcher, kept, config.censor_style)
    atomic_write(dest, censored)
    LOG.info("Wrote clean subtitle %s from %s", dest, source)
    return dest


def done_titles(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT id, media_type, display_name, video_path, subtitle_path,
               subtitle_language, status, severity_levels, has_clean_track,
               last_processed_at, last_processed_wordlist_version
        FROM titles
        WHERE has_clean_track = 1
          AND last_processed_at IS NOT NULL
        """
    ).fetchall()


def poll(config: Config, backfill: bool = False) -> int:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    HEARTBEAT.write_text(str(time.time()), encoding="utf-8")
    if not config.enabled and not backfill:
        return 0
    if not DB_PATH.exists():
        LOG.info("Database not ready: %s", DB_PATH)
        return 0

    wrote = 0
    conn = connect_ro(DB_PATH)
    try:
        settings = {
            "clean_track_title": _json_setting(conn, "clean_track_title", "Clean"),
            "clean_track_language": _json_setting(conn, "clean_track_language", "vol"),
            "default_subtitle_language": _json_setting(
                conn, "default_subtitle_language", "en"
            ),
        }
        state = load_state()
        titles = done_titles(conn)
        if not state["initialized"] and not backfill:
            for row in titles:
                dest = sidecar_path(
                    Path(row["video_path"]),
                    str(config.title or settings["clean_track_title"] or "Clean"),
                    str(config.language or settings["clean_track_language"] or "vol"),
                )
                state["titles"][str(row["id"])] = {
                    "key": title_key(row),
                    "generated": dest.is_file(),
                    "output": str(dest),
                }
            state["initialized"] = True
            save_state(state)
            LOG.info(
                "Clean subtitle watcher ready; %s title(s) already processed",
                len(titles),
            )
            return 0

        with tempfile.TemporaryDirectory(prefix="clean-subs-") as tmp:
            work_dir = Path(tmp)
            for row in titles:
                tid = str(row["id"])
                key = title_key(row)
                previous = state["titles"].get(tid) or {}
                dest = sidecar_path(
                    Path(row["video_path"]),
                    str(config.title or settings["clean_track_title"] or "Clean"),
                    str(config.language or settings["clean_track_language"] or "vol"),
                )
                key_changed = previous.get("key") != key
                missing = not dest.is_file()
                new_title = tid not in state["titles"]
                should = (
                    backfill
                    or key_changed
                    or new_title
                    or (previous.get("generated") and missing)
                )
                if not should:
                    continue
                if dest.is_file() and not backfill and not key_changed:
                    # Leave a sidecar that is already there unless this title
                    # was reprocessed or the user asked for a backfill.
                    state["titles"][tid] = {
                        "key": key,
                        "generated": bool(previous.get("generated")),
                        "output": str(dest),
                    }
                    continue
                try:
                    written = process_title(conn, row, config, settings, work_dir)
                except Exception:
                    LOG.exception("Failed to write clean subtitle for title %s", tid)
                    continue
                if written is None:
                    continue
                state["titles"][tid] = {
                    "key": key,
                    "generated": True,
                    "output": str(written),
                }
                wrote += 1
        state["initialized"] = True
        save_state(state)
    finally:
        conn.close()
    if wrote:
        refresh_jellyfin(config)
    return wrote


def watch_loop(config: Config) -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s clean_subs %(levelname)s %(message)s",
    )
    LOG.info("Starting clean subtitle watcher")
    pending_backfill = config.backfill or BACKFILL_FLAG.exists()
    while True:
        try:
            if BACKFILL_FLAG.exists():
                pending_backfill = True
            poll(config, backfill=pending_backfill)
            if pending_backfill:
                pending_backfill = False
                try:
                    BACKFILL_FLAG.unlink()
                except OSError:
                    pass
        except Exception:
            LOG.exception("Clean subtitle poll failed")
        time.sleep(POLL_SECONDS)


def main(argv: list[str]) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s clean_subs %(levelname)s %(message)s",
    )
    config = env_config()
    if "--backfill" in argv:
        poll(config, backfill=True)
        return 0
    if "--once" in argv:
        poll(config, backfill=config.backfill)
        return 0
    watch_loop(config)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
