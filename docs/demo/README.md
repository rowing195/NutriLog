# 介紹短片

`nutrilog-intro.mp4`：19.5 秒、1920×1080、60 fps、無聲（靜音也看得懂）。
`nutrilog-intro.gif`：給根目錄 README 用的 960 寬、15 fps 預覽。

照 [Cinetic Studio](https://github.com/Leonxlnx/cinetic)（MIT）的導演指引做：開場就有東西在動、
一條主線從頭帶到尾（當天吃進去的熱量）、一次只讀一句、結尾停兩秒。成片用 Cinetic 的
`review.py` 與 `tempo.py` 檢查過（長度、影格數、色彩標記、節奏）。

## 素材

- 手機畫面：`site/public/shots/` 的示範截圖，數字都來自 `site/SHOTS.md` 那一天（2026-10-06）。
- 字型：app 內嵌的 jf open 粉圓（中文）與 Neucha（數字），都是 OFL。
- 顏色：`ui/theme/Theme.kt` 的紙與墨色票；最後一幕的圖示是 app 圖示。
- 沒有配樂與音效。

## 重新產生

需要 Python 3.10+（Pillow、numpy）與 FFmpeg（libx264）。在 repo 根目錄：

```bash
python docs/demo/render.py --repo . --out docs/demo/nutrilog-intro.mp4
python docs/demo/render.py --repo . --still 9.0 --png frame.png   # 只看某一秒
ffmpeg -i docs/demo/nutrilog-intro.mp4 -vf "fps=15,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle" docs/demo/nutrilog-intro.gif
```

字幕、時間點、要框哪一格都在 `render.py` 開頭的 `CAPTIONS`、`HIGHLIGHTS`、`CHIPS`。
