# ✂️ AutoCut — Audio & Video Silence Remover

[![Open in Streamlit](https://streamlit.io)](https://kishoet-autocut.streamlit.app/)

🚀 **Live App:** [https://kishoet-autocut.streamlit.app/](https://kishoet-autocut.streamlit.app/)

An FFmpeg-powered Streamlit web app that removes silent pauses from video and audio files, levels low speech (`LUFS`), and exports Premiere Pro `.xml` timelines.

## Key Features
- **Silence Removal:** Cuts pauses using FFmpeg with adjustable threshold (`dB`), minimum duration, and speech padding.
- **Quick Presets:** Includes *Tight YouTube Cuts*, *Natural Voiceover*, and *Noisy Room*.
- **Loudness Boost:** Normalizes quiet audio (`-22` to `-9 LUFS`) without clipping.
- **Output Modes:** Export ready-to-use `.mp4`/`.wav` files or Premiere Pro `.xml` timelines.

## Run Locally (macOS)
```bash
brew install ffmpeg python
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
streamlit run web_ui.py
```
