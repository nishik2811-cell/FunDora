"""Download OIA-DDR (CC BY-NC-SA 4.0, public Google Drive) and extract its DR-grading subset onto external storage.

The dataset is one zip split into 10 parts (~1.5 GB each): parts are downloaded to <out>/parts/, then streamed in
order through an unzipper; only DR_grading images are kept, resized to longest side 1024 px, JPEG q95. Labels come
from the grading txt files (0-4 = ICDR grades, 5 = ungradable). Output layout matches decode.py (labels.csv + images/).
DDR has no patient ids, so each image is its own group. External data only ever enters training folds.

Usage: python ml/fetch_ddr.py "/run/media/<user>/<drive>/FunDora-data/ddr" [--keep-parts]
"""
import csv
import io
import sys
from pathlib import Path

import gdown
import httpx
from PIL import Image
from stream_unzip import stream_unzip

FOLDER = "https://drive.google.com/drive/folders/1z6tSFmxW_aNayUqVxx6h6bY4kwGzUTEC"
NAMES = {0: "No DR", 1: "Mild NPDR", 2: "Moderate NPDR", 3: "Severe NPDR", 4: "PDR", 5: "Ungradable"}
MAX_SIDE = 1024


def concatenated(parts, size=1 << 20):
    for p in parts:
        with open(p, "rb") as f:
            while chunk := f.read(size):
                yield chunk


def main(out: str, keep_parts: bool) -> None:
    out_dir = Path(out)
    parts_dir, img_dir = out_dir / "parts", out_dir / "images"
    parts_dir.mkdir(parents=True, exist_ok=True)
    img_dir.mkdir(parents=True, exist_ok=True)

    files = gdown.download_folder(FOLDER, skip_download=True, quiet=True)
    parts = []
    for f in sorted(files, key=lambda f: f.path):
        dest = parts_dir / Path(f.path).name
        if not dest.exists():
            print("downloading", dest.name, flush=True)
            tmp = dest.with_suffix(dest.suffix + ".partial")
            # Drive's direct route (gdown's route hits the "too many users" quota page for popular files).
            url = f"https://drive.usercontent.google.com/download?id={f.id}&export=download&confirm=t"
            with httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(30, read=300)) as r:
                r.raise_for_status()
                if "text/html" in r.headers.get("content-type", ""):
                    raise SystemExit(f"Drive returned a web page instead of {dest.name} (quota or permission)")
                with open(tmp, "wb") as out_f:
                    for chunk in r.iter_bytes(1 << 20):
                        out_f.write(chunk)
            tmp.rename(dest)
        parts.append(dest)

    labels: dict[str, int] = {}
    saved: list[str] = []
    for name, _size, chunks in stream_unzip(concatenated(parts)):
        name = name.decode(errors="replace")
        low = name.lower()
        if "dr_grading" not in low:
            for _ in chunks:
                pass
            continue
        if low.endswith(".txt"):
            for line in b"".join(chunks).decode().splitlines():
                bits = line.split()
                if len(bits) == 2 and bits[1].isdigit():
                    labels[Path(bits[0]).stem] = int(bits[1])
        elif low.endswith((".jpg", ".jpeg", ".png")):
            data = b"".join(chunks)
            stem = Path(name).stem
            try:
                with Image.open(io.BytesIO(data)) as im:
                    im = im.convert("RGB")
                    im.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
                    im.save(img_dir / f"{stem}.jpg", quality=95)
                saved.append(stem)
            except Exception as e:  # keep going; a bad file must not stop the import
                print("skip", name, type(e).__name__, flush=True)
            if len(saved) % 1000 == 0 and saved:
                print(len(saved), "images", flush=True)
        else:
            for _ in chunks:
                pass

    rows = [s for s in saved if s in labels]
    with open(out_dir / "labels.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["row", "id", "dr_category", "macular_edema", "image_quality", "file", "source"])
        w.writeheader()
        for i, s in enumerate(rows):
            w.writerow({"row": i, "id": f"ddr_{s}", "dr_category": NAMES[labels[s]], "macular_edema": "",
                        "image_quality": "", "file": f"{s}.jpg", "source": "OIA-DDR"})
    print(f"done: {len(rows)} labelled grading images ({len(saved) - len(rows)} without labels) -> {out_dir}")
    if not keep_parts:
        for p in parts:
            p.unlink()
        print("removed downloaded parts")


if __name__ == "__main__":
    main(sys.argv[1], "--keep-parts" in sys.argv)
