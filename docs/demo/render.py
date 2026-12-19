"""NutriLog 介紹短片（約 20 秒，1920×1080，60 fps，無聲）。

照 Cinetic Studio（https://github.com/Leonxlnx/cinetic）的導演指引做：
開場就動、一條主線從頭帶到尾（當天吃進去的熱量數字）、一次只讀一句話、
靜音也看得懂、結尾停 2 秒以上。渲染器用 Pillow + numpy，輸出交給 ffmpeg。

畫面全部用 repo 裡現成的東西：site/public/shots 的示範截圖（數字見 site/SHOTS.md）、
app 內嵌的 jf open 粉圓與 Neucha 字型、app 圖示。

    python docs/demo/render.py --repo . --out docs/demo/nutrilog-intro.mp4
    python docs/demo/render.py --repo . --still 9.0 --png /tmp/f.png   # 單張檢查
"""
import argparse
import math
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS, DUR = 1920, 1080, 60, 19.5

LIGHT = dict(bg=(0xF7, 0xF3, 0xE9), raised=(0xFD, 0xFB, 0xF5), ink=(0x16, 0x13, 0x0E),
             muted=(0x6E, 0x64, 0x55), hair=(0xE0, 0xD8, 0xC7), red=(0xD8, 0x46, 0x2A),
             ochre=(0xB8, 0x79, 0x1F))
DARK = dict(bg=(0x17, 0x15, 0x0F), raised=(0x1E, 0x1B, 0x14), ink=(0xEF, 0xE9, 0xDC),
            muted=(0xA8, 0xA0, 0x8C), hair=(0x2F, 0x2B, 0x21), red=(0xF2, 0x70, 0x5A),
            ochre=(0xD9, 0xA2, 0x4E))

# 截圖原尺寸 720×1481；手機螢幕縮成 430 寬
SHOT_W, SHOT_H = 720, 1481
SW = 430
SH = round(SW * SHOT_H / SHOT_W)
PAD, BORDER = 12, 3
PW, PH = SW + 2 * PAD, SH + 2 * PAD
PHONE_X = 1400 - PW // 2
PHONE_Y = (H - PH) // 2
LEFT_CX = 660           # 左欄（數字與字幕）的中線
NUM_TOP = 250
CAPTION_Y = 742

# ---------------------------------------------------------------- 時間軸
# 截圖切換：(開始秒數, 檔名)
SCREENS = [(0.0, "today-morning"), (2.9, "review-lunch"), (6.4, "ai-stamps"),
           (7.95, "review-bigmac"), (10.0, "portion"), (13.1, "today-night")]
CAPTIONS = [(0.30, 2.85, "今天吃了多少？"),
            (3.00, 6.35, "拍張照，AI 幫你估"),
            (6.55, 9.95, "店家的官方營養標示，AI 去查"),
            (10.15, 12.95, "份數一改，營養素全部跟著算"),
            (13.40, 15.85, "跑步消耗，加回今天的額度")]
# 框起來的地方：(開始, 結束, 截圖座標 x0, y0, x1, y1)
HIGHLIGHTS = [(3.55, 4.45, 20, 350, 700, 460),
              (6.95, 7.90, 30, 1362, 690, 1448),
              (8.35, 8.95, 20, 345, 700, 450),
              (10.45, 11.05, 315, 490, 470, 562),
              (11.05, 11.55, 30, 632, 700, 760),
              (13.95, 14.50, 515, 345, 700, 400)]
# 飛出來的熱量：(出發, 數字文字, 品項, 起點截圖座標, 目的地 "count" 或 "target")
CHIPS = [(1.20, "+225", "早餐", (360, 940), "count"),
         (4.20, "+850", "雞腿便當", (360, 405), "count"),
         (8.70, "+503", "大麥克", (360, 398), "count"),
         (11.45, "+605", "晚餐", (360, 700), "count"),
         (14.40, "+300", "運動", (608, 372), "target")]
FLIGHT = 0.55
ROLL = 0.50
DARK_AT, DARK_LEN = 13.1, 0.65
OUTRO = 15.95


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease_out(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def ease_in_out(x):
    x = clamp(x)
    return 4 * x ** 3 if x < .5 else 1 - (-2 * x + 2) ** 3 / 2


def ease_back(x):
    x = clamp(x)
    c = 1.4
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Film:
    def __init__(self, repo):
        repo = Path(repo)
        fonts = repo / "app/src/main/res/font"
        self.zh = lambda s: ImageFont.truetype(str(fonts / "jf_open_huninn.ttf"), s)
        self.num = lambda s: ImageFont.truetype(str(fonts / "neucha.ttf"), s)
        self.f_caption = self.zh(60)
        self.f_small = self.zh(38)
        self.f_count = self.num(300)
        self.f_kcal = self.num(64)
        self.f_target = self.num(54)
        self.f_chip_n = self.num(58)
        self.f_chip_t = self.zh(40)
        self.f_mark = self.zh(92)
        self.f_mark_sub = self.zh(40)
        self.f_mark_en = self.num(56)
        self.shots = {}
        for _, name in SCREENS:
            im = Image.open(repo / f"site/public/shots/{name}.webp").convert("RGB")
            self.shots[name] = im.resize((SW, SH), Image.LANCZOS)
        icon = Image.open(repo / "app/src/main/res/mipmap-xxxhdpi/ic_launcher_foreground.png").convert("RGBA")
        tile = Image.new("RGBA", icon.size, (0xF8, 0xED, 0xE1, 255))
        tile.alpha_composite(icon)
        tile = tile.resize((220, 220), Image.LANCZOS)
        m = Image.new("L", tile.size, 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, 219, 219), 52, fill=255)
        tile.putalpha(m)
        self.icon = tile
        self.screen_mask = Image.new("L", (SW, SH), 0)
        ImageDraw.Draw(self.screen_mask).rounded_rectangle((0, 0, SW - 1, SH - 1), 46, fill=255)
        # 左欄數字的左緣：讓最寬的 "2183 kcal" 置中
        wn = self.f_count.getlength("2183")
        wk = self.f_kcal.getlength("kcal")
        self.num_left = LEFT_CX - (wn + 22 + wk) / 2

    # ------------------------------------------------------------ 狀態
    def screen_at(self, t):
        """回傳 (舊圖, 新圖, 進度)。"""
        cur = SCREENS[0]
        prev = None
        for s in SCREENS:
            if t >= s[0]:
                prev, cur = cur, s
        p = (t - cur[0]) / 0.42 if cur[0] > 0 else 1.0
        if p >= 1 or prev is None or prev is cur:
            return None, cur[1], 1.0
        return prev[1], cur[1], ease_in_out(p)

    @staticmethod
    def count_at(t):
        value, bump = 0.0, 0.0
        for start, txt, _, _, dest in CHIPS:
            if dest != "count":
                continue
            amount = int(txt[1:])
            arrive = start + FLIGHT
            p = (t - arrive) / ROLL
            value += amount * ease_out(p)
            if 0 <= t - arrive < 0.35:
                bump = max(bump, math.sin(math.pi * (t - arrive) / 0.35))
        return value, bump

    @staticmethod
    def target_at(t):
        start = CHIPS[-1][0] + FLIGHT
        return 1944 + 300 * ease_out((t - start) / ROLL)

    # ------------------------------------------------------------ 繪製
    def phone(self, t, pal):
        layer = Image.new("RGBA", (PW, PH), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        d.rounded_rectangle((0, 0, PW - 1, PH - 1), 62, fill=pal["bg"] + (255,),
                            outline=pal["ink"] + (255,), width=BORDER)
        old, new, p = self.screen_at(t)
        screen = Image.new("RGB", (SW, SH), pal["bg"])
        if old is None:
            screen.paste(self.shots[new], (0, 0))
        else:
            dy_old = -round(SH * 0.28 * p)
            dy_new = round(SH * (1 - p))
            o = self.shots[old]
            if p > 0:
                o = Image.blend(o, Image.new("RGB", o.size, (0, 0, 0)), 0.35 * p)
            screen.paste(o, (0, dy_old))
            screen.paste(self.shots[new], (0, dy_new))
            sd = ImageDraw.Draw(screen)
            sd.line((0, dy_new, SW, dy_new), fill=pal["ink"], width=2)
        layer.paste(screen, (PAD, PAD), self.screen_mask)
        # 框
        k = SW / SHOT_W
        for a, b, x0, y0, x1, y1 in HIGHLIGHTS:
            if a <= t <= b + 0.2:
                grow = ease_back((t - a) / 0.28)
                fade = 1 - clamp((t - b) / 0.2)
                cx, cy = PAD + (x0 + x1) / 2 * k, PAD + (y0 + y1) / 2 * k
                hw, hh = (x1 - x0) / 2 * k * (0.9 + 0.1 * grow), (y1 - y0) / 2 * k * (0.9 + 0.1 * grow)
                col = pal["red"] + (round(255 * clamp(grow) * fade),)
                hl = Image.new("RGBA", layer.size, (0, 0, 0, 0))
                ImageDraw.Draw(hl).rounded_rectangle((cx - hw, cy - hh, cx + hw, cy + hh), 10,
                                                     outline=col, width=4)
                layer.alpha_composite(hl)
        return layer

    def chip_image(self, num, label, pal):
        wn = self.f_chip_n.getlength(num)
        wt = self.f_chip_t.getlength(label)
        w, h = round(wn + wt + 24 + 2 * 28), 84
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, w - 1, h - 1), h // 2, fill=pal["raised"] + (255,),
                            outline=pal["ink"] + (255,), width=3)
        d.text((28, h / 2 + 2), num, font=self.f_chip_n, fill=pal["red"], anchor="lm")
        d.text((28 + wn + 24, h / 2 + 2), label, font=self.f_chip_t, fill=pal["ink"], anchor="lm")
        return im

    def draw_text_center(self, img, text, font, y, color, alpha=1.0, dy=0.0):
        if alpha <= 0:
            return
        lay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(lay).text((LEFT_CX, y + dy), text, font=font,
                                 fill=color + (round(255 * clamp(alpha)),), anchor="ms")
        img.alpha_composite(lay)

    def frame(self, t, pal):
        img = Image.new("RGBA", (W, H), pal["bg"] + (255,))
        out_p = ease_in_out((t - OUTRO) / 0.6)
        body_alpha = 1 - out_p
        # 手機：開場從下面升上來，收尾往右滑出
        enter = ease_out(t / 0.75)
        px = PHONE_X + round(520 * out_p)
        py = PHONE_Y + round((1 - enter) * 760)
        if body_alpha > 0:
            ph = self.phone(t, pal)
            if body_alpha < 1:
                a = ph.getchannel("A").point(lambda v: round(v * body_alpha))
                ph.putalpha(a)
            img.alpha_composite(ph, (px, py))

        # 左欄：數字
        value, bump = self.count_at(t)
        target = self.target_at(t)
        over = value > target
        col = pal["red"] if over else pal["ink"]
        appear = ease_out((t - 0.15) / 0.5) * body_alpha
        if appear > 0:
            lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            d = ImageDraw.Draw(lay)
            a = round(255 * appear)
            s = 1 + 0.045 * bump
            txt = f"{round(value)}"
            base_y = NUM_TOP + 250
            if s != 1:
                f = self.num(round(300 * s))
            else:
                f = self.f_count
            d.text((self.num_left, base_y), txt, font=f, fill=col + (a,), anchor="ls")
            d.text((self.num_left + f.getlength(txt) + 22, base_y), "kcal", font=self.f_kcal,
                   fill=pal["muted"] + (a,), anchor="ls")
            # 細線（進度條）：吃了 / 今天額度
            bar_y = base_y + 46
            x0, x1 = LEFT_CX - 330, LEFT_CX + 330
            d.line((x0, bar_y, x1, bar_y), fill=pal["hair"] + (a,), width=6)
            frac = clamp(value / target)
            d.line((x0, bar_y, x0 + (x1 - x0) * frac, bar_y), fill=col + (a,), width=6)
            # 目標那一行
            y2 = bar_y + 78
            d.text((x0, y2), "目標", font=self.f_small, fill=pal["muted"] + (a,), anchor="ls")
            d.text((x0 + self.f_small.getlength("目標") + 14, y2 + 2), f"{round(target)}",
                   font=self.f_target, fill=pal["ink"] + (a,), anchor="ls")
            if value > 0.5:
                remain = round(target - value)
                if remain >= 0:
                    word, c2 = "還有", pal["ink"]
                else:
                    word, c2 = "超過", pal["red"]
                    remain = -remain
                wn = self.f_target.getlength(f"{remain}")
                d.text((x1 - wn, y2 + 2), f"{remain}", font=self.f_target, fill=c2 + (a,), anchor="ls")
                d.text((x1 - wn - 14, y2), word, font=self.f_small, fill=pal["muted"] + (a,), anchor="rs")
            img.alpha_composite(lay)

        # 字幕：一次一句，同一個位置
        for a0, a1, text in CAPTIONS:
            if a0 - 0.05 <= t <= a1 + 0.25:
                fin = ease_out((t - a0) / 0.32)
                fout = ease_in_out((t - a1) / 0.22)
                self.draw_text_center(img, text, self.f_caption, CAPTION_Y, pal["ink"],
                                      alpha=fin * (1 - fout), dy=(1 - fin) * 20 - fout * 14)

        # 飛出來的熱量
        k = SW / SHOT_W
        for start, num, label, (sx, sy), dest in CHIPS:
            p = (t - start) / FLIGHT
            if -0.35 < p < 1.12:
                chip = self.chip_image(num, label, pal)
                ox = px + PAD + sx * k
                oy = py + PAD + sy * k
                if dest == "count":
                    tx, ty = self.num_left + 470, NUM_TOP + 150
                else:
                    tx, ty = LEFT_CX - 150, NUM_TOP + 350
                if p < 0:   # 先在原地冒出來
                    q = ease_back((p + 0.35) / 0.35)
                    cx, cy, sc, al = ox, oy, 0.6 + 0.4 * q, clamp(q)
                else:
                    q = ease_in_out(p)
                    mx, my = (ox + tx) / 2, min(oy, ty) - 170
                    cx = (1 - q) ** 2 * ox + 2 * (1 - q) * q * mx + q ** 2 * tx
                    cy = (1 - q) ** 2 * oy + 2 * (1 - q) * q * my + q ** 2 * ty
                    sc = 1 - 0.4 * q
                    al = 1 - clamp((p - 0.85) / 0.27)
                cw, chh = round(chip.width * sc), round(chip.height * sc)
                if cw > 4 and al > 0:
                    c = chip.resize((cw, chh), Image.BILINEAR)
                    if al < 1:
                        c.putalpha(c.getchannel("A").point(lambda v: round(v * al)))
                    img.alpha_composite(c, (round(cx - cw / 2), round(cy - chh / 2)))

        # 收尾的標誌
        mp = ease_out((t - (OUTRO + 0.4)) / 0.7)
        if mp > 0:
            ic = self.icon
            sc = 0.82 + 0.18 * ease_back((t - (OUTRO + 0.4)) / 0.6)
            ic = ic.resize((round(ic.width * sc), round(ic.height * sc)), Image.LANCZOS)
            ic.putalpha(ic.getchannel("A").point(lambda v: round(v * mp)))
            img.alpha_composite(ic, (W // 2 - ic.width // 2, 250 + (220 - ic.height) // 2))
            lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            d = ImageDraw.Draw(lay)
            a = round(255 * mp)
            rise = (1 - mp) * 18
            wzh = self.f_mark.getlength("肥胖日記")
            wen = self.f_mark_en.getlength("NutriLog")
            gx = W / 2 - (wzh + 30 + wen) / 2
            d.text((gx, 630 + rise), "肥胖日記", font=self.f_mark, fill=pal["ink"] + (a,), anchor="ls")
            d.text((gx + wzh + 30, 630 + rise), "NutriLog", font=self.f_mark_en,
                   fill=pal["muted"] + (a,), anchor="ls")
            a2 = round(255 * ease_out((t - (OUTRO + 0.75)) / 0.6))
            d.text((W / 2, 720 + rise), "離線記錄每日營養，資料只留在你手機裡", font=self.f_mark_sub,
                   fill=pal["muted"] + (a2,), anchor="ms")
            img.alpha_composite(lay)
        return img.convert("RGB")

    def render(self, t):
        # 紙換成墨：從手機中心擴散的圓
        p = ease_in_out((t - DARK_AT) / DARK_LEN)
        if p <= 0:
            return self.frame(t, LIGHT)
        if p >= 1:
            return self.frame(t, DARK)
        light, dark = self.frame(t, LIGHT), self.frame(t, DARK)
        cx, cy = PHONE_X + PW / 2, PHONE_Y + PH / 2
        r = p * math.hypot(max(cx, W - cx), max(cy, H - cy)) * 1.02
        m = Image.new("L", (W * 2, H * 2), 0)   # 2× 取樣讓圓邊平滑
        ImageDraw.Draw(m).ellipse((2 * (cx - r), 2 * (cy - r), 2 * (cx + r), 2 * (cy + r)), fill=255)
        m = m.resize((W, H), Image.LANCZOS)
        return Image.composite(dark, light, m)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".")
    ap.add_argument("--out")
    ap.add_argument("--still", type=float)
    ap.add_argument("--png")
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--end", type=float, default=DUR)
    args = ap.parse_args()
    film = Film(args.repo)
    if args.still is not None:
        film.render(args.still).save(args.png)
        return
    n0, n1 = round(args.start * FPS), round(args.end * FPS)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-c:v", "libx264", "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p",
           "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
           "-vf", "scale=out_color_matrix=bt709:out_range=tv",
           "-movflags", "+faststart", args.out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for i in range(n0, n1):
        proc.stdin.write(np.asarray(film.render(i / FPS)).tobytes())
    proc.stdin.close()
    proc.wait()


if __name__ == "__main__":
    main()
