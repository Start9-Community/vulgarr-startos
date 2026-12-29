"""patches/0004-mp4-chapter-track.patch, run alongside Vulgarr's own tests."""

import asyncio
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.domain import Severity
from app.mux import remux, scene_blur

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg and ffprobe are required",
)


def _run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, capture_output=True)


def _probe(path: Path) -> dict:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            "-show_chapters",
            str(path),
        ]
    )
    return json.loads(out)


def _write_chaptered_mp4(path: Path) -> None:
    base = path.with_name("base.mp4")
    meta = path.with_name("chapters.txt")
    _run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=160x90:rate=5:duration=3",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=3",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-c:a",
            "aac",
            "-shortest",
            str(base),
        ]
    )
    meta.write_text(
        ";FFMETADATA1\n"
        "[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=1500\ntitle=Intro\n"
        "[CHAPTER]\nTIMEBASE=1/1000\nSTART=1500\nEND=3000\ntitle=Main\n"
    )
    _run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(base),
            "-i",
            str(meta),
            "-map_metadata",
            "1",
            "-map_chapters",
            "1",
            "-codec",
            "copy",
            str(path),
        ]
    )


def test_only_chapter_text_is_excluded_from_copy():
    probe = {
        "streams": [
            {"index": 0, "codec_type": "video"},
            {"index": 1, "codec_type": "audio"},
            {"index": 2, "codec_type": "data", "codec_tag_string": "text"},
            {"index": 3, "codec_type": "data", "codec_tag_string": "gpmd"},
        ],
        "chapters": [{"id": 0}],
    }
    assert remux._skip_maps(probe, 1) == ["-map", "-1:2"]
    assert [s["index"] for s in remux._counted_streams(probe)] == [0, 1, 3]


def test_verify_output_accepts_an_mp4_chapter_track(monkeypatch, tmp_path):
    original = {
        "format": {"duration": "2"},
        "streams": [
            {"codec_type": "video"},
            {"codec_type": "audio"},
        ],
        "chapters": [{"id": 0}, {"id": 1}],
    }
    produced = {
        "format": {"duration": "2"},
        "streams": [
            {"codec_type": "video"},
            {"codec_type": "audio"},
            {"codec_type": "audio"},
            {"index": 3, "codec_type": "data", "codec_tag_string": "text"},
        ],
        "chapters": [{"id": 0}, {"id": 1}],
    }

    async def fake_probe(*_):
        return produced

    async def fake_run(*_args, **_kwargs):
        return 0, "", ""

    monkeypatch.setattr(remux, "probe", fake_probe)
    monkeypatch.setattr(remux, "_run", fake_run)
    asyncio.run(
        remux.verify_output(
            ffmpeg_bin="ffmpeg",
            ffprobe_bin="ffprobe",
            original_probe=original,
            tmp_path=tmp_path / "out.mp4",
            new_track_output_indices=[1],
        )
    )


def test_verify_output_still_catches_a_missing_audio_stream(monkeypatch, tmp_path):
    original = {
        "format": {"duration": "2"},
        "streams": [{"codec_type": "video"}, {"codec_type": "audio"}, {"codec_type": "data"}],
        "chapters": [{"id": 0}],
    }
    produced = {
        "format": {"duration": "2"},
        "streams": [{"codec_type": "video"}, {"codec_type": "audio"}, {"codec_type": "data"}],
        "chapters": [{"id": 0}],
    }

    async def fake_probe(*_):
        return produced

    monkeypatch.setattr(remux, "probe", fake_probe)
    with pytest.raises(remux.RemuxError, match="Stream count mismatch"):
        asyncio.run(
            remux.verify_output(
                ffmpeg_bin="ffmpeg",
                ffprobe_bin="ffprobe",
                original_probe=original,
                tmp_path=tmp_path / "out.mp4",
                new_track_output_indices=[1],
            )
        )


def test_verify_output_catches_dropped_chapters(monkeypatch, tmp_path):
    original = {
        "format": {"duration": "2"},
        "streams": [{"codec_type": "video"}, {"codec_type": "audio"}],
        "chapters": [{"id": 0}, {"id": 1}],
    }
    produced = {
        "format": {"duration": "2"},
        "streams": [
            {"codec_type": "video"},
            {"codec_type": "audio"},
            {"codec_type": "audio"},
        ],
        "chapters": [],
    }

    async def fake_probe(*_):
        return produced

    monkeypatch.setattr(remux, "probe", fake_probe)
    with pytest.raises(remux.RemuxError, match="Chapter count mismatch"):
        asyncio.run(
            remux.verify_output(
                ffmpeg_bin="ffmpeg",
                ffprobe_bin="ffprobe",
                original_probe=original,
                tmp_path=tmp_path / "out.mp4",
                new_track_output_indices=[1],
            )
        )


def test_mp4_with_chapters_remuxes_and_keeps_them(tmp_path):
    video = tmp_path / "movie.mp4"
    _write_chaptered_mp4(video)
    source = _probe(video)
    assert len(source.get("chapters") or []) == 2
    assert any(s.get("codec_type") == "data" for s in source["streams"])

    plan = remux.plan_audio_streams(source, "Clean", num_new_tracks=1)
    tmp_out = asyncio.run(
        remux.build_clean_track(
            video_path=video,
            intervals_by_level=[(Severity.child, [])],
            ffmpeg_bin="ffmpeg",
            plan=plan,
            total_duration=float(source["format"]["duration"]),
            clean_track_title="Clean",
            clean_track_language="vol",
            skip_maps=remux._skip_maps(source, 0),
        )
    )
    asyncio.run(
        remux.verify_output(
            ffmpeg_bin="ffmpeg",
            ffprobe_bin="ffprobe",
            original_probe=source,
            tmp_path=tmp_out,
            new_track_output_indices=plan.new_track_output_indices,
        )
    )
    output = _probe(tmp_out)
    assert len(output.get("chapters") or []) == 2
    assert [c["tags"]["title"] for c in output["chapters"]] == ["Intro", "Main"]
    data_streams = [s for s in output["streams"] if s.get("codec_type") == "data"]
    assert len(data_streams) == 1
    audio = [s for s in output["streams"] if s.get("codec_type") == "audio"]
    assert len(audio) == 2


def test_video_filter_output_keeps_chapters_and_passes_its_check(tmp_path):
    source = tmp_path / "movie.mp4"
    _write_chaptered_mp4(source)
    video = tmp_path / "video.mkv"
    _run(["ffmpeg", "-v", "error", "-y", "-i", str(source), "-map", "0:v", "-map_chapters", "-1", "-c", "copy", str(video)])
    out = tmp_path / "edit.mp4"

    async def build_and_check():
        original = await remux.probe("ffprobe", source)
        await scene_blur._mux_final_output(
            ffmpeg_bin="ffmpeg",
            video_path=source,
            concatenated_video_path=video,
            concatenated_audio_path=None,
            audio_streams=remux._audio_streams(original),
            out_path=out,
            timeout=60,
            skip_maps=remux._skip_maps(original, 1),
        )
        await scene_blur.verify_blurred_output(
            ffmpeg_bin="ffmpeg",
            ffprobe_bin="ffprobe",
            original_probe=original,
            tmp_path=out,
            blurred_windows=[],
        )

    asyncio.run(build_and_check())
    assert [chapter["tags"]["title"] for chapter in _probe(out)["chapters"]] == ["Intro", "Main"]


@pytest.mark.parametrize(
    ("lost", "message"), [("telemetry", "Stream count mismatch"), ("chapters", "Chapter count mismatch")]
)
def test_video_filter_rejects_lost_telemetry_or_chapters(monkeypatch, tmp_path, lost, message):
    ordinary_streams = [
        {"index": 0, "codec_type": "video"},
        {"index": 1, "codec_type": "audio"},
    ]
    telemetry = {"index": 2, "codec_type": "data", "codec_tag_string": "gpmd"}
    chapter_text = {"index": 3, "codec_type": "data", "codec_tag_string": "text"}
    original = {
        "format": {"duration": "2"},
        "streams": [*ordinary_streams, telemetry, chapter_text],
        "chapters": [{"id": 0}],
    }
    produced = {
        **original,
        "streams": [*ordinary_streams, chapter_text] if lost == "telemetry" else [*ordinary_streams, telemetry],
        "chapters": [] if lost == "chapters" else original["chapters"],
    }

    async def fake_probe(*_):
        return produced

    monkeypatch.setattr(scene_blur, "probe", fake_probe)
    with pytest.raises(remux.RemuxError, match=message):
        asyncio.run(
            scene_blur.verify_blurred_output(
                ffmpeg_bin="ffmpeg",
                ffprobe_bin="ffprobe",
                original_probe=original,
                tmp_path=tmp_path / "out.mp4",
                blurred_windows=[],
            )
        )
