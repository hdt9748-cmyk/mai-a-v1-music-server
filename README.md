---
title: MAI A V1 Music & TTS Server
emoji: 🎵
colorFrom: blue
colorTo: purple
sdk: docker
app_port: 7860
---

# MAI A V1 Cloud Music & TTS Server (Miễn phí 24/7)

Server nhỏ gọn dùng `yt-dlp` + `ffmpeg` + `edge-tts` giúp **MAI A V1 (ESP32-C3 Mini)** tìm phát nhạc và nói giọng nam tự nhiên qua Wi-Fi/4G mà **không cần bật máy tính ở nhà**.

- `GET /` — Giao diện kiểm thử tìm & nghe nhạc
- `GET /health` — Kiểm tra trạng thái server
- `GET /tts?q=<nội dung>&voice=nam` — Tạo giọng đọc tiếng Việt Nam (`vi-VN-NamMinhNeural`) / Nữ (`vi-VN-HoaiMyNeural`) MP3
- `GET /search?q=<tên bài hát>` — Tìm bài hát trả về JSON
- `GET /play?q=<tên bài hát>` — Stream trực tiếp MP3 siêu nhẹ (`24 kHz`, `64 kbps` mono) cho ESP32-C3
