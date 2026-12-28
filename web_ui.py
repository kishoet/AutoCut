import os
import tempfile
import importlib
import streamlit as st
from streamlit import config as _config
import silence_cutter

importlib.reload(silence_cutter)

_config.set_option("server.maxUploadSize", 10240)

st.set_page_config(page_title="AutoCut Web UI", page_icon="✂️", layout="centered")

st.title("✂️ AutoCut — Audio & Video Silence Remover")
st.caption("Upload a file (up to 10 GB) or paste a local file path for instant zero-copy processing.")

tab_upload, tab_path = st.tabs(["📁 Drag & Drop Upload (Up to 10 GB)", "⚡ Local File Path (Instant / Any Size)"])

uploaded_file = None
local_path = ""

with tab_upload:
    uploaded_file = st.file_uploader(
        "Upload Media File",
        type=["mp4", "mov", "mkv", "wav", "m4a", "mp3", "aac"],
    )

with tab_path:
    local_path = st.text_input(
        "Paste or drag your file path here:",
        placeholder="/Users/kishore/Movies/recording.mp4",
    ).strip().strip("'\"")

st.subheader("Cut Settings")

preset = st.radio(
    "Quick Presets:",
    ["Custom", "Tight YouTube Cuts", "Natural Voiceover", "Noisy Room"],
    horizontal=True,
)

default_db, default_sil, default_pad = -28.0, 0.25, 0.08
if preset == "Tight YouTube Cuts":
    default_db, default_sil, default_pad = -26.0, 0.18, 0.05
elif preset == "Natural Voiceover":
    default_db, default_sil, default_pad = -34.0, 0.45, 0.14
elif preset == "Noisy Room":
    default_db, default_sil, default_pad = -22.0, 0.25, 0.08

col1, col2 = st.columns(2)
with col1:
    db = st.slider(
        "Silence Threshold (dB)",
        min_value=-60.0,
        max_value=-10.0,
        value=default_db,
        step=0.5,
        help="Higher (closer to -10 dB) cuts more aggressively.",
    )
    pad = st.slider(
        "Speech Padding (seconds)",
        min_value=0.0,
        max_value=0.5,
        value=default_pad,
        step=0.01,
        help="Buffer kept before and after speech so words don't sound clipped.",
    )

with col2:
    min_silence = st.slider(
        "Min Silence Duration (seconds)",
        min_value=0.05,
        max_value=2.0,
        value=default_sil,
        step=0.05,
        help="Pauses shorter than this are left alone.",
    )
    mode = st.selectbox(
        "Output Mode",
        ["Direct Render (.mp4 / .wav)", "Premiere Pro Timeline (.xml)"],
    )

normalize_audio = st.checkbox(
    "🔊 Auto-Boost Low Audio (Clarity Normalization)",
    value=True,
    help="Safely raises quiet recordings without clipping or distortion (Direct Render mode).",
)

target_lufs = -14.0
if normalize_audio:
    target_lufs = st.slider(
        "Target Loudness (LUFS) — higher is louder",
        min_value=-22.0,
        max_value=-9.0,
        value=-14.0,
        step=0.5,
        help="-14 LUFS is standard YouTube loudness. Move right (-12 to -10 LUFS) for extra punchy volume.",
    )

has_input = (uploaded_file is not None) or bool(local_path)

if has_input:
    if st.button("Run AutoCut", type="primary", use_container_width=True):
        if local_path and not os.path.exists(local_path):
            st.error(f"File not found: `{local_path}`")
        else:
            with st.spinner("Analyzing audio and generating cuts..."):
                with tempfile.TemporaryDirectory() as tmpdir:
                    if local_path:
                        input_path = local_path
                        orig_name = os.path.basename(local_path)
                        out_dir = os.path.dirname(local_path)
                    else:
                        orig_name = uploaded_file.name
                        input_path = os.path.join(tmpdir, orig_name)
                        out_dir = tmpdir
                        with open(input_path, "wb") as f:
                            f.write(uploaded_file.getbuffer())

                    base_name, ext = os.path.splitext(orig_name)
                    orig_duration, _, _, has_video = silence_cutter.get_media_info(input_path)
                    segments = silence_cutter.detect_active_segments(input_path, db, min_silence, pad)

                    if not segments:
                        st.error("No speech detected! Try lowering the Silence Threshold (e.g., -40 dB).")
                    else:
                        new_duration = sum(end - start for start, end in segments)
                        saved_sec = max(0.0, orig_duration - new_duration)

                        m1, m2, m3 = st.columns(3)
                        m1.metric("Original Length", f"{orig_duration:.1f}s")
                        m2.metric("New Length", f"{new_duration:.1f}s")
                        m3.metric("Silence Removed", f"{saved_sec:.1f}s ({len(segments)} cuts)")

                        if "Premiere Pro" in mode:
                            out_filename = f"{base_name}_autocut.xml"
                            out_path = os.path.join(out_dir, out_filename)
                            silence_cutter.export_premiere_xml(input_path, segments, out_path)
                            if local_path:
                                st.success(f"Saved directly next to your original file: `{out_path}`")
                            with open(out_path, "rb") as f:
                                st.download_button(
                                    label="⬇️ Download Premiere Pro XML",
                                    data=f.read(),
                                    file_name=out_filename,
                                    mime="application/xml",
                                    use_container_width=True,
                                )
                        else:
                            out_ext = ext if has_video else ".wav"
                            out_filename = f"{base_name}_autocut{out_ext}"
                            out_path = os.path.join(out_dir, out_filename)
                            silence_cutter.render_direct(
                                input_path, segments, out_path, has_video,
                                normalize_audio=normalize_audio,
                                target_lufs=target_lufs,
                            )

                            if local_path:
                                st.success(f"Saved directly next to your original file: `{out_path}`")

                            with open(out_path, "rb") as f:
                                file_bytes = f.read()

                            if len(file_bytes) < 500 * 1024 * 1024:
                                st.subheader("Preview")
                                if has_video:
                                    st.video(file_bytes)
                                else:
                                    st.audio(file_bytes, format="audio/wav")

                            st.download_button(
                                label=f"⬇️ Download {out_filename}",
                                data=file_bytes,
                                file_name=out_filename,
                                mime="video/mp4" if has_video else "audio/wav",
                                use_container_width=True,
                            )
