import argparse
import csv
import io
import json
import os
import shutil
import tempfile
from dataclasses import dataclass
from datetime import timedelta
from typing import Dict, List, Optional, Tuple

import requests
from dotenv import load_dotenv
from pydub import AudioSegment
from rich.console import Console
from rich.progress import Progress


console = Console()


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


def download_audio(url: str, tmp_dir: str) -> str:
	"""Download video audio as mp3 via yt-dlp and return the file path."""
	console.log("Downloading audio with yt-dlp...")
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
	# Allow user to pass extra options via env (e.g., cookies)
	extra = os.environ.get("YTDLP_OPTS", "").strip()
	if extra:
		cmd[3:3] = extra.split()

	import subprocess
	proc = subprocess.run(cmd, capture_output=True, text=True)
	if proc.returncode != 0:
		raise RuntimeError(f"yt-dlp failed: {proc.stderr or proc.stdout}")

	# Find the mp3 produced
	candidates = [
		os.path.join(tmp_dir, f)
		for f in os.listdir(tmp_dir)
		if f.lower().endswith(".mp3")
	]
	if not candidates:
		raise FileNotFoundError("No MP3 found after yt-dlp run")
	# Choose the largest mp3 (best quality)
	candidates.sort(key=lambda p: os.path.getsize(p), reverse=True)
	console.log(f"Downloaded audio: {os.path.basename(candidates[0])}")
	return candidates[0]


def slice_samples(audio_path: str, interval_sec: int, duration_sec: int, max_samples: int) -> List[Tuple[float, AudioSegment]]:
	"""Return list of (start_seconds, segment)."""
	console.log("Loading audio...")
	audio = AudioSegment.from_file(audio_path)
	length_ms = len(audio)
	interval_ms = interval_sec * 1000
	duration_ms = duration_sec * 1000

	samples: List[Tuple[float, AudioSegment]] = []
	start_ms = 0
	while start_ms < length_ms and len(samples) < max_samples:
		end_ms = min(start_ms + duration_ms, length_ms)
		segment = audio[start_ms:end_ms]
		if len(segment) >= 2000:  # at least 2s to be useful
			samples.append((start_ms / 1000.0, segment))
		start_ms += interval_ms
	return samples


def audd_recognize(segment: AudioSegment, api_key: str) -> Optional[Dict]:
	"""Send an audio segment to AudD and return the result JSON or None."""
	buf = io.BytesIO()
	segment.export(buf, format="mp3", bitrate="192k")
	buf.seek(0)
	files = {"file": ("sample.mp3", buf, "audio/mpeg")}
	data = {"api_token": api_key, "return": "spotify,deezer,apple_music"}
	try:
		resp = requests.post("https://api.audd.io/", data=data, files=files, timeout=30)
		resp.raise_for_status()
		payload = resp.json()
		return payload
	except Exception as e:
		console.log(f"AudD error: {e}")
		return None


def parse_audd_result(payload: Dict) -> Optional[Dict]:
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


def dedupe_tracks(tracks: List[RecognizedTrack]) -> List[RecognizedTrack]:
	seen: Dict[Tuple[str, str], RecognizedTrack] = {}
	for t in tracks:
		k = t.key()
		if k not in seen or t.start_seconds < seen[k].start_seconds:
			seen[k] = t
	return sorted(seen.values(), key=lambda x: x.start_seconds)


def seconds_to_hhmmss(seconds: float) -> str:
	ts = int(seconds)
	return str(timedelta(seconds=ts))


def write_outputs(out_path: str, tracks: List[RecognizedTrack]) -> None:
	os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
	# JSON
	with open(out_path, "w", encoding="utf-8") as f:
		json.dump([
			{
				"start_seconds": t.start_seconds,
				"start_hhmmss": seconds_to_hhmmss(t.start_seconds),
				"title": t.title,
				"artist": t.artist,
				"album": t.album,
				"acrid": t.acrid,
				"link": t.service_link,
			}
			for t in tracks
		], f, ensure_ascii=False, indent=2)
	# CSV alongside
	csv_path = os.path.splitext(out_path)[0] + ".csv"
	with open(csv_path, "w", encoding="utf-8", newline="") as f:
		writer = csv.writer(f)
		writer.writerow(["start_seconds", "start_hhmmss", "title", "artist", "album", "acrid", "link"])
		for t in tracks:
			writer.writerow([
				f"{t.start_seconds:.2f}",
				seconds_to_hhmmss(t.start_seconds),
				t.title,
				t.artist,
				t.album or "",
				t.acrid or "",
				t.service_link or "",
			])
	console.log(f"Wrote: {out_path} and {csv_path}")


def main() -> None:
	load_dotenv()
	parser = argparse.ArgumentParser(description="Extract song list from a video URL using AudD")
	parser.add_argument("--url", required=True, help="Video URL (YouTube, Facebook, etc.)")
	parser.add_argument("--interval", type=int, default=15, help="Seconds between sample starts")
	parser.add_argument("--duration", type=int, default=6, help="Seconds per sample window")
	parser.add_argument("--max-samples", type=int, default=200, help="Safety cap on number of samples")
	parser.add_argument("--out", default="out/songs.json", help="Output JSON file path")
	args = parser.parse_args()

	api_key = os.getenv("AUDD_API_KEY")
	if not api_key:
		raise RuntimeError("AUDD_API_KEY not set. Put it in .env or environment.")

	with tempfile.TemporaryDirectory() as tmp:
		try:
			audio_path = download_audio(args.url, tmp)
		except Exception as e:
			console.log(f"Download failed: {e}")
			raise

		samples = slice_samples(audio_path, args.interval, args.duration, args.max_samples)
		tracks: List[RecognizedTrack] = []
		if not samples:
			console.log("No samples produced.")
		else:
			with Progress() as progress:
				task = progress.add_task("Recognizing", total=len(samples))
				for start_sec, seg in samples:
					payload = audd_recognize(seg, api_key)
					info = parse_audd_result(payload)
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
					progress.advance(task)

		deduped = dedupe_tracks(tracks)
		write_outputs(args.out, deduped)


if __name__ == "__main__":
	main()
