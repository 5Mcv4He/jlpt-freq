#!/usr/bin/env python3
"""
JLPT exam text extraction pipeline.
Extracts text from N1-N5 PDF past papers into structured text files.
Text-based PDFs use direct extraction; scanned PDFs use Tesseract OCR (Japanese).

Supports two directory structures:
  - Google Drive: N1/2010.7/xxx.pdf
  - Chinese sources: N1真题/2010-2018年n1真题/xxx.pdf

Usage: python extract_text.py [--force] [--dry-run] [--level N1]
"""

import os
import re
import json
import hashlib
import argparse
from pathlib import Path
from datetime import datetime
from typing import Optional

import pymupdf
from PIL import Image
import pytesseract
import io

BASE_DIR = Path("/Volumes/SSD/work/jlpt_freq")
OUTPUT_DIR = BASE_DIR / "extracted_text"
MANIFEST_FILE = OUTPUT_DIR / "manifest.json"
CACHE_FILE = OUTPUT_DIR / ".cache.json"

SKIP_PATTERNS = [
    r"答题卡",
    r"新用户福利",
    r"关注公众号",
    r"关注微信",
    r"LUYỆN THI",
]

# ---- year/month parsing ----

def parse_year_month(s: str) -> Optional[tuple[int, int | None]]:
    s = s.replace(" ", "")

    # N2-2019-07, N3-2017-12
    m = re.search(r'[nN]\d-(\d{4})-(\d{1,2})\b', s)
    if m: return (int(m.group(1)), int(m.group(2)))

    # N2 12-2022, N3 12-2023
    m = re.search(r'[nN]\d\s*(\d{1,2})-(\d{4})\b', s)
    if m: return (int(m.group(2)), int(m.group(1)))

    # n1-2010.7, N3-2017.7
    m = re.search(r'[nN]\d[-]?(\d{4})\.(\d{1,2})\b', s)
    if m: return (int(m.group(1)), int(m.group(2)))

    # T12-2021 (Vietnamese)
    m = re.search(r'[Tt](\d{1,2})-(\d{4})\b', s)
    if m: return (int(m.group(2)), int(m.group(1)))

    # 2010年07月
    m = re.search(r'(\d{4})年(\d{1,2})月', s)
    if m: return (int(m.group(1)), int(m.group(2)))

    # 20年12月
    m = re.search(r'(?<!\d)(\d{2})年(\d{1,2})月', s)
    if m:
        yy = int(m.group(1))
        year = 2000 + yy if yy <= 50 else 1900 + yy
        return (year, int(m.group(2)))

    # 2010.7, 2009.07 (folder names)
    m = re.search(r'(?<!\d)(\d{4})\.(\d{1,2})(?!\d)', s)
    if m: return (int(m.group(1)), int(m.group(2)))

    # 2010年 (year only)
    m = re.search(r'(?<!\d)(\d{4})年(?!\d*月)', s)
    if m: return (int(m.group(1)), None)

    # Pure year: 1992, ..., 2021
    m = re.search(r'^(?:.*[/\\])?(\d{4})$', s)
    if m:
        y = int(m.group(1))
        if 1990 <= y <= 2030: return (y, None)

    # 2010-2011年, 2010-11
    m = re.search(r'(\d{4})-(\d{2,4})[年]?', s)
    if m: return (int(m.group(1)), None)

    # 2010-12, 2010-07
    m = re.search(r'(?<!\d)(\d{4})-(\d{2})(?!\d)', s)
    if m: return (int(m.group(1)), int(m.group(2)))

    # N5-2018年
    m = re.search(r'[nN]\d[-]?(\d{4})[年]?', s)
    if m: return (int(m.group(1)), None)

    return None


def determine_level(filepath: str) -> Optional[str]:
    for lv in ["N1", "N2", "N3", "N4", "N5"]:
        if filepath.startswith(f"{lv}") or f"/{lv}" in filepath:
            return lv
    return None


def should_skip(filename: str) -> bool:
    for pat in SKIP_PATTERNS:
        if re.search(pat, filename):
            return True
    return False


# ---- Japanese text validation ----

def japanese_text_ratio(text: str) -> float:
    if not text: return 0.0
    text = text[:3000]
    valid = 0
    for ch in text:
        cp = ord(ch)
        if (0x3040 <= cp <= 0x30FF or    # kana
            0x4E00 <= cp <= 0x9FFF or    # kanji
            0x3000 <= cp <= 0x303F or    # CJK punctuation
            0xFF01 <= cp <= 0xFF60 or    # fullwidth
            0x20   <= cp <= 0x7E   or    # ASCII
            ch in "\n\r\t"):
            valid += 1
    return valid / len(text)


def has_kana(text: str) -> bool:
    for ch in text[:3000]:
        if 0x3040 <= ord(ch) <= 0x30FF:
            return True
    return False


def is_valid_japanese(text: str) -> bool:
    text = text.strip()
    if len(text) < 20: return False
    return japanese_text_ratio(text) >= 0.70 and has_kana(text)


# ---- PDF text extraction ----

def extract_text_pymupdf(pdf_path: str) -> tuple[str, str]:
    doc = pymupdf.open(pdf_path)
    texts = []
    for page in doc:
        t = page.get_text()
        if t.strip():
            texts.append(t.strip())
    doc.close()
    return ("\n\n".join(texts), "text")


def extract_text_ocr(pdf_path: str, silent: bool = False) -> tuple[str, str]:
    doc = pymupdf.open(pdf_path)
    texts = []
    total = len(doc)
    for i, page in enumerate(doc):
        pix = page.get_pixmap(dpi=300)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        if img.mode != "L":
            img = img.convert("L")
        t = pytesseract.image_to_string(img, lang="jpn", config="--psm 6")
        if t.strip():
            texts.append(t.strip())
        if not silent and total > 20 and (i + 1) % 10 == 0:
            print(f"    OCR {i+1}/{total}", flush=True)
    doc.close()
    return ("\n\n".join(texts), "ocr")


def extract_text(pdf_path: str, force_ocr: bool = False) -> tuple[str, str]:
    if force_ocr:
        return extract_text_ocr(pdf_path)

    doc = pymupdf.open(pdf_path)
    total_pages = len(doc)

    # Sample pages spread across the document, skipping first page
    # (which is often a cover/promo with no kana)
    sample_positions = [1]  # page 2 (0-indexed)
    if total_pages > 3:
        sample_positions.append(total_pages // 3)
    if total_pages > 6:
        sample_positions.append(total_pages // 2)
    if total_pages > 10:
        sample_positions.append(2 * total_pages // 3)
    if total_pages > 20:
        sample_positions.append(total_pages - 1)

    found_valid = False
    sample_text = ""

    for i in sample_positions:
        if i >= total_pages:
            continue
        page_text = doc[i].get_text().strip()
        sample_text += page_text + "\n"
        if len(page_text) >= 30 and is_valid_japanese(page_text):
            found_valid = True
            break

    doc.close()

    if found_valid:
        return extract_text_pymupdf(pdf_path)

    if len(sample_text.strip()) >= 50:
        ratio = japanese_text_ratio(sample_text)
        print(f"    [bad encoding ratio={ratio:.0%}, falling back to OCR]", flush=True)

    return extract_text_ocr(pdf_path)


# ---- text cleaning ----

WATERMARK_KW = [
    "本资源仅供学习交流",
    "严禁用于商业用途",
    "请于24小时内删除",
    "微信公众号",
    "微信搜索",
    "扫码关注",
    "关注公众号",
    "www.cdteikyo.com",
    "QQ:",
    "手可摘星辰",
    "日语全攻略",
    "小程序",
]


def clean_text(text: str, method: str) -> str:
    lines = text.split("\n")
    cleaned = []
    for line in lines:
        line = line.strip()
        if not line:
            cleaned.append("")
            continue
        if any(kw in line for kw in WATERMARK_KW):
            continue
        if method == "ocr":
            if len(line) <= 2 and not re.search(r'[぀-ゟ゠-ヿ一-鿿]', line):
                continue
        cleaned.append(line)
    while cleaned and not cleaned[0]:
        cleaned.pop(0)
    while cleaned and not cleaned[-1]:
        cleaned.pop()
    return "\n".join(cleaned)


# ---- cache & output ----

def load_json(path: Path):
    if path.exists():
        with open(path) as f:
            return json.load(f)
    return {} if ".cache" in path.name else []


def save_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def file_hash(pdf_path: str) -> str:
    h = hashlib.md5()
    with open(pdf_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def get_output_path(level: str, year: int, month: int | None, filename: str) -> Path:
    ym = f"{year}.{month:02d}" if month else str(year)
    stem = Path(filename).stem
    return OUTPUT_DIR / level / str(year) / f"{ym}_{stem}.txt"


# ---- main ----

def process_all(force: bool = False, dry_run: bool = False, target_level: str = None):
    cache = load_json(CACHE_FILE)
    manifest = load_json(MANIFEST_FILE)

    pdf_files = []
    for root, dirs, files in os.walk(BASE_DIR):
        if any(skip in root for skip in ["extracted_text", "venv", "__pycache__"]):
            continue
        for f in files:
            if f.endswith(".pdf") and not f.startswith("."):
                full = os.path.join(root, f)
                rel = os.path.relpath(full, BASE_DIR)
                pdf_files.append((full, rel, f))

    if target_level:
        pdf_files = [(p, r, f) for p, r, f in pdf_files
                     if determine_level(r) == target_level]

    pdf_files.sort(key=lambda x: (determine_level(x[1]) or "", x[2]))

    total = len(pdf_files)
    processed = 0
    skipped = 0
    errors = 0

    print(f"Found {total} PDFs", flush=True)
    if target_level:
        print(f"Level filter: {target_level}", flush=True)
    print(f"Output: {OUTPUT_DIR}", flush=True)
    print(flush=True)

    for full_path, rel_path, filename in pdf_files:
        level = determine_level(rel_path)
        if not level:
            skipped += 1; continue

        if should_skip(filename):
            skipped += 1; continue

        parent = os.path.basename(os.path.dirname(full_path))
        grandparent = os.path.basename(os.path.dirname(os.path.dirname(full_path)))
        ym = parse_year_month(filename)
        if not ym:
            ym = parse_year_month(parent)
        if not ym:
            ym = parse_year_month(grandparent)

        if not ym:
            skipped += 1; continue

        year, month = ym
        out_path = get_output_path(level, year, month, filename)
        out_rel = str(out_path.relative_to(BASE_DIR))

        fhash = file_hash(full_path)
        cache_key = f"{level}/{year}/{filename}"
        if not force and cache.get(cache_key) == fhash:
            skipped += 1; continue

        remaining = total - skipped
        print(f"[{processed+1}/{remaining}] {level} {year}.{month or '??'} <- {filename}", flush=True)
        if len(filename) > 60:
            print(f"  (from: {parent})", flush=True)

        if dry_run:
            processed += 1; continue

        try:
            text, method = extract_text(full_path)
            text = clean_text(text, method)

            if not text.strip():
                print(f"  [empty]", flush=True)
                skipped += 1; continue

            out_path.parent.mkdir(parents=True, exist_ok=True)
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(text)

            cache[cache_key] = fhash
            manifest.append({
                "level": level,
                "year": year,
                "month": month,
                "source_file": rel_path,
                "output_file": out_rel,
                "method": method,
                "char_count": len(text),
                "extracted_at": datetime.now().isoformat(),
            })

            processed += 1
            print(f"  ok {len(text):,} chars ({method})", flush=True)

        except Exception as e:
            print(f"  ERROR: {e}", flush=True)
            errors += 1; continue

        if processed % 10 == 0:
            save_json(CACHE_FILE, cache)
            save_json(MANIFEST_FILE, manifest)

    save_json(CACHE_FILE, cache)
    save_json(MANIFEST_FILE, manifest)

    print()
    print("=" * 60)
    print(f"Done: {processed} processed, {skipped} skipped, {errors} errors")
    print(f"Manifest: {MANIFEST_FILE}")

    for lv in ["N1", "N2", "N3", "N4", "N5"]:
        items = [e for e in manifest if e["level"] == lv]
        if items:
            t = sum(1 for e in items if e["method"] == "text")
            o = sum(1 for e in items if e["method"] == "ocr")
            c = sum(e["char_count"] for e in items)
            print(f"  {lv}: {len(items)} files, text={t}, ocr={o}, total={c:,} chars")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="JLPT exam text extraction")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--level", choices=["N1", "N2", "N3", "N4", "N5"])
    args = parser.parse_args()

    process_all(force=args.force, dry_run=args.dry_run, target_level=args.level)
