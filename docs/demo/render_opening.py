"""展示頁最上面的開場短片（約 5 秒，60 fps，無聲）。

鏡頭往前推，穿過一天的熱量數字（site/SHOTS.md 那一天的數字），焦點落在一支斜著的手機上，
手機轉正、退遠，最後留在紙色的底上。播完網頁把這層淡掉，露出底下的封面。
跟 render.py 一樣用 Pillow + numpy 畫、交給 ffmpeg，照 Cinetic Studio 的指引：開場就在動、
有前後景深、結尾停在乾淨的畫面。

    python docs/demo/render_opening.py --repo . --size 1920x1080 --out site/public/demo/opening-wide.mp4
    python docs/demo/render_opening.py --repo . --size 1080x1920 --out site/public/demo/opening-tall.mp4
    python docs/demo/render_opening.py --repo . --size 1920x1080 --still 2.5 --png /tmp/f.png
"""
import argparse
import math
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FPS, DUR = 60, 5.2
BG = (0xF7, 0xF3, 0xE9)
INK = (0x16, 0x13, 0x0E)
RED = (0xD8, 0x46, 0x2A)

# (文字, X, Y, Z, 大小)：X、Y 以畫面半寬、半高為單位，距離 1 時的位置；大小以畫面短邊為單位
NUMBERS = [
    ("225", -0.78, -0.50, 1.7, 0.20, INK),
    ("850", 0.82, 0.38, 2.3, 0.24, INK),
    ("503", -0.40, 0.72, 2.9, 0.19, INK),
    ("605", 0.52, -0.70, 3.5, 0.21, INK),
    ("1944", -0.92, 0.10, 4.2, 0.22, INK),
    ("+300", 0.95, -0.18, 4.9, 0.19, INK),
    ("2183", 0.30, 0.60, 5.6, 0.30, RED),
    ("61", -0.20, -0.42, 6.3, 0.28, INK),
    ("1075", -0.62, -0.82, 7.0, 0.21, INK),
]
SHOT = "library"


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease_in_out(x):
    x = clamp(x)
    return 4 * x ** 3 if x < .5 else 1 - (-2 * x + 2) ** 3 / 2


def ease_out(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def perspective_coeffs(dst, src):
    """Image.transform 的 PERSPECTIVE 係數：輸出座標 dst 對到輸入座標 src。"""
    a = []
    b = []
    for (x, y), (u, v) in zip(dst, src):
        a.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        a.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        b += [u, v]
    return np.linalg.solve(np.array(a, float), np.array(b, float)).tolist()


class Opening:
    def __init__(self, repo, w, h):
        repo = Path(repo)
        self.W, self.H = w, h
        self.short = min(w, h)
        self.wide = w >= h
        font = ImageFont.truetype(str(repo / "app/src/main/res/font/neucha.ttf"), 400)
        self.glyphs = []
        for text, *_ in NUMBERS:
            box = font.getbbox(text)
            im = Image.new("L", (box[2] - box[0] + 40, box[3] - box[1] + 40), 0)
            ImageDraw.Draw(im).text((20 - box[0], 20 - box[1]), text, font=font, fill=255)
            self.glyphs.append(im)
        # 手機：外框 + 截圖，畫大一點再透視縮下去
        shot = Image.open(repo / f"site/public/shots/{SHOT}.webp").convert("RGB")
        sw, sh = shot.size
        pad, border, rad = 22, 6, 110
        pw, ph = sw + 2 * pad, sh + 2 * pad
        phone = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
        d = ImageDraw.Draw(phone)
        d.rounded_rectangle((0, 0, pw - 1, ph - 1), rad, fill=BG + (255,), outline=INK + (255,), width=border)
        m = Image.new("L", (sw, sh), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, sw - 1, sh - 1), rad - pad, fill=255)
        phone.paste(shot, (pad, pad), m)
        self.phone = phone
        # 暗角：四周壓暗一點點，景深才出得來
        yy, xx = np.mgrid[0:h, 0:w]
        r = np.hypot((xx - w / 2) / (w / 2), (yy - h / 2) / (h / 2)) / math.sqrt(2)
        self.vignette = (1 - 0.10 * np.clip(r, 0, 1) ** 2)[..., None]

    # 鏡頭（往前推的距離）與焦點
    @staticmethod
    def camera(t):
        return 1.35 * ease_in_out(t / 4.0)

    @staticmethod
    def phone_state(t):
        appear = ease_out((t - 1.0) / 0.9)
        turn = ease_out((t - 1.1) / 2.6)
        leave = ease_in_out((t - 3.9) / 0.9)
        z = 3.1 + 1.6 * leave
        return dict(alpha=appear * (1 - leave), yaw=math.radians(38) * (1 - turn),
                    pitch=math.radians(9) * (1 - turn), x=0.30 * (1 - turn), z=z)

    def project(self, X, Y, Z, cz):
        dist = Z - cz
        s = 1 / dist
        return self.W / 2 + X * s * self.W / 2, self.H / 2 + Y * s * self.H / 2, s, dist

    def frame(self, t):
        W, H = self.W, self.H
        img = Image.new("RGB", (W, H), BG)
        cz = self.camera(t)
        ph = self.phone_state(t)
        focus = ph["z"] - cz if ph["alpha"] > 0.3 else 1.2
        fade_all = 1 - ease_in_out((t - 4.0) / 0.8)
        layers = []
        for i, (text, X, Y, Z, size, col) in enumerate(NUMBERS):
            x, y, s, dist = self.project(X, Y, Z, cz)
            if dist <= 0.15:
                continue
            a = clamp((dist - 0.25) / 0.45) * clamp((9 - dist) / 3) * fade_all
            a *= ease_out((t - 0.05 * i) / 0.5)          # 一個接一個浮出來
            if a <= 0.01:
                continue
            g = self.glyphs[i]
            px = size * self.short * s * (1.0 if self.wide else 0.8)
            k = px / g.height
            gw, gh = max(2, round(g.width * k)), max(2, round(g.height * k))
            if gw > W * 3:
                continue
            m = g.resize((gw, gh), Image.BILINEAR)
            blur = min(30, abs(dist - focus) * 7 * self.short / 1080)
            if blur > 0.6:
                # 先留白再模糊，不然糊開的邊會被圖框切成方塊
                p = math.ceil(blur * 2.5)
                big = Image.new("L", (gw + 2 * p, gh + 2 * p), 0)
                big.paste(m, (p, p))
                m = big.filter(ImageFilter.GaussianBlur(blur))
            layers.append((dist, "num", (m, x, y, col, a)))
        if ph["alpha"] > 0.01:
            layers.append((ph["z"] - cz, "phone", ph))
        # 遠的先畫
        for dist, kind, data in sorted(layers, key=lambda l: -l[0]):
            if kind == "num":
                m, x, y, col, a = data
                lay = Image.new("RGB", m.size, col)
                img.paste(lay, (round(x - m.width / 2), round(y - m.height / 2)),
                          m.point(lambda v, a=a: round(v * a)))
            else:
                self.draw_phone(img, data, cz)
        # 暗角跟著畫面一起收掉：最後一格要跟網頁的紙色一模一樣，淡掉時才看不出接縫
        v = 1 - (1 - self.vignette) * fade_all
        arr = np.asarray(img).astype(np.float32) * v
        return np.clip(arr, 0, 255).astype(np.uint8)

    def draw_phone(self, img, ph, cz):
        W, H = self.W, self.H
        pw, phh = self.phone.size
        hgt = (1.25 if self.wide else 1.05) * self.short / (H / 2)   # 距離 1 時的高度（以半高為單位）
        wid = hgt * pw / phh * (H / W)                               # 換成以半寬為單位
        cy, sy = math.cos(ph["yaw"]), math.sin(ph["yaw"])
        cp, sp = math.cos(ph["pitch"]), math.sin(ph["pitch"])
        corners = []
        for ux, uy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            x, y, z = ux * wid / 2, uy * hgt / 2, 0.0
            # 世界座標裡 X 用半寬、Y 用半高，深度要用同一把尺：都換成以半高為單位再轉
            xr = x * (W / H)
            x2, z2 = xr * cy + z * sy, -xr * sy + z * cy
            y3, z3 = y * cp - z2 * sp, y * sp + z2 * cp
            X = x2 * (H / W) + ph["x"]
            px, py, _, _ = self.project(X, y3, ph["z"] + z3 * 0.5, cz)
            corners.append((px, py))
        src = [(0, 0), (pw, 0), (pw, phh), (0, phh)]
        coeffs = perspective_coeffs(corners, src)
        warped = self.phone.transform((W, H), Image.PERSPECTIVE, coeffs, Image.BICUBIC)
        a = warped.getchannel("A")
        # 影子：四分之一解析度模糊再放回來，往下偏一點
        q = a.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(10))
        q = q.resize((W, H), Image.BILINEAR).point(lambda v: round(v * 0.22 * ph["alpha"]))
        shadow = Image.new("L", (W, H), 0)
        shadow.paste(q, (0, round(self.short * 0.03)))
        img.paste(Image.new("RGB", (W, H), INK), (0, 0), shadow)
        warped.putalpha(a.point(lambda v: round(v * ph["alpha"])))
        img.paste(warped, (0, 0), warped)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".")
    ap.add_argument("--size", default="1920x1080")
    ap.add_argument("--out")
    ap.add_argument("--still", type=float)
    ap.add_argument("--png")
    ap.add_argument("--crf", default="26")
    args = ap.parse_args()
    w, h = map(int, args.size.split("x"))
    film = Opening(args.repo, w, h)
    if args.still is not None:
        Image.fromarray(film.frame(args.still)).save(args.png)
        return
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-",
           "-c:v", "libx264", "-preset", "slow", "-crf", args.crf, "-pix_fmt", "yuv420p",
           "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
           "-vf", "scale=out_color_matrix=bt709:out_range=tv",
           "-movflags", "+faststart", "-an", args.out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for i in range(round(DUR * FPS)):
        proc.stdin.write(film.frame(i / FPS).tobytes())
    proc.stdin.close()
    proc.wait()


if __name__ == "__main__":
    main()
