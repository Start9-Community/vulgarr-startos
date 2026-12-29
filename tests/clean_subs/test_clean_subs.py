"""Unit tests for the StartOS clean-subtitle sidecar watcher."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "image"))

import clean_subs  # noqa: E402


SAMPLE_SRT = """1
00:00:01,000 --> 00:00:03,000
Hello there.

2
00:00:04,000 --> 00:00:06,500
What the <i>god damn</i> hell
was that?

3
00:00:07,000 --> 00:00:09,000
Goddammit, keep going.
"""


def write_db(path: Path, **overrides) -> None:
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE titles (
            id INTEGER PRIMARY KEY,
            media_type TEXT,
            display_name TEXT,
            video_path TEXT,
            subtitle_path TEXT,
            subtitle_language TEXT,
            status TEXT,
            severity_levels TEXT,
            has_clean_track INTEGER,
            last_processed_at TEXT,
            last_processed_wordlist_version INTEGER
        );
        CREATE TABLE processing_jobs (
            id INTEGER PRIMARY KEY,
            title_id INTEGER,
            state TEXT,
            trigger_source TEXT,
            wordlist_version INTEGER,
            finished_at TEXT
        );
        CREATE TABLE wordlist_entries (
            id INTEGER PRIMARY KEY,
            term TEXT,
            severity TEXT,
            enabled INTEGER,
            match_whole_word INTEGER
        );
        CREATE TABLE kept_cues (
            id INTEGER PRIMARY KEY,
            title_id INTEGER,
            start_seconds REAL,
            normalized_text TEXT
        );
        CREATE TABLE app_settings (
            key TEXT PRIMARY KEY,
            value TEXT
        );
        """
    )
    settings = {
        "clean_track_language": "vol",
        "clean_track_title": "Clean",
        "default_subtitle_language": "en",
        "wordlist_version": 1,
    }
    settings.update(overrides.get("settings", {}))
    for key, value in settings.items():
        conn.execute(
            "INSERT INTO app_settings(key, value) VALUES (?, ?)",
            (key, json.dumps(value)),
        )
    for term, severity, whole in overrides.get(
        "words",
        [
            ("hell", "teen", 1),
            ("god damn", "teen", 1),
            ("goddammit", "teen", 1),
            ("gawd damn", "teen", 1),
            ("damn", "child", 1),
            ("scunthorpe", "teen", 0),
        ],
    ):
        conn.execute(
            "INSERT INTO wordlist_entries(term, severity, enabled, match_whole_word) VALUES (?, ?, 1, ?)",
            (term, severity, whole),
        )
    conn.commit()
    conn.close()


class ParseAndMatchTests(unittest.TestCase):
    def test_parse_srt_keeps_timing_and_tags(self):
        cues = clean_subs.parse_srt(SAMPLE_SRT)
        self.assertEqual(len(cues), 3)
        self.assertEqual(cues[1].timing_line, "00:00:04,000 --> 00:00:06,500")
        self.assertIn("<i>god damn</i>", cues[1].text)
        self.assertEqual(cues[1].start_seconds, 4.0)

    def test_whole_word_does_not_match_substring(self):
        matcher = clean_subs.Matcher(
            [clean_subs.WordTerm("hell", "teen", True)]
        )
        self.assertEqual(matcher.spans("hello there"), [])
        self.assertTrue(matcher.spans("what the hell"))

    def test_substring_match_when_whole_word_off(self):
        matcher = clean_subs.Matcher(
            [clean_subs.WordTerm("hell", "teen", False)]
        )
        self.assertTrue(matcher.spans("hello there"))

    def test_multi_word_phrases(self):
        matcher = clean_subs.Matcher(
            [
                clean_subs.WordTerm("god damn", "teen", True),
                clean_subs.WordTerm("goddammit", "teen", True),
                clean_subs.WordTerm("gawd damn", "teen", True),
            ]
        )
        self.assertTrue(matcher.spans("god damn it"))
        self.assertTrue(matcher.spans("Goddammit!"))
        self.assertTrue(matcher.spans("gawd damn"))
        self.assertEqual(matcher.spans("god bless"), [])

    def test_html_tags_preserved_and_phrase_masked(self):
        matcher = clean_subs.Matcher(
            [clean_subs.WordTerm("god damn", "teen", True)]
        )
        out = clean_subs.censor_text(
            "What the <i>god damn</i> hell", matcher, "length"
        )
        self.assertIn("<i>", out)
        self.assertIn("</i>", out)
        self.assertNotIn("god damn", out.lower())
        self.assertIn("*** ****", out)

    def test_kept_cue_left_alone(self):
        matcher = clean_subs.Matcher(
            [clean_subs.WordTerm("hell", "teen", True)]
        )
        kept = [(4.0, clean_subs.normalize_cue_text("What the god damn hell was that?"))]
        # Use the cleaned form Vulgarr stores.
        cues = clean_subs.parse_srt(SAMPLE_SRT)
        kept_text = clean_subs.normalize_cue_text(clean_subs.strip_markup(cues[1].text))
        kept = [(4.0, kept_text)]
        out = clean_subs.censor_srt(SAMPLE_SRT, matcher, kept, "length")
        self.assertIn("hell", out)
        self.assertIn("00:00:04,000 --> 00:00:06,500", out)

    def test_sidecar_name(self):
        video = Path("/mnt/volumes/Media/Movies/Sample (2020)/Sample.mkv")
        dest = clean_subs.sidecar_path(video, "Clean", "vol")
        self.assertEqual(dest.name, "Sample.Clean.vol.srt")


class SourceAndStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.media = self.root / "media"
        self.media.mkdir()
        self.data = self.root / "data"
        self.data.mkdir()
        self.db = self.data / "app.db"
        write_db(self.db)
        clean_subs.DATA_DIR = self.data
        clean_subs.DB_PATH = self.db
        clean_subs.STATE_DIR = self.data / "clean_subs"
        clean_subs.EMBEDDED_DIR = self.data / "embedded_subs"
        clean_subs.STATE_FILE = clean_subs.STATE_DIR / "state.json"
        clean_subs.REBUILD_FLAG = clean_subs.STATE_DIR / "rebuild"
        self.video = self.media / "Sample.mkv"
        self.video.write_bytes(b"not a real video")
        self.config = clean_subs.Config()
        clean_subs._retry_at.clear()

    def tearDown(self):
        self.tmp.cleanup()

    def add_title(self, **fields):
        conn = sqlite3.connect(self.db)
        values = {
            "id": 1,
            "media_type": "movie",
            "display_name": "Sample",
            "video_path": str(self.video),
            "subtitle_path": None,
            "subtitle_language": "en",
            "status": "done",
            "severity_levels": "child",
            "has_clean_track": 1,
            "last_processed_at": "2026-12-27 01:00:00",
            "last_processed_wordlist_version": 1,
        }
        values.update(fields)
        conn.execute(
            """
            INSERT INTO titles(
                id, media_type, display_name, video_path, subtitle_path,
                subtitle_language, status, severity_levels, has_clean_track,
                last_processed_at, last_processed_wordlist_version
            ) VALUES (
                :id, :media_type, :display_name, :video_path, :subtitle_path,
                :subtitle_language, :status, :severity_levels, :has_clean_track,
                :last_processed_at, :last_processed_wordlist_version
            )
            """,
            values,
        )
        conn.commit()
        conn.close()

    def test_prefers_titles_subtitle_path(self):
        preferred = self.media / "custom.en.srt"
        preferred.write_text(SAMPLE_SRT, encoding="utf-8")
        other = self.media / "Sample.en.srt"
        other.write_text("1\n00:00:01,000 --> 00:00:02,000\nother\n", encoding="utf-8")
        source = clean_subs.resolve_subtitle_source(
            self.video, str(preferred), "en", self.root, self.media / "Sample.Clean.vol.srt"
        )
        self.assertEqual(source, preferred)

    def test_skips_existing_clean_sidecar_as_source(self):
        clean = self.media / "Sample.Clean.vol.srt"
        clean.write_text(SAMPLE_SRT, encoding="utf-8")
        english = self.media / "Sample.en.srt"
        english.write_text(SAMPLE_SRT, encoding="utf-8")
        source = clean_subs.resolve_subtitle_source(
            self.video, str(clean), "en", self.root, self.media / "Sample.Clean.vol.srt"
        )
        self.assertEqual(source, english)

    def test_falls_back_to_nearby_english_srt(self):
        english = self.media / "Sample.en.srt"
        english.write_text(SAMPLE_SRT, encoding="utf-8")
        source = clean_subs.resolve_subtitle_source(
            self.video, None, "en", self.root, self.media / "Sample.Clean.vol.srt"
        )
        self.assertEqual(source, english)

    def test_falls_back_to_embedded_cache(self):
        clean_subs.EMBEDDED_DIR.mkdir()
        st = self.video.stat()
        key = clean_subs.hashlib.sha1(
            f"{self.video}|{st.st_size}|{int(st.st_mtime)}".encode()
        ).hexdigest()[:20]
        cached = clean_subs.EMBEDDED_DIR / f"{key}.en.srt"
        cached.write_text(SAMPLE_SRT, encoding="utf-8")
        source = clean_subs.resolve_subtitle_source(
            self.video, None, "en", self.root, self.media / "Sample.Clean.vol.srt"
        )
        self.assertEqual(source, cached)

    def test_atomic_write_and_output_name(self):
        dest = self.media / "Sample.Clean.vol.srt"
        clean_subs.atomic_write(dest, "1\n00:00:01,000 --> 00:00:02,000\nHi\n")
        self.assertTrue(dest.is_file())
        self.assertEqual(dest.stat().st_mode & 0o777, 0o644)
        leftovers = list(self.media.glob("*.tmp"))
        self.assertEqual(leftovers, [])

    def test_baseline_then_new_title_and_wordlist_bump(self):
        english = self.media / "Sample.en.srt"
        english.write_text(SAMPLE_SRT, encoding="utf-8")
        self.add_title()
        # First poll records the already-processed title and writes nothing.
        self.assertEqual(clean_subs.poll(self.config), 0)
        sidecar = self.media / "Sample.Clean.vol.srt"
        self.assertFalse(sidecar.exists())

        video2 = self.media / "Episode.mkv"
        video2.write_bytes(b"episode")
        (self.media / "Episode.en.srt").write_text(SAMPLE_SRT, encoding="utf-8")
        self.add_title(
            id=2,
            media_type="episode",
            display_name="Show - S01E01",
            video_path=str(video2),
            last_processed_at="2026-12-27 02:00:00",
        )
        self.assertEqual(clean_subs.poll(self.config), 1)
        episode_sidecar = self.media / "Episode.Clean.vol.srt"
        self.assertTrue(episode_sidecar.is_file())
        body = episode_sidecar.read_text(encoding="utf-8")
        self.assertIn("<i>", body)
        self.assertNotIn("god damn", body.lower())

        # Word list version bump without reprocessing does not rewrite.
        before = episode_sidecar.read_text(encoding="utf-8")
        conn = sqlite3.connect(self.db)
        conn.execute(
            "UPDATE app_settings SET value = ? WHERE key = 'wordlist_version'",
            (json.dumps(2),),
        )
        conn.commit()
        conn.close()
        self.assertEqual(clean_subs.poll(self.config), 0)
        self.assertEqual(episode_sidecar.read_text(encoding="utf-8"), before)

        # Reprocessing updates last_processed_wordlist_version and regenerates.
        conn = sqlite3.connect(self.db)
        conn.execute(
            "UPDATE titles SET last_processed_wordlist_version = 2, last_processed_at = ? WHERE id = 2",
            ("2026-12-27 03:00:00",),
        )
        conn.commit()
        conn.close()
        self.assertEqual(clean_subs.poll(self.config), 1)

    def test_rebuild_writes_existing_title(self):
        english = self.media / "Sample.en.srt"
        english.write_text(SAMPLE_SRT, encoding="utf-8")
        self.add_title()
        clean_subs.poll(self.config)  # baseline
        self.assertEqual(clean_subs.poll(self.config, rebuild=True), 1)
        sidecar = self.media / "Sample.Clean.vol.srt"
        self.assertTrue(sidecar.is_file())
        body = sidecar.read_text(encoding="utf-8")
        self.assertIn("Hello there.", body)
        self.assertNotIn(" hell", body.lower())
        self.assertIn("****", body)

    def test_title_with_clean_in_its_name(self):
        video = self.media / "Come.Clean.2021.mkv"
        video.write_bytes(b"movie")
        english = self.media / "Come.Clean.2021.en.srt"
        english.write_text(SAMPLE_SRT, encoding="utf-8")
        clean_subs.poll(self.config)
        self.add_title(video_path=str(video), subtitle_path=str(english))
        self.assertEqual(clean_subs.poll(self.config), 1)
        self.assertTrue((self.media / "Come.Clean.2021.Clean.vol.srt").is_file())

    def test_title_without_subtitles_is_tried_once(self):
        clean_subs.poll(self.config)
        self.add_title()
        with mock.patch.object(
            clean_subs, "extract_embedded_subtitle", return_value=None
        ) as extract:
            clean_subs.poll(self.config)
            clean_subs.poll(self.config)
        extract.assert_called_once()

    def test_failed_write_stays_pending_until_storage_is_writable(self):
        english = self.media / "Sample.en.srt"
        english.write_text(SAMPLE_SRT, encoding="utf-8")
        clean_subs.poll(self.config)
        self.add_title()
        with mock.patch.object(
            clean_subs, "process_title", side_effect=PermissionError("not writable")
        ) as process:
            self.assertEqual(clean_subs.poll(self.config), 0)
            self.assertEqual(clean_subs.poll(self.config), 0)
            process.assert_called_once()
        clean_subs._retry_at.clear()  # a restart, or the delay running out
        self.assertEqual(clean_subs.poll(self.config), 1)
        self.assertTrue((self.media / "Sample.Clean.vol.srt").is_file())

    def test_completed_rebuild_clears_previous_failure_delay(self):
        (self.media / "Sample.en.srt").write_text(SAMPLE_SRT, encoding="utf-8")
        clean_subs.poll(self.config)
        self.add_title()
        with mock.patch.object(clean_subs.time, "monotonic", return_value=1000):
            with mock.patch.object(clean_subs, "process_title", side_effect=PermissionError):
                self.assertEqual(clean_subs.poll(self.config), 0)
            self.assertEqual(clean_subs.poll(self.config, rebuild=True), 1)
            (self.media / "Sample.Clean.vol.srt").unlink()
            self.assertEqual(clean_subs.poll(self.config), 1)

    def test_failed_extraction_is_not_taken_for_missing_subtitles(self):
        clean_subs.poll(self.config)
        self.add_title()
        with mock.patch.object(
            clean_subs.subprocess, "run", side_effect=OSError("read error")
        ):
            self.assertEqual(clean_subs.poll(self.config), 0)
        clean_subs._retry_at.clear()
        (self.media / "Sample.en.srt").write_text(SAMPLE_SRT, encoding="utf-8")
        self.assertEqual(clean_subs.poll(self.config), 1)

    def test_rebuild_of_an_offline_title_stays_pending(self):
        (self.media / "Sample.en.srt").write_text(SAMPLE_SRT, encoding="utf-8")
        self.add_title()
        clean_subs.poll(self.config)
        self.video.unlink()
        self.assertEqual(clean_subs.poll(self.config, rebuild=True), 0)
        self.video.write_bytes(b"back online")
        self.assertEqual(clean_subs.poll(self.config), 1)

    def test_offline_storage_is_tried_again(self):
        english = self.media / "Sample.en.srt"
        english.write_text(SAMPLE_SRT, encoding="utf-8")
        clean_subs.poll(self.config)
        self.add_title()
        self.video.unlink()
        self.assertEqual(clean_subs.poll(self.config), 0)
        self.video.write_bytes(b"back online")
        self.assertEqual(clean_subs.poll(self.config), 1)

    def test_readonly_connection(self):
        conn = clean_subs.connect_ro(self.db)
        with self.assertRaises(sqlite3.OperationalError):
            conn.execute("INSERT INTO app_settings(key, value) VALUES ('x', '1')")
        conn.close()


if __name__ == "__main__":
    unittest.main()
