import os
import io
import base64
import shutil
import subprocess
import tempfile
import tkinter as tk
from core.win_icons import get_windows_icon_ppm

VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov", ".webm"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
ARCHIVE_EXTS = {".zip", ".rar", ".7z", ".tar", ".gz"}


def detect_file_category(filename: str) -> str:
    ext = os.path.splitext(filename)[1].lower()
    if ext in VIDEO_EXTS:
        return "video"
    if ext in IMAGE_EXTS:
        return "image"
    if ext in ARCHIVE_EXTS:
        return "archive"
    return "document"


def generate_thumbnail_b64(filepath: str) -> str:
    """Генерира PNG миниатюра (140x84) в base64, четима директно от Tkinter."""
    ext = os.path.splitext(filepath)[1].lower()

    # 1. Кадър от видео чрез OpenCV или FFmpeg
    if ext in VIDEO_EXTS:
        try:
            import cv2
            cap = cv2.VideoCapture(filepath)
            cap.set(cv2.CAP_PROP_POS_MSEC, 1500)
            ok, frame = cap.read()
            cap.release()
            if ok:
                resized = cv2.resize(frame, (140, 84))
                ok_enc, buf = cv2.imencode(".png", resized)
                if ok_enc:
                    return base64.b64encode(buf.tobytes()).decode("ascii")
        except Exception:
            pass

        if shutil.which("ffmpeg"):
            try:
                with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                    tmp_path = tmp.name
                subprocess.run(
                    ["ffmpeg", "-y", "-ss", "00:00:01", "-i", filepath, "-vframes", "1", "-vf", "scale=140:84", tmp_path],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5
                )
                if os.path.exists(tmp_path) and os.path.getsize(tmp_path) > 0:
                    with open(tmp_path, "rb") as f:
                        data = f.read()
                    os.remove(tmp_path)
                    return base64.b64encode(data).decode("ascii")
            except Exception:
                pass

    # 2. Умалена снимка чрез Pillow
    if ext in IMAGE_EXTS:
        try:
            from PIL import Image
            with Image.open(filepath) as img:
                img.thumbnail((140, 84))
                buf = io.BytesIO()
                img.convert("RGB").save(buf, format="PNG")
                return base64.b64encode(buf.getvalue()).decode("ascii")
        except Exception:
            pass

    return ""


def create_tk_preview(b64_data: str, category: str, ext: str) -> tk.PhotoImage:
    """1) Стриймнат thumbnail -> 2) Истинска Windows икона -> 3) Резервна цветна карта."""
    if b64_data:
        try:
            return tk.PhotoImage(data=b64_data)
        except Exception:
            pass

    ppm_icon = get_windows_icon_ppm(ext, width=140, height=84)
    if ppm_icon:
        try:
            return tk.PhotoImage(data=ppm_icon)
        except Exception:
            pass

    palette = {
        "video": ("#1f6feb", "#58a6ff"),
        "image": ("#238636", "#3fb950"),
        "archive": ("#9e6a03", "#d29922"),
        "document": ("#30363d", "#8b949e"),
    }
    bg, accent = palette.get(category, ("#30363d", "#8b949e"))
    img = tk.PhotoImage(width=140, height=84)
    img.put(bg, to=(0, 0, 140, 84))
    img.put(accent, to=(0, 0, 140, 5))
    return img