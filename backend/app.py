import io
import os
import re
import zipfile
import tempfile
import shutil
from flask import Flask, request, send_file, jsonify
from flask_cors import CORS
from werkzeug.utils import secure_filename
from moviepy.editor import VideoFileClip, AudioFileClip  

app = Flask(__name__)
CORS(app, resources={r"/api/*": {"origins": "*"}})


def parse_base_and_start(base_name: str):
    """
    If user enters something like 'sudo1', start at 1 and prefix 'sudo'.
    If user enters 'sudo', start at 1 and prefix 'sudo'.
    """
    base_name = base_name.strip()
    m = re.match(r'^(.*?)(\d+)$', base_name)
    if m:
        prefix = m.group(1)
        start = int(m.group(2))
    else:
        prefix = base_name
        start = 1
    return prefix, start


@app.route("/api/rename", methods=["POST"])
def rename_files():
    files = request.files.getlist("files")
    base_name = request.form.get("baseName", "").strip()
    keep_ext = request.form.get("keepExtension", "true").lower() == "true"

    if not files or not base_name:
        return jsonify({"error": "Missing files or baseName"}), 400

    prefix, start_num = parse_base_and_start(base_name)

    # Create in-memory zip
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for i, f in enumerate(files):
            data = f.read()
            ext = os.path.splitext(f.filename)[1] if keep_ext else ""
            new_name = f"{prefix}{start_num + i}{ext}"
            zf.writestr(new_name, data)

    zip_buffer.seek(0)
    download_name = f"{secure_filename(prefix or 'renamed')}_renamed.zip"
    return send_file(
        zip_buffer,
        mimetype="application/zip",
        as_attachment=True,
        download_name=download_name
    )


@app.route("/api/replace-audio", methods=["POST"])
def replace_audio():
    videos = request.files.getlist("video")
    audios = request.files.getlist("audio")

    if not videos or not audios:
        return jsonify({"error": "Missing video or audio file(s)"}), 400

    if len(videos) != len(audios):
        return jsonify({"error": "Number of videos and audios must match"}), 400

    # Temporary working directory
    workdir = tempfile.mkdtemp()

    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for idx, (vfile, afile) in enumerate(zip(videos, audios), start=1):
            vpath = os.path.join(workdir, secure_filename(vfile.filename))
            apath = os.path.join(workdir, secure_filename(afile.filename))
            out_path = os.path.join(workdir, f"merged_{idx}.mp4")

            vfile.save(vpath)
            afile.save(apath)

            video_clip = None
            audio_clip = None
            final_clip = None

            try:
                video_clip = VideoFileClip(vpath).without_audio()  # mute original audio
                audio_clip = AudioFileClip(apath)

                # Trim audio if it's longer than video
                if audio_clip.duration > video_clip.duration:
                    audio_clip = audio_clip.subclip(0, video_clip.duration)

                final_clip = video_clip.set_audio(audio_clip)
                final_clip.write_videofile(
                    out_path, codec="libx264", audio_codec="aac", verbose=False, logger=None
                )

                with open(out_path, "rb") as f:
                    zf.writestr(f"merged_{idx}.mp4", f.read())

            finally:
                # ✅ Ensure clips are closed before cleanup
                if video_clip:
                    video_clip.close()
                if audio_clip:
                    audio_clip.close()
                if final_clip:
                    final_clip.close()

    # Cleanup temp directory
    shutil.rmtree(workdir, ignore_errors=True)

    zip_buffer.seek(0)
    return send_file(
        zip_buffer,
        mimetype="application/zip",
        as_attachment=True,
        download_name="merged_videos.zip"
    )

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
