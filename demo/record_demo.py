from __future__ import annotations

import asyncio
import glob
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import edge_tts
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.db import get_connection, init_schema, seed_database

DEMO_DIR = ROOT_DIR / "demo"
TMP_DIR = DEMO_DIR / "tmp"
OUTPUT_MP4 = DEMO_DIR / "leadpulse_ai_demo.mp4"

BACKEND_URL = "http://127.0.0.1:8000"
FRONTEND_URL = "http://127.0.0.1:5173"

VOICE = "en-IN-NeerjaExpressiveNeural"
FALLBACK_VOICE = "en-IN-NeerjaNeural"
RATE = "+0%"

SCENES: list[dict[str, str]] = [
    {
        "id": "scene1",
        "text": (
            "Indian manufacturers and wholesalers receive daily enquiries on WhatsApp and email, "
            "in English, Hinglish, and Marathi. "
            "When teams miss a fifteen-minute response target, deals slip away, "
            "and unapproved discounts hurt margins and cash flow. "
            "LeadPulse AI brings multilingual intake, live response timers, and receivables aging into one workspace."
        ),
    },
    {
        "id": "scene2",
        "text": (
            "Here is a message from Sakha Global Exim in Ahmedabad, asking for one hundred stretch film rolls "
            "with a twelve percent discount. "
            "LeadPulse AI detects the language, drafts a Hinglish reply, and builds a three-point sales call script. "
            "Then our exact Python engine calculates inter-state I G S T of fifteen thousand five hundred rupees, "
            "a total of one lakh one thousand seven hundred rupees, and thirty thousand five hundred rupees as U P I advance. "
            "Because the margin drops to eleven point eight seven percent, below our fifteen percent floor, "
            "invoice conversion stays locked until a manager approves."
        ),
    },
    {
        "id": "scene3",
        "text": (
            "With one click, LeadPulse AI creates a clean A4 Proforma Invoice using ReportLab. "
            "It shows the discounted Net Unit price, the H S N tax table, the approval warning, "
            "and a scannable U P I advance Q R code."
        ),
    },
    {
        "id": "scene4",
        "text": (
            "Once a manager clicks Approve and Unlock Quote, the guardrail clears. "
            "The team can convert the quote into a Tax Invoice right away, "
            "updating the customer balance and moving the card forward on the pipeline board."
        ),
    },
    {
        "id": "scene5",
        "text": (
            "Next, Deccan Agro Exports sends a Marathi enquiry that is missing box dimensions and quantity. "
            "LeadPulse AI highlights the missing specifications, and spots an account overdue by over sixty days, "
            "automatically enforcing one hundred percent advance payment terms. "
            "In the Receivables Ledger, finance teams can copy one-click English, Hinglish, or Marathi-English WhatsApp reminders."
        ),
    },
    {
        "id": "scene6",
        "text": (
            "Clicking Refresh Data syncs every metric in real time. "
            "Built with Fast A P I, S Q Lite, React, and ReportLab, "
            "with offline fallback mode and one hundred percent passing tests, "
            "LeadPulse AI turns messy enquiries into protected cash flow."
        ),
    },
]


def find_ffmpeg_tools() -> tuple[str, str | None]:
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if ffmpeg:
        return ffmpeg, ffprobe

    # Check WinGet Gyan.FFmpeg install path
    local_app = os.environ.get("LOCALAPPDATA", "")
    candidates = glob.glob(
        os.path.join(local_app, "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*", "**", "ffmpeg.exe"),
        recursive=True,
    )
    if candidates:
        ff_path = Path(candidates[0])
        fp_path = ff_path.with_name("ffprobe.exe")
        return str(ff_path), (str(fp_path) if fp_path.exists() else None)

    # Fallback to imageio-ffmpeg
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe(), None
    except Exception:
        pass

    raise RuntimeError("ffmpeg not found on PATH, WinGet Packages, or imageio-ffmpeg.")


def get_audio_duration(ffmpeg: str, ffprobe: str | None, media_path: Path) -> float:
    if ffprobe:
        out = subprocess.check_output(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(media_path),
            ],
            text=True,
        ).strip()
        return float(out)

    proc = subprocess.run(
        [ffmpeg, "-i", str(media_path)],
        capture_output=True,
        text=True,
    )
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr)
    if not m:
        raise RuntimeError(f"Could not parse duration for {media_path}")
    hrs, mins, secs = int(m.group(1)), int(m.group(2)), float(m.group(3))
    return hrs * 3600 + mins * 60 + secs


async def generate_tts_clips(ffmpeg: str, ffprobe: str | None) -> dict[str, tuple[Path, float]]:
    clips: dict[str, tuple[Path, float]] = {}
    for scene in SCENES:
        out_mp3 = TMP_DIR / f"{scene['id']}.mp3"
        if out_mp3.exists() and out_mp3.stat().st_size > 1000:
            dur = get_audio_duration(ffmpeg, ffprobe, out_mp3)
            clips[scene["id"]] = (out_mp3, dur)
            print(f"Cached {out_mp3.name} ({dur:.2f}s)")
            continue

        last_err: Exception | None = None
        for attempt in range(1, 5):
            voice_to_use = VOICE if attempt <= 2 else FALLBACK_VOICE
            try:
                communicate = edge_tts.Communicate(scene["text"], voice_to_use, rate=RATE)
                await communicate.save(str(out_mp3))
                last_err = None
                break
            except Exception as exc:
                last_err = exc
                print(f"Retry {attempt}/4 for {out_mp3.name} ({voice_to_use}): {exc}")
                await asyncio.sleep(1.5 * attempt)
        if last_err is not None:
            raise last_err

        dur = get_audio_duration(ffmpeg, ffprobe, out_mp3)
        clips[scene["id"]] = (out_mp3, dur)
        print(f"Generated {out_mp3.name} ({dur:.2f}s)")
        await asyncio.sleep(0.5)
    return clips


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    font_candidates = [
        r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
    ]
    for fp in font_candidates:
        if os.path.exists(fp):
            return ImageFont.truetype(fp, size=size)
    return ImageFont.load_default()


def create_title_card(
    out_png: Path,
    title: str,
    subtitle: str,
    badge: str,
) -> None:
    w, h = 1920, 1080
    img = Image.new("RGB", (w, h), "#0f172a")
    draw = ImageDraw.Draw(img)

    # Subtle top indigo accent bar
    draw.rectangle([0, 0, w, 10], fill="#4338ca")
    # Center card surface
    card_box = [180, 260, w - 180, h - 260]
    draw.rounded_rectangle(card_box, radius=24, fill="#1e293b", outline="#334155", width=2)

    badge_font = _load_font(26, bold=True)
    title_font = _load_font(64, bold=True)
    sub_font = _load_font(32, bold=False)

    # Badge pill
    draw.rounded_rectangle([260, 330, 260 + 820, 386], radius=28, fill="#312e81", outline="#4f46e5", width=2)
    draw.text((290, 344), badge, font=badge_font, fill="#e0e7ff")

    # Title & subtitle
    draw.text((260, 435), title, font=title_font, fill="#ffffff")
    draw.text((260, 540), subtitle, font=sub_font, fill="#cbd5e1")

    img.save(out_png)


def make_card_video(ffmpeg: str, png_path: Path, out_mp4: Path, duration: float) -> None:
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-loop",
            "1",
            "-i",
            str(png_path),
            "-f",
            "lavfi",
            "-i",
            "anullsrc=channel_layout=stereo:sample_rate=44100",
            "-t",
            f"{duration:.2f}",
            "-vf",
            "scale=1920:1080,fps=30,format=yuv420p",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-shortest",
            str(out_mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def wait_for_url(url: str, timeout_s: float = 35.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2.0) as resp:
                if resp.status < 500:
                    return
        except Exception:
            time.sleep(0.5)
    raise TimeoutError(f"Timed out waiting for {url}")


def is_up(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=1.5) as resp:
            return resp.status < 500
    except Exception:
        return False


def reset_seed_db() -> None:
    db_file = ROOT_DIR / "backend" / "leadpulse.db"
    if db_file.exists():
        db_file.unlink()

    conn = get_connection()
    try:
        init_schema(conn)
        seed_database(conn)
    finally:
        conn.close()


def main() -> None:
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    ffmpeg, ffprobe = find_ffmpeg_tools()
    print(f"Using ffmpeg: {ffmpeg}")

    # 1. Reset DB to clean balanced seed before recording
    reset_seed_db()

    # 2. Generate TTS clips
    clips = asyncio.run(generate_tts_clips(ffmpeg, ffprobe))

    # 3. Generate Intro & Outro video cards
    intro_png = TMP_DIR / "intro.png"
    outro_png = TMP_DIR / "outro.png"
    intro_mp4 = TMP_DIR / "intro.mp4"
    outro_mp4 = TMP_DIR / "outro.mp4"

    create_title_card(
        intro_png,
        title="LeadPulse AI",
        subtitle="Multilingual Quote-to-Cash CRM & ERP Copilot\nTrack 2: Software Development & Business Automation\nGhanex End-Of-Year Buildathon 2026",
        badge="GHANEX BUILDATHON 2026  |  TRACK 2 DEMO",
    )
    create_title_card(
        outro_png,
        title="Built for Zero-Flake SME Operations",
        subtitle="100% Deterministic GST & Margin Math  |  EN / HI / MR\nUPI Advance QR  |  Synthetic Demo Data",
        badge="FASTAPI · SQLITE · REACT · REPORTLAB · PYTEST",
    )
    make_card_video(ffmpeg, intro_png, intro_mp4, duration=3.5)
    make_card_video(ffmpeg, outro_png, outro_mp4, duration=4.0)

    # 4. Start backend & frontend if not already running
    started_procs: list[subprocess.Popen] = []
    try:
        if not is_up(f"{BACKEND_URL}/api/health"):
            p_back = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "8000"],
                cwd=str(ROOT_DIR),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            started_procs.append(p_back)
            wait_for_url(f"{BACKEND_URL}/api/health")

        if not is_up(FRONTEND_URL):
            npm_cmd = "npm.cmd" if os.name == "nt" else "npm"
            p_front = subprocess.Popen(
                [npm_cmd, "run", "dev", "--", "--host", "127.0.0.1", "--port", "5173"],
                cwd=str(ROOT_DIR / "frontend"),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            started_procs.append(p_front)
            wait_for_url(FRONTEND_URL)

        # 5. Record Playwright 1080p browser session
        scene_offsets: dict[str, float] = {}
        webm_path: Path | None = None

        with sync_playwright() as p:
            chrome_path = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
            if chrome_path.exists():
                browser = p.chromium.launch(headless=True, executable_path=str(chrome_path))
            else:
                browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": 1920, "height": 1080},
                record_video_dir=str(TMP_DIR),
                record_video_size={"width": 1920, "height": 1080},
            )
            page = context.new_page()
            rec_start = time.monotonic()

            def pace_scene(scene_id: str, action_fn) -> None:
                t0 = time.monotonic() - rec_start
                scene_offsets[scene_id] = t0
                action_fn()
                elapsed = (time.monotonic() - rec_start) - t0
                target = clips[scene_id][1] + 0.7
                if elapsed < target:
                    page.wait_for_timeout(int((target - elapsed) * 1000))

            # Scene 1: Hook & Dashboard
            def s1():
                page.goto(FRONTEND_URL, wait_until="networkidle")
                page.wait_for_timeout(1500)

            pace_scene("scene1", s1)

            # Scene 2: Hinglish Extraction + IGST + Low Margin
            def s2():
                page.get_by_role("button", name="Hinglish Discount + IGST Guardrail").click()
                page.wait_for_timeout(700)
                page.get_by_role("button", name="Analyze & Create Lead").click()
                page.wait_for_selector("text=Calculated Tax & Margin Summary", timeout=10000)
                page.wait_for_timeout(3000)
                # Scroll right panel down to show totals & approval banner
                drawer_scroll = page.locator("div[role='dialog'] .overflow-y-auto").first
                drawer_scroll.evaluate("el => el.scrollTo({ top: 360, behavior: 'smooth' })")
                page.wait_for_timeout(2000)

            pace_scene("scene2", s2)

            # Scene 3: Proforma Invoice PDF + UPI QR
            def s3():
                page.get_by_role("button", name="Preview PDF").click()
                page.wait_for_timeout(1500)
                drawer_scroll = page.locator("div[role='dialog'] .overflow-y-auto").first
                drawer_scroll.evaluate("el => el.scrollTo({ top: 820, behavior: 'smooth' })")
                page.wait_for_timeout(2000)

            pace_scene("scene3", s3)

            # Scene 4: Manager Approval -> Invoice
            def s4():
                drawer_scroll = page.locator("div[role='dialog'] .overflow-y-auto").first
                drawer_scroll.evaluate("el => el.scrollTo({ top: 420, behavior: 'smooth' })")
                page.wait_for_timeout(800)
                page.get_by_role("button", name="Approve & Unlock Quote").click()
                page.wait_for_selector("text=Manager Approved", timeout=8000)
                page.wait_for_timeout(1400)
                page.get_by_role("button", name="Convert to Invoice").click()
                page.wait_for_selector("text=Mark Invoice Paid", timeout=8000)
                page.wait_for_timeout(1200)

            pace_scene("scene4", s4)

            # Scene 5: Marathi Overdue + Receivables Ledger
            def s5():
                page.get_by_role("button", name="Close quote drawer").click()
                page.wait_for_timeout(600)
                page.get_by_role("button", name="Marathi Overdue + Missing Spec").click()
                page.wait_for_timeout(600)
                page.get_by_role("button", name="Analyze & Create Lead").click()
                page.wait_for_selector("text=Missing Specifications", timeout=10000)
                page.wait_for_timeout(4000)
                drawer_scroll = page.locator("div[role='dialog'] .overflow-y-auto").first
                drawer_scroll.evaluate("el => el.scrollTo({ top: 380, behavior: 'smooth' })")
                page.wait_for_timeout(5500)
                page.get_by_role("button", name="Close quote drawer").click()
                page.wait_for_timeout(600)
                page.get_by_role("button", name="Open Receivables Ledger").click()
                page.wait_for_selector("text=Receivables & AR Aging Ledger", timeout=8000)
                page.wait_for_timeout(1500)
                # Hover over a reminder button on overdue row
                mr_btn = page.locator("div[role='dialog'] button:has-text('mr')").first
                if mr_btn.count() > 0:
                    mr_btn.hover()
                    page.wait_for_timeout(1000)

            pace_scene("scene5", s5)

            # Scene 6: Tech Summary & Close
            def s6():
                page.get_by_role("button", name="Close receivables modal").click()
                page.wait_for_timeout(600)
                page.get_by_role("button", name="Refresh Data").click()
                page.wait_for_timeout(2000)

            pace_scene("scene6", s6)

            video = page.video
            context.close()
            browser.close()
            if video is not None:
                webm_path = Path(video.path())

        if webm_path is None or not webm_path.exists():
            raise RuntimeError("Playwright did not produce a .webm recording.")

        # 6. Mix voiceover tracks onto the recorded .webm at exact scene offsets
        narrated_screen_mp4 = TMP_DIR / "narrated_screen.mp4"
        cmd = [ffmpeg, "-y", "-i", str(webm_path)]
        for scene in SCENES:
            cmd.extend(["-i", str(clips[scene["id"]][0])])

        filter_parts: list[str] = []
        mix_inputs: list[str] = []
        for idx, scene in enumerate(SCENES, start=1):
            delay_ms = max(0, int(scene_offsets[scene["id"]] * 1000))
            lbl = f"a{idx}"
            filter_parts.append(f"[{idx}:a]adelay={delay_ms}|{delay_ms},volume=1.15[{lbl}]")
            mix_inputs.append(f"[{lbl}]")

        filter_parts.append(
            f"{''.join(mix_inputs)}amix=inputs={len(SCENES)}:duration=longest:dropout_transition=0:normalize=0[aout]"
        )

        cmd.extend(
            [
                "-filter_complex",
                ";".join(filter_parts),
                "-map",
                "0:v",
                "-map",
                "[aout]",
                "-vf",
                "scale=1920:1080,fps=30,format=yuv420p",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "21",
                "-c:a",
                "aac",
                "-b:a",
                "160k",
                "-ar",
                "44100",
                "-ac",
                "2",
                str(narrated_screen_mp4),
            ]
        )
        subprocess.run(cmd, check=True)

        # 7. Concatenate intro + narrated_screen + outro -> demo/leadpulse_ai_demo.mp4
        concat_list = TMP_DIR / "concat.txt"
        concat_list.write_text(
            f"file '{intro_mp4.as_posix()}'\n"
            f"file '{narrated_screen_mp4.as_posix()}'\n"
            f"file '{outro_mp4.as_posix()}'\n",
            encoding="utf-8",
        )
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_list),
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "21",
                "-c:a",
                "aac",
                "-b:a",
                "160k",
                "-movflags",
                "+faststart",
                str(OUTPUT_MP4),
            ],
            check=True,
        )

        final_dur = get_audio_duration(ffmpeg, ffprobe, OUTPUT_MP4)
        size_mb = OUTPUT_MP4.stat().st_size / (1024 * 1024)
        print(f"SUCCESS: {OUTPUT_MP4} | Duration: {final_dur:.2f}s | Size: {size_mb:.2f} MB")
    finally:
        for proc in started_procs:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
        # Reset DB back to clean balanced seed state after demo recording
        reset_seed_db()


if __name__ == "__main__":
    main()
