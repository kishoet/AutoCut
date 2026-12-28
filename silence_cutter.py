import subprocess
import re
import os
import xml.etree.ElementTree as ET
from xml.dom import minidom

MEDIA_EXTENSIONS = {".mp4", ".mov", ".mkv", ".wav", ".m4a", ".mp3", ".aac"}


def get_media_info(media_path):
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration:stream=codec_type,r_frame_rate",
        "-of", "default=noprint_wrappers=1", media_path
    ]
    output = subprocess.check_output(cmd, text=True)

    duration = 0.0
    fps = 30.0
    has_video = False
    is_ntsc = False

    for line in output.splitlines():
        if line.startswith("duration="):
            duration = float(line.split("=")[1])
        elif line.startswith("codec_type=video"):
            has_video = True
        elif line.startswith("r_frame_rate=") and has_video:
            num, den = map(int, line.split("=")[1].split("/"))
            if den > 0 and num > 0:
                raw_fps = num / den
                if abs(raw_fps - 23.976) < 0.1:
                    fps, is_ntsc = 24, True
                elif abs(raw_fps - 29.97) < 0.1:
                    fps, is_ntsc = 30, True
                elif abs(raw_fps - 59.94) < 0.1:
                    fps, is_ntsc = 60, True
                else:
                    fps, is_ntsc = round(raw_fps), False

    return duration, fps, is_ntsc, has_video


def detect_active_segments(media_path, noise_db=-35, min_silence=0.4, pad=0.15):
    duration, _, _, _ = get_media_info(media_path)

    cmd = [
        "ffmpeg", "-i", media_path,
        "-af", f"silencedetect=noise={noise_db}dB:d={min_silence}",
        "-f", "null", "-"
    ]
    result = subprocess.run(cmd, stderr=subprocess.PIPE, text=True)

    silence_starts = [float(x) for x in re.findall(r"silence_start: ([0-9.]+)", result.stderr)]
    silence_ends = [float(x) for x in re.findall(r"silence_end: ([0-9.]+)", result.stderr)]

    silences = []
    for i in range(len(silence_starts)):
        s_start = silence_starts[i]
        s_end = silence_ends[i] if i < len(silence_ends) else duration
        silences.append((s_start, s_end))

    active = []
    cursor = 0.0
    for s_start, s_end in silences:
        if s_start > cursor:
            seg_start = max(0.0, cursor - pad)
            seg_end = min(duration, s_start + pad)
            if seg_end - seg_start > 0.05:
                active.append((seg_start, seg_end))
        cursor = s_end

    if cursor < duration:
        active.append((max(0.0, cursor - pad), duration))

    merged = []
    for start, end in active:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))

    return merged


def export_premiere_xml(media_path, segments, output_xml):
    _, fps, is_ntsc, has_video = get_media_info(media_path)
    abs_path = os.path.abspath(media_path)
    file_url = f"file://localhost{abs_path}"
    filename = os.path.basename(media_path)

    xmeml = ET.Element("xmeml", version="4")
    sequence = ET.SubElement(xmeml, "sequence")
    ET.SubElement(sequence, "name").text = f"{filename}_AutoCut"

    rate = ET.SubElement(sequence, "rate")
    ET.SubElement(rate, "timebase").text = str(fps)
    ET.SubElement(rate, "ntsc").text = "TRUE" if is_ntsc else "FALSE"

    media = ET.SubElement(sequence, "media")
    if has_video:
        video = ET.SubElement(media, "video")
        v_track = ET.SubElement(video, "track")
    audio = ET.SubElement(media, "audio")
    a_track = ET.SubElement(audio, "track")

    timeline_cursor = 0
    file_defined = False

    for idx, (start_s, end_s) in enumerate(segments):
        in_frame = int(round(start_s * fps))
        out_frame = int(round(end_s * fps))
        duration = out_frame - in_frame
        if duration <= 0:
            continue

        if has_video:
            v_clip = ET.SubElement(v_track, "clipitem", id=f"vclip-{idx}")
            ET.SubElement(v_clip, "name").text = filename
            ET.SubElement(v_clip, "start").text = str(timeline_cursor)
            ET.SubElement(v_clip, "end").text = str(timeline_cursor + duration)
            ET.SubElement(v_clip, "in").text = str(in_frame)
            ET.SubElement(v_clip, "out").text = str(out_frame)
            file_el = ET.SubElement(v_clip, "file", id="source-file-1")
            if not file_defined:
                ET.SubElement(file_el, "name").text = filename
                ET.SubElement(file_el, "pathurl").text = file_url
                file_defined = True

        a_clip = ET.SubElement(a_track, "clipitem", id=f"aclip-{idx}")
        ET.SubElement(a_clip, "name").text = filename
        ET.SubElement(a_clip, "start").text = str(timeline_cursor)
        ET.SubElement(a_clip, "end").text = str(timeline_cursor + duration)
        ET.SubElement(a_clip, "in").text = str(in_frame)
        ET.SubElement(a_clip, "out").text = str(out_frame)
        file_el_a = ET.SubElement(a_clip, "file", id="source-file-1")
        if not file_defined:
            ET.SubElement(file_el_a, "name").text = filename
            ET.SubElement(file_el_a, "pathurl").text = file_url
            file_defined = True

        timeline_cursor += duration

    rough = ET.tostring(xmeml, "utf-8")
    pretty = minidom.parseString(rough).toprettyxml(indent="  ")
    with open(output_xml, "w", encoding="utf-8") as f:
        f.write(pretty)


def render_direct(media_path, segments, output_file, has_video, normalize_audio=True, target_lufs=-14.0):
    if not segments:
        raise ValueError("No active segments to render.")

    filters = []
    concat_inputs = ""

    for i, (start, end) in enumerate(segments):
        if has_video:
            filters.append(f"[0:v]trim=start={start}:end={end},setpts=PTS-STARTPTS[v{i}];")
        filters.append(f"[0:a]atrim=start={start}:end={end},asetpts=PTS-STARTPTS[a{i}];")
        concat_inputs += f"[v{i}][a{i}]" if has_video else f"[a{i}]"

    v_count = 1 if has_video else 0

    if normalize_audio:
        out_streams = "[outv][raw_a]" if has_video else "[raw_a]"
        filters.append(f"{concat_inputs}concat=n={len(segments)}:v={v_count}:a=1{out_streams};")
        filters.append(f"[raw_a]highpass=f=75,loudnorm=I={target_lufs}:TP=-1.5:LRA=11[outa]")
    else:
        out_streams = "[outv][outa]" if has_video else "[outa]"
        filters.append(f"{concat_inputs}concat=n={len(segments)}:v={v_count}:a=1{out_streams}")

    cmd = ["ffmpeg", "-y", "-i", media_path, "-filter_complex", "".join(filters)]
    if has_video:
        cmd += ["-map", "[outv]", "-map", "[outa]", "-c:v", "libx264", "-crf", "18", "-preset", "fast", "-c:a", "aac", "-b:a", "320k"]
    else:
        cmd += ["-map", "[outa]", "-c:a", "pcm_s24le"]
    cmd.append(output_file)

    subprocess.run(cmd, check=True)


def process_file(
    input_path,
    output_dir=None,
    noise_db=-28.0,
    min_silence=0.25,
    pad=0.08,
    mode="Direct Render (.mp4 / .wav)",
    normalize_audio=True,
    target_lufs=-14.0,
):
    orig_name = os.path.basename(input_path)
    base_name, ext = os.path.splitext(orig_name)
    out_dir = output_dir or os.path.dirname(os.path.abspath(input_path))
    os.makedirs(out_dir, exist_ok=True)

    orig_duration, _, _, has_video = get_media_info(input_path)
    segments = detect_active_segments(input_path, noise_db, min_silence, pad)

    if not segments:
        return {
            "file": orig_name,
            "status": "skipped",
            "has_video": has_video,
            "orig_s": orig_duration,
            "new_s": 0.0,
            "saved_s": 0.0,
            "cuts": 0,
            "output_path": None,
            "error": "No speech detected",
        }

    new_duration = sum(end - start for start, end in segments)
    saved_sec = max(0.0, orig_duration - new_duration)

    if "Premiere Pro" in mode:
        out_path = os.path.join(out_dir, f"{base_name}_autocut.xml")
        export_premiere_xml(input_path, segments, out_path)
    else:
        out_ext = ext.lower() if has_video else ".wav"
        out_path = os.path.join(out_dir, f"{base_name}_autocut{out_ext}")
        render_direct(
            input_path,
            segments,
            out_path,
            has_video,
            normalize_audio=normalize_audio,
            target_lufs=target_lufs,
        )

    return {
        "file": orig_name,
        "status": "ok",
        "has_video": has_video,
        "orig_s": orig_duration,
        "new_s": new_duration,
        "saved_s": saved_sec,
        "cuts": len(segments),
        "output_path": out_path,
        "error": None,
    }


def batch_process(
    input_paths,
    output_dir=None,
    noise_db=-28.0,
    min_silence=0.25,
    pad=0.08,
    mode="Direct Render (.mp4 / .wav)",
    normalize_audio=True,
    target_lufs=-14.0,
    continue_on_error=True,
    progress_callback=None,
):
    results = []
    total = len(input_paths)

    for idx, path in enumerate(input_paths):
        if progress_callback:
            progress_callback(idx, total, os.path.basename(path))
        try:
            res = process_file(
                path,
                output_dir=output_dir,
                noise_db=noise_db,
                min_silence=min_silence,
                pad=pad,
                mode=mode,
                normalize_audio=normalize_audio,
                target_lufs=target_lufs,
            )
        except Exception as exc:
            res = {
                "file": os.path.basename(path),
                "status": "error",
                "has_video": False,
                "orig_s": 0.0,
                "new_s": 0.0,
                "saved_s": 0.0,
                "cuts": 0,
                "output_path": None,
                "error": str(exc),
            }
            results.append(res)
            if not continue_on_error:
                break
            continue
        results.append(res)

    if progress_callback:
        progress_callback(total, total, "Done")
    return results