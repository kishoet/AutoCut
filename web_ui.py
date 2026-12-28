import io
import os
import zipfile
import tempfile
import importlib
import streamlit as st
from streamlit import config as _config
import silence_cutter

importlib.reload(silence_cutter)

_config.set_option("server.maxUploadSize", 10240)

st.set_page_config(page_title="AutoCut Web UI", page_icon="✂️", layout="centered")

st.title("✂️ AutoCut — Batch Audio & Video Silence Remover")
st.caption("Upload multiple files or paste local file/folder paths for batch processing.")

ALLOWED_TYPES = ["mp4", "mov", "mkv", "wav", "m4a", "mp3", "aac"]
MAX_PREVIEW_BYTES = 500 * 1024 * 1024


def resolve_local_inputs(raw_text: str, recursive: bool = False):
    lines = [line.strip().strip("'\"") for line in raw_text.splitlines() if line.strip()]
    resolved = []
    missing = []

    for entry in lines:
        if os.path.isdir(entry):
            if recursive:
                for root, _, files in os.walk(entry):
                    for fn in sorted(files):
                        ext = os.path.splitext(fn)[1].lower()
                        if ext in silence_cutter.MEDIA_EXTENSIONS and "_autocut" not in fn:
                            resolved.append(os.path.join(root, fn))
            else:
                for fn in sorted(os.listdir(entry)):
                    full = os.path.join(entry, fn)
                    ext = os.path.splitext(fn)[1].lower()
                    if os.path.isfile(full) and ext in silence_cutter.MEDIA_EXTENSIONS and "_autocut" not in fn:
                        resolved.append(full)
        elif os.path.isfile(entry):
            resolved.append(entry)
        else:
            missing.append(entry)

    seen = set()
    unique = []
    for p in resolved:
        ap = os.path.abspath(p)
        if ap not in seen:
            seen.add(ap)
            unique.append(ap)
    return unique, missing


def render_file_preview(item: dict):
    if item.get("status") != "ok":
        st.caption(item.get("error") or "No preview available.")
        return

    out_path = item.get("output_path") or ""
    ext = os.path.splitext(out_path)[1].lower()
    if ext == ".xml":
        st.caption(f"Premiere Pro XML generated: `{out_path}`")
        return

    data = item.get("preview_bytes")
    if data is None:
        if not out_path or not os.path.exists(out_path):
            st.caption("No preview available (temp file expired; re-run or enable ZIP).")
            return
        size = os.path.getsize(out_path)
        if size > MAX_PREVIEW_BYTES:
            st.caption(f"Skipped inline preview ({size / (1024**3):.2f} GB > 500 MB). File saved at: `{out_path}`")
            return
        with open(out_path, "rb") as f:
            data = f.read()

    if item.get("has_video"):
        st.video(data)
    else:
        st.audio(data, format="audio/wav" if ext == ".wav" else None)

    out_name = os.path.basename(out_path) or f"{os.path.splitext(item['file'])[0]}_autocut.wav"
    mime = "video/mp4" if item.get("has_video") else "audio/wav"
    st.download_button(
        label=f"⬇️ Download {out_name}",
        data=data,
        file_name=out_name,
        mime=mime,
        key=f"dl_{item['file']}_{abs(hash(out_path))}",
        use_container_width=True,
    )


tab_upload, tab_path = st.tabs([
    "📁 Drag & Drop Multiple Files",
    "⚡ Local File / Folder Paths (Instant / Any Size)",
])

uploaded_files = []
local_text = ""
recursive_scan = False
local_subfolder = "autocut_output"

with tab_upload:
    uploaded_files = st.file_uploader(
        "Upload Media Files",
        type=ALLOWED_TYPES,
        accept_multiple_files=True,
    )
    if uploaded_files:
        st.caption(f"{len(uploaded_files)} file(s) queued for upload.")

with tab_path:
    local_text = st.text_area(
        "Paste file paths (one per line) or a folder path:",
        placeholder="/Users/kishore/Movies/MatchDay\n# or:\n/Users/kishore/Movies/clip1.mp4\n/Users/kishore/Movies/clip2.mp4",
        height=110,
    )
    recursive_scan = st.checkbox("Scan subfolders recursively", value=False)
    local_subfolder = st.text_input(
        "Output subfolder name (leave blank to save next to each file)",
        value="autocut_output",
    ).strip()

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
    db = st.slider("Silence Threshold (dB)", -60.0, -10.0, default_db, 0.5)
    pad = st.slider("Speech Padding (seconds)", 0.0, 0.5, default_pad, 0.01)
with col2:
    min_silence = st.slider("Min Silence Duration (seconds)", 0.05, 2.0, default_sil, 0.05)
    mode = st.selectbox("Output Mode", ["Direct Render (.mp4 / .wav)", "Premiere Pro Timeline (.xml)"])

opt1, opt2 = st.columns(2)
with opt1:
    continue_on_error = st.checkbox("Continue batch if a file fails", value=True)
with opt2:
    create_zip_for_local = st.checkbox("Build ZIP for local batch", value=False)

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

has_uploads = bool(uploaded_files)
has_local = bool(local_text.strip())

run_clicked = st.button(
    "Run Batch AutoCut",
    type="primary",
    use_container_width=True,
    disabled=not (has_uploads or has_local),
)

if run_clicked:
    progress_bar = st.progress(0.0)
    status_text = st.empty()

    def on_progress(done, total, current_name):
        pct = (done / total) if total else 1.0
        progress_bar.progress(min(max(pct, 0.0), 1.0))
        status_text.text(f"Processing ({done}/{total}): {current_name}")

    results = []
    zip_buffer = io.BytesIO()

    if has_local:
        paths, missing = resolve_local_inputs(local_text, recursive=recursive_scan)
        for m in missing:
            results.append({
                "file": m,
                "status": "error",
                "has_video": False,
                "orig_s": 0.0,
                "new_s": 0.0,
                "saved_s": 0.0,
                "cuts": 0,
                "output_path": None,
                "error": "Path not found",
            })

        if paths:
            for src_path in paths:
                parent_dir = os.path.dirname(src_path)
                out_dir = os.path.join(parent_dir, local_subfolder) if local_subfolder else parent_dir
                res = silence_cutter.batch_process(
                    [src_path],
                    output_dir=out_dir,
                    noise_db=db,
                    min_silence=min_silence,
                    pad=pad,
                    mode=mode,
                    normalize_audio=normalize_audio,
                    target_lufs=target_lufs,
                    continue_on_error=continue_on_error,
                    progress_callback=lambda d, t, name: on_progress(
                        len(results), len(paths) + len(missing), name
                    ),
                )
                results.extend(res)

            if create_zip_for_local:
                with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
                    for r in results:
                        if r["status"] == "ok" and r["output_path"] and os.path.exists(r["output_path"]):
                            zf.write(r["output_path"], arcname=os.path.basename(r["output_path"]))
            progress_bar.progress(1.0)
            status_text.text("Batch complete.")
    else:
        with tempfile.TemporaryDirectory() as tmpdir:
            in_dir = os.path.join(tmpdir, "input")
            out_dir = os.path.join(tmpdir, "output")
            os.makedirs(in_dir, exist_ok=True)
            os.makedirs(out_dir, exist_ok=True)

            staged_paths = []
            for uf in uploaded_files:
                dst = os.path.join(in_dir, uf.name)
                with open(dst, "wb") as f:
                    f.write(uf.getbuffer())
                staged_paths.append(dst)

            results = silence_cutter.batch_process(
                staged_paths,
                output_dir=out_dir,
                noise_db=db,
                min_silence=min_silence,
                pad=pad,
                mode=mode,
                normalize_audio=normalize_audio,
                target_lufs=target_lufs,
                continue_on_error=continue_on_error,
                progress_callback=on_progress,
            )

            with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
                for r in results:
                    out_p = r.get("output_path")
                    if r["status"] == "ok" and out_p and os.path.exists(out_p):
                        size = os.path.getsize(out_p)
                        if size <= MAX_PREVIEW_BYTES:
                            with open(out_p, "rb") as f:
                                data = f.read()
                            r["preview_bytes"] = data
                            zf.writestr(os.path.basename(out_p), data)
                        else:
                            zf.write(out_p, arcname=os.path.basename(out_p))

    st.session_state["batch_results"] = results
    st.session_state["batch_zip"] = zip_buffer.getvalue()

if "batch_results" in st.session_state:
    results = st.session_state["batch_results"]
    zip_bytes = st.session_state.get("batch_zip", b"")

    ok_rows = [r for r in results if r["status"] == "ok"]
    total_orig = sum(r["orig_s"] for r in ok_rows)
    total_saved = sum(r["saved_s"] for r in ok_rows)

    m1, m2, m3 = st.columns(3)
    m1.metric("Succeeded", f"{len(ok_rows)} / {len(results)}")
    m2.metric("Total Original", f"{total_orig:.1f}s")
    m3.metric("Total Silence Cut", f"{total_saved:.1f}s")

    st.subheader("Previews")
    for idx, r in enumerate(results):
        label = (
            f"{r['file']} — {r['orig_s']:.1f}s → {r['new_s']:.1f}s ({r['cuts']} cuts)"
            if r["status"] == "ok"
            else f"{r['file']} — {r['status']}"
        )
        with st.expander(label, expanded=(len(results) <= 3 and idx == 0)):
            render_file_preview(r)

    if zip_bytes:
        st.download_button(
            label="⬇️ Download All Outputs (.zip)",
            data=zip_bytes,
            file_name="autocut_batch.zip",
            mime="application/zip",
            use_container_width=True,
        )