import io
import json
import os
import tempfile
from dataclasses import dataclass
from datetime import timedelta
from typing import Dict, List, Optional, Tuple

import requests
from dotenv import load_dotenv
from pydub import AudioSegment


@dataclass
class RecognizedTrack:
	start_seconds: float
	title: str
	artist: str
	album: Optional[str]
	acrid: Optional[str]
	service_link: Optional[str]

	def key(self) -> Tuple[str, str]:
		return (self.title.lower().strip(), self.artist.lower().strip())


def seconds_to_hhmmss(seconds: float) -> str:
	return str(timedelta(seconds=int(seconds)))


def _download_audio(url: str, tmp_dir: str) -> str:
	out_tmpl = os.path.join(tmp_dir, "%(title)s.%(id)s.%(ext)s")
	cmd = [
		"python",
		"-m",
		"yt_dlp",
		"-f",
		"bestaudio/best",
		"--extract-audio",
		"--audio-format",
		"mp3",
		"--audio-quality",
		"0",
		"-o",
		out_tmpl,
		url,
	]
	extra = os.environ.get("YTDLP_OPTS", "").strip()
	if extra:
		cmd[3:3] = extra.split()

	import subprocess
	proc = subprocess.run(cmd, capture_output=True, text=True)
	if proc.returncode != 0:
		raise RuntimeError(proc.stderr or proc.stdout)

	candidates = [
		os.path.join(tmp_dir, f)
		for f in os.listdir(tmp_dir)
		if f.lower().endswith(".mp3")
	]
	if not candidates:
		raise FileNotFoundError("No MP3 found after yt-dlp run")
	candidates.sort(key=lambda p: os.path.getsize(p), reverse=True)
	return candidates[0]


def _slice_samples(audio_path: str, interval_sec: int, duration_sec: int, max_samples: int) -> List[Tuple[float, AudioSegment]]:
	audio = AudioSegment.from_file(audio_path)
	length_ms = len(audio)
	interval_ms = interval_sec * 1000
	duration_ms = duration_sec * 1000
	samples: List[Tuple[float, AudioSegment]] = []
	start_ms = 0
	while start_ms < length_ms and len(samples) < max_samples:
		end_ms = min(start_ms + duration_ms, length_ms)
		segment = audio[start_ms:end_ms]
		if len(segment) >= 2000:
			samples.append((start_ms / 1000.0, segment))
		start_ms += interval_ms
	return samples


def _audd_recognize(segment: AudioSegment, api_key: str) -> Optional[Dict]:
	buf = io.BytesIO()
	segment.export(buf, format="mp3", bitrate="192k")
	buf.seek(0)
	files = {"file": ("sample.mp3", buf, "audio/mpeg")}
	data = {"api_token": api_key, "return": "spotify,deezer,apple_music"}
	try:
		resp = requests.post("https://api.audd.io/", data=data, files=files, timeout=30)
		resp.raise_for_status()
		return resp.json()
	except Exception:
		return None


def _parse_audd_result(payload: Dict) -> Optional[Dict]:
	if not payload or payload.get("status") != "success":
		return None
	result = payload.get("result")
	if not result:
		return None
	return {
		"title": result.get("title"),
		"artist": result.get("artist"),
		"album": (result.get("album") or {}).get("title") if isinstance(result.get("album"), dict) else result.get("album"),
		"acrid": result.get("acrid"),
		"link": result.get("song_link") or (result.get("spotify", {}) or {}).get("external_urls", {}).get("spotify"),
	}


def _dedupe_tracks(tracks: List[RecognizedTrack]) -> List[RecognizedTrack]:
	seen: Dict[Tuple[str, str], RecognizedTrack] = {}
	for t in tracks:
		k = t.key()
		if k not in seen or t.start_seconds < seen[k].start_seconds:
			seen[k] = t
	return sorted(seen.values(), key=lambda x: x.start_seconds)


def extract_songs_from_url(url: str, interval: int = 15, duration: int = 6, max_samples: int = 200, api_key: Optional[str] = None) -> List[RecognizedTrack]:
	load_dotenv()
	api = api_key or os.getenv("AUDD_API_KEY")
	if not api:
		raise RuntimeError("AUDD_API_KEY not set")
	with tempfile.TemporaryDirectory() as tmp:
		audio_path = _download_audio(url, tmp)
		samples = _slice_samples(audio_path, interval, duration, max_samples)
		tracks: List[RecognizedTrack] = []
		for start_sec, seg in samples:
			payload = _audd_recognize(seg, api)
			info = _parse_audd_result(payload) if payload else None
			if info and info.get("title") and info.get("artist"):
				tracks.append(
					RecognizedTrack(
						start_seconds=start_sec,
						title=info["title"],
						artist=info["artist"],
						album=info.get("album"),
						acrid=info.get("acrid"),
						service_link=info.get("link"),
					)
				)
		return _dedupe_tracks(tracks)
