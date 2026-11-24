"""Synthetic macOS-like UI screenshots with labeled buttons (BUILD.md 10.3)."""

from __future__ import annotations

import random
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

LABELS = [
    "Export", "Save", "Cancel", "Open", "Share", "Delete", "Rename", "Duplicate", "Print", "Settings",
    "Upload", "Download", "Refresh", "Search", "Filter", "Sort", "Archive", "Reply", "Forward", "Send",
    "Connect", "Disconnect", "Install", "Update", "Restart", "Sign In", "Sign Out", "Help", "Undo", "Redo",
    "New Folder", "Add Account", "Import", "Preview", "Publish", "Schedule", "Invite", "Copy Link",
    "Night Shift", "Bluetooth", "Wi-Fi", "Battery", "Sound", "Display", "Keyboard", "Trackpad", "Privacy",
    "Next", "Back", "Done", "Apply", "Reset", "Browse", "Choose File", "Edit", "Format", "Insert",
]
DISTRACTORS = [
    "Last updated 2 minutes ago", "Storage: 412 GB available", "Version 14.2 (23C64)",
    "Automatically keep my Mac up to date", "Show in menu bar", "Use dark appearance",
    "Recent documents", "Shared with you", "Today at 09:41", "3 items selected",
    "Drag files here to upload", "Your changes have been saved", "Notifications",
]
COLORS = ["#2a6ef5", "#34c759", "#ff3b30", "#8e8e93", "#ff9500", "#5856d6", "#e5e5ea", "#ffffff", "#1c1c1e"]

FONT_PATHS = [
    "/System/Library/Fonts/SFNS.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
]


def font(size: int) -> ImageFont.FreeTypeFont:
    for p in FONT_PATHS:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


@dataclass
class Button:
    label: str
    box: tuple[int, int, int, int]  # native pixels

    @property
    def center(self) -> tuple[float, float]:
        x1, y1, x2, y2 = self.box
        return (x1 + x2) / 2, (y1 + y2) / 2


def _luma(hex_color: str) -> float:
    r, g, b = (int(hex_color[i : i + 2], 16) for i in (1, 3, 5))
    return 0.299 * r + 0.587 * g + 0.114 * b


def make_screen(seed: int, w: int = 2880, h: int = 1864, scale: float = 2.0) -> tuple[Image.Image, list[Button]]:
    """A Retina-size screen (default 1440x932 pt at 2x) with 10 to 14 buttons."""
    rng = random.Random(seed)
    bg = rng.choice(["#f5f5f7", "#ececec", "#ffffff", "#1e1e1e", "#2b2b2b"])
    dark = _luma(bg) < 100
    img = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(img)
    # menu bar + window chrome
    d.rectangle([0, 0, w, int(24 * scale)], fill="#d9d9de" if not dark else "#3a3a3c")
    d.text((int(12 * scale), int(4 * scale)), "  File   Edit   View   Window   Help", fill="#111" if not dark else "#eee", font=font(int(13 * scale)))
    used: list[tuple[int, int, int, int]] = [(0, 0, w, int(30 * scale))]
    # distractor text
    for _ in range(rng.randint(5, 9)):
        txt = rng.choice(DISTRACTORS)
        f = font(int(rng.choice([11, 12, 13, 15]) * scale))
        tw, th = d.textbbox((0, 0), txt, font=f)[2:]
        for _try in range(30):
            x, y = rng.randint(10, w - tw - 10), rng.randint(int(40 * scale), h - th - 10)
            box = (x, y, x + tw, y + th)
            if not any(_overlap(box, u, 8) for u in used):
                d.text((x, y), txt, fill="#666" if not dark else "#aaa", font=f)
                used.append(box)
                break
    buttons: list[Button] = []
    labels = rng.sample(LABELS, rng.randint(10, 14))
    for lab in labels:
        f = font(int(rng.choice([12, 13, 14, 16]) * scale))
        tw, th = d.textbbox((0, 0), lab, font=f)[2:]
        bw = tw + int(rng.randint(16, 40) * scale)
        bh = th + int(rng.randint(8, 18) * scale)
        for _try in range(60):
            x, y = rng.randint(10, w - bw - 10), rng.randint(int(40 * scale), h - bh - 10)
            box = (x, y, x + bw, y + bh)
            if not any(_overlap(box, u, int(10 * scale)) for u in used):
                col = rng.choice(COLORS)
                d.rounded_rectangle(box, radius=int(6 * scale), fill=col, outline="#c7c7cc")
                tc = "#000" if _luma(col) > 150 else "#fff"
                d.text((x + (bw - tw) / 2, y + (bh - th) / 2 - 2), lab, fill=tc, font=f)
                used.append(box)
                buttons.append(Button(lab, box))
                break
    return img, buttons


def _overlap(a, b, margin=0) -> bool:
    return not (a[2] + margin < b[0] or b[2] + margin < a[0] or a[3] + margin < b[1] or b[3] + margin < a[1])


SIDEBAR = ["General", "Appearance", "Accessibility", "Control Center", "Siri", "Privacy & Security",
           "Desktop & Dock", "Displays", "Wallpaper", "Screen Saver", "Battery", "Lock Screen",
           "Touch ID & Password", "Users & Groups", "Passwords", "Internet Accounts", "Game Center",
           "Wallet & Apple Pay", "Keyboard", "Mouse", "Trackpad", "Printers & Scanners"]
ROW_LABELS = ["Automatic", "Show battery percentage", "Low Power Mode", "Optimize video streaming",
              "Wake for network access", "Prevent automatic sleeping", "Slightly dim the display",
              "True Tone", "Night Shift...", "Advanced...", "Refresh rate", "Color profile",
              "Resolution", "Brightness", "Rotation", "Arrangement...", "Use as", "Mirror Displays",
              "Show all resolutions", "HDR video", "Reduce motion", "Increase contrast", "Keyboard Shortcuts...",
              "Input Sources", "Text Replacements...", "Dictation", "Key repeat rate", "Delay until repeat"]


def make_dense_screen(seed: int, w: int = 2880, h: int = 1864, scale: float = 2.0) -> tuple[Image.Image, list[Button]]:
    """A dense settings-style window: 11-13 pt text, sidebar rows and small controls."""
    rng = random.Random(seed)
    dark = rng.random() < 0.4
    bg, fg, sub = ("#1e1e1e", "#e8e8e8", "#9a9a9a") if dark else ("#ececec", "#1d1d1f", "#6e6e73")
    img = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(img)
    s = scale
    d.rectangle([0, 0, w, int(24 * s)], fill="#3a3a3c" if dark else "#d9d9de")
    d.text((int(12 * s), int(5 * s)), "  System Settings   Edit   View   Window   Help", fill=fg, font=font(int(13 * s)))
    side_w = int(rng.randint(200, 240) * s)
    d.rectangle([0, int(24 * s), side_w, h], fill="#2a2a2c" if dark else "#e3e3e6")
    buttons: list[Button] = []
    y = int(70 * s)
    for lab in rng.sample(SIDEBAR, 16):
        f = font(int(13 * s))
        tw, th = d.textbbox((0, 0), lab, font=f)[2:]
        d.rounded_rectangle([int(14 * s), y + int(4 * s), int(30 * s), y + int(20 * s)], radius=int(4 * s), fill=rng.choice(COLORS[:6]))
        d.text((int(38 * s), y + int(4 * s)), lab, fill=fg, font=f)
        buttons.append(Button(lab, (int(10 * s), y, side_w - int(10 * s), y + int(24 * s))))
        y += int(28 * s)
    x0 = side_w + int(30 * s)
    y = int(60 * s)
    d.text((x0, y), rng.choice(["Displays", "Battery", "Keyboard"]), fill=fg, font=font(int(20 * s)))
    y += int(46 * s)
    for lab in rng.sample(ROW_LABELS, 18):
        f = font(int(rng.choice([11, 12, 13]) * s))
        d.rectangle([x0, y, w - int(40 * s), y + int(34 * s)], fill="#2c2c2e" if dark else "#f6f6f8")
        d.text((x0 + int(12 * s), y + int(9 * s)), lab, fill=fg, font=f)
        kind = rng.choice(["toggle", "button", "popup", "text"])
        cx = w - int(120 * s)
        if kind == "toggle":
            box = (cx + int(40 * s), y + int(8 * s), cx + int(70 * s), y + int(26 * s))
            d.rounded_rectangle(box, radius=int(9 * s), fill=rng.choice(["#34c759", "#8e8e93"]))
            buttons.append(Button(lab + " switch", box))
        elif kind == "button" and lab.endswith("..."):
            f2 = font(int(12 * s))
            tw, th = d.textbbox((0, 0), lab, font=f2)[2:]
            box = (cx - tw, y + int(6 * s), cx + int(16 * s) + 0, y + int(28 * s))
            d.rounded_rectangle(box, radius=int(5 * s), fill="#3a3a3c" if dark else "#ffffff", outline=sub)
            d.text((box[0] + int(8 * s), y + int(9 * s)), lab, fill=fg, font=f2)
            buttons.append(Button(lab, box))
        else:
            d.text((cx - int(20 * s), y + int(10 * s)), rng.choice(["On", "Off", "Default", "Never", "60 Hz"]), fill=sub, font=font(int(11 * s)))
            buttons.append(Button(lab, (x0, y, w - int(40 * s), y + int(34 * s))))
        y += int(38 * s)
        if y > h - int(60 * s):
            break
    rng.shuffle(buttons)
    return img, buttons
