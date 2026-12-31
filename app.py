import asyncio
import os
import shutil
import subprocess
import time
import edge_tts
from flask import Flask, Response, jsonify, render_template_string, request
import yt_dlp

app = Flask(__name__)

# Bộ nhớ đệm nhẹ 20 phút cho kết quả tìm kiếm gần đây để phát lại cực nhanh
SEARCH_CACHE: dict[str, tuple[float, dict]] = {}
CACHE_TTL_SEC = 1200


def get_ffmpeg_exe() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def find_audio_stream(query: str) -> dict | None:
    """Tìm luồng âm thanh đầy đủ (ưu tiên SoundCloud vì không chặn IP Cloud, dự phòng YouTube)."""
    q_norm = " ".join(query.strip().lower().split())
    if not q_norm:
        return None

    cached = SEARCH_CACHE.get(q_norm)
    if cached and (time.time() - cached[0] < CACHE_TTL_SEC):
        return cached[1]

    strategies = [
        ("soundcloud", f"scsearch3:{query}", {"format": "bestaudio/best"}),
        (
            "youtube",
            f"ytsearch2:{query}",
            {
                "format": "bestaudio[ext=m4a]/bestaudio/best",
                "extractor_args": {"youtube": {"player_client": ["android", "ios", "tv"]}},
            },
        ),
    ]

    best_fallback = None
    for source_name, search_expr, extra_opts in strategies:
        opts = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "cachedir": False,
            "socket_timeout": 10,
            "skip_download": True,
            **extra_opts,
        }
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(search_expr, download=False)
                entries = (info.get("entries") if isinstance(info, dict) else None) or ([info] if info else [])
                for entry in entries:
                    if not entry:
                        continue
                    url = entry.get("url")
                    if not url:
                        continue
                    dur = entry.get("duration") or 0
                    title = str(entry.get("title") or query).strip()
                    headers = entry.get("http_headers") or {}
                    item = {
                        "title": title,
                        "duration": dur,
                        "source": source_name,
                        "url": url,
                        "headers": headers,
                    }
                    # Bỏ qua bản preview 30s của SoundCloud Go+ nếu có bản đầy đủ (> 55s và < 15 phút)
                    is_preview = "/preview/" in url or (source_name == "soundcloud" and 0 < dur <= 35)
                    if not is_preview and (dur == 0 or 50 <= dur <= 900):
                        SEARCH_CACHE[q_norm] = (time.time(), item)
                        return item
                    if not best_fallback:
                        best_fallback = item
        except Exception as e:
            print(f"⚠️ [{source_name}] Lỗi tìm '{query}': {e}", flush=True)

    if best_fallback:
        SEARCH_CACHE[q_norm] = (time.time(), best_fallback)
    return best_fallback


HTML_PAGE = """<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
  <title>ESP32-C3 Cloud Music Server</title>
  <style>
    body{font-family:system-ui,sans-serif;background:#0f172a;color:#e2e8f0;max-width:560px;margin:28px auto;padding:0 16px}
    .card{background:#1e293b;border-radius:12px;padding:18px;border:1px solid #334155}
    input{width:100%;padding:10px;border-radius:8px;border:1px solid #475569;background:#0f172a;color:#fff;box-sizing:border-box;margin:8px 0}
    button{background:#10b981;color:#fff;border:none;border-radius:8px;padding:10px 16px;font-weight:bold;cursor:pointer;width:100%}
    audio{width:100%;margin-top:14px}
  </style>
</head>
<body>
  <div class="card">
    <h2>🎵 ESP32-C3 Cloud Music Server</h2>
    <p>Server tìm bài hát (SoundCloud / YouTube) và chuyển sang MP3 nhẹ <b>64 kbps</b> cho ESP32-C3 Mini.</p>
    <input id="q" placeholder="Nhập tên bài hát (VD: Nơi này có anh Sơn Tùng)..." value="Nơi này có anh Sơn Tùng">
    <button onclick="playSong()">▶️ Tìm & Nghe thử</button>
    <audio id="player" controls></audio>
  </div>
  <script>
    function playSong(){
      const q = document.getElementById('q').value.trim();
      if(!q) return;
      const p = document.getElementById('player');
      p.src = '/play?q=' + encodeURIComponent(q);
      p.play();
    }
  </script>
</body>
</html>"""


@app.route("/")
def index():
    return render_template_string(HTML_PAGE)


@app.route("/health")
def health():
    return jsonify({"status": "OK", "ffmpeg": get_ffmpeg_exe(), "tts": ["nam", "nu"]})


async def _gen_edge_tts_mp3(text: str, voice_id: str) -> bytes:
    comm = edge_tts.Communicate(text, voice_id)
    buf = bytearray()
    async for msg in comm.stream():
        if msg["type"] == "audio":
            buf.extend(msg["data"])
    return bytes(buf)


@app.route("/tts")
def api_tts():
    text = request.args.get("q", request.args.get("text", "")).strip()
    if not text:
        return Response("Missing q", status=400)
    voice_opt = request.args.get("voice", "nam").strip().lower()
    voice_id = "vi-VN-HoaiMyNeural" if voice_opt in ("nu", "female", "hoaimy") else "vi-VN-NamMinhNeural"
    try:
        mp3_bytes = asyncio.run(_gen_edge_tts_mp3(text, voice_id))
        if len(mp3_bytes) < 200:
            return Response("Empty TTS audio", status=502)
        print(f"🗣️ [TTS {voice_id}] {len(mp3_bytes)} B -> '{text[:50]}'", flush=True)
        return Response(
            mp3_bytes,
            mimetype="audio/mpeg",
            headers={"Content-Length": str(len(mp3_bytes)), "Cache-Control": "no-cache"},
        )
    except Exception as e:
        print(f"⚠️ [TTS LỖI]: {e}", flush=True)
        return Response(f"TTS error: {e}", status=502)


@app.route("/search")
def api_search():
    q = request.args.get("q", "").strip()
    if not q:
        return jsonify({"error": "Thiếu tham số q"}), 400
    item = find_audio_stream(q)
    if not item:
        return jsonify({"error": "Không tìm thấy bài hát"}), 404
    return jsonify({"title": item["title"], "duration": item["duration"], "source": item["source"]})


@app.route("/play")
def api_play():
    q = request.args.get("q", "").strip()
    if not q:
        return Response("Missing q", status=400)

    print(f"🔎 Tìm bài hát: '{q}'", flush=True)
    item = find_audio_stream(q)
    if not item:
        return Response("Song not found", status=404)

    print(f"🎵 Phát [{item['source']}]: {item['title']} ({item['duration']}s)", flush=True)
    ffmpeg_bin = get_ffmpeg_exe()
    cmd = [
        ffmpeg_bin,
        "-loglevel",
        "error",
        "-reconnect",
        "1",
        "-reconnect_streamed",
        "1",
        "-reconnect_delay_max",
        "5",
    ]
    ua = (item.get("headers") or {}).get("User-Agent")
    if ua:
        cmd += ["-user_agent", ua]
    cmd += [
        "-i",
        item["url"],
        "-vn",
        "-ac",
        "1",
        "-ar",
        "24000",
        "-b:a",
        "64k",
        "-f",
        "mp3",
        "pipe:1",
    ]

    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def generate():
        try:
            while True:
                chunk = proc.stdout.read(4096)
                if not chunk:
                    break
                yield chunk
        finally:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    return Response(
        generate(),
        mimetype="audio/mpeg",
        headers={
            "Cache-Control": "no-cache",
            "X-Song-Title": item["title"].encode("ascii", "ignore").decode("ascii")[:80],
        },
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "7860"))
    print(f"🚀 Cloud Music Server chạy tại http://0.0.0.0:{port}/", flush=True)
    app.run(host="0.0.0.0", port=port, threaded=True)
