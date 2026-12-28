# ✂️ AutoCut — Audio & Video Silence Remover

A fast, FFmpeg-powered Web UI built with **Streamlit** that automatically detects and removes silent pauses from video and audio recordings—with built-in clarity loudness normalization (`LUFS`) and direct **Premiere Pro `.xml`** timeline export.

## Features
- **Instant Silence Removal:** Automatically detects pauses using `ffmpeg silencedetect` with customizable threshold (`dB`), minimum silence duration, and speech padding.
- **Presets Included:** One-click presets for *Tight YouTube Cuts*, *Natural Voiceover*, and *Noisy Room*.
- **Auto-Boost Low Audio:** Normalizes quiet recordings to `-14 LUFS` (adjustable from `-22` to `-9 LUFS`) with a `-1.5 dBTP` true-peak limiter so speech gets louder without clipping.
- **Dual Output Modes:**
  - **Direct Render (`.mp4` / `.wav`):** Trims, stitches, and exports ready-to-upload media.
  - **Premiere Pro Timeline (`.xml`):** Generates a frame-accurate sequence XML for non-destructive editing in Adobe Premiere Pro.
- **Large File Support:** Supports drag-and-drop uploads up to 10 GB locally, plus a zero-copy **Local File Path** tab for instant processing on macOS.

## Local Setup (macOS / Linux)

1. **Install FFmpeg & Python:**
   ```bash
   brew install ffmpeg python
   ```

2. **Create a virtual environment & install Streamlit:**
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```

3. **Run the Web UI:**
   ```bash
   streamlit run web_ui.py
   ```
