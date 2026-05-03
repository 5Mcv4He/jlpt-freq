#!/usr/bin/env python3
"""
Quick inspector for the JLPT normalized dataset.
Usage:
  python release/quick_look.py                    # overview of all levels
  python release/quick_look.py --level N1         # N1 detail
  python release/quick_look.py --session N1/2021.12  # single exam
  python release/quick_look.py --export N1/2021.12   # export exam as text
"""

import json
import os
import sys
from pathlib import Path

NORM_DIR = Path(__file__).parent.parent / "normalized"


def overview():
    """Print level-by-level overview."""
    from collections import defaultdict
    stats = defaultdict(lambda: {'sessions': 0, 'ans': 0, 'listen': 0, 'expl': 0})

    for root, dirs, files in os.walk(NORM_DIR):
        for f in files:
            if not f.endswith('.json') or f.startswith('.'):
                continue
            path = os.path.join(root, f)
            with open(path) as fp:
                data = json.load(fp)
            if 'level' not in data:
                continue
            lv = data['level']
            stats[lv]['sessions'] += 1
            if data['answers']:
                n = sum(len(v) for v in data['answers'].values())
                stats[lv]['ans'] += n
            if data['listening_script']:
                stats[lv]['listen'] += 1
            if data['explanations']:
                stats[lv]['expl'] += 1

    print(f"{'Level':<6} {'Sessions':>8} {'AnsGroups':>10} {'ListenSrc':>10} {'Expl':>6}")
    print("-" * 45)
    total_ans = 0
    for lv in ['N1', 'N2', 'N3', 'N4', 'N5']:
        s = stats[lv]
        total_ans += s['ans']
        print(f"{lv:<6} {s['sessions']:>8} {s['ans']:>10} {s['listen']:>10} {s['expl']:>6}")
    print("-" * 45)
    print(f"Total answer groups: {total_ans}")


def level_detail(level: str):
    """Print year-by-year detail for a level."""
    level_dir = NORM_DIR / level
    if not level_dir.exists():
        print(f"No data for {level}")
        return

    sessions = []
    for root, dirs, files in os.walk(level_dir):
        for f in sorted(files):
            if not f.endswith('.json'):
                continue
            path = os.path.join(root, f)
            with open(path) as fp:
                data = json.load(fp)
            ym = data['year']
            if data['month']:
                ym = f"{data['year']}.{data['month']:02d}"
            ans_groups = sum(len(v) for v in data['answers'].values()) if data['answers'] else 0
            flags = ''
            if data['listening_script']:
                flags += 'L'
            if data['explanations']:
                flags += 'E'
            sessions.append((ym, len(data['files']), ans_groups, flags,
                           ','.join(data['exam_sections'].keys())))

    print(f"\n{level} — {len(sessions)} sessions\n")
    print(f"{'Date':<10} {'Files':>5} {'Ans':>5} {'Flags':<5} {'Exam sections'}")
    print("-" * 70)
    for ym, nf, ag, fl, es in sessions:
        print(f"{ym:<10} {nf:>5} {ag:>5} {fl:<5} {es[:50]}")


def session_detail(session_id: str):
    """Print full detail of one exam session."""
    parts = session_id.split('/')
    if len(parts) != 2:
        print("Usage: --session N1/2021.12")
        return

    level, ym = parts
    year = ym.split('.')[0]
    path = NORM_DIR / level / year / f"{ym}.json"
    if not path.exists():
        print(f"Not found: {path}")
        return

    with open(path) as f:
        data = json.load(f)

    print(f"\n{'='*60}")
    print(f"  {data['level']} {data['year']}.{data['month']:02d}" if data['month'] else f"  {data['level']} {data['year']}")
    print(f"{'='*60}")

    print(f"\nSource files ({len(data['files'])}):")
    for fi in data['files']:
        print(f"  [{fi['method']}] {fi['source']}")
        print(f"    labels: {fi['labels']}, chars: {fi['char_count']:,}")

    print(f"\nExam sections ({len(data['exam_sections'])}):")
    for sec, text in data['exam_sections'].items():
        print(f"  {sec}: {len(text):,} chars")

    print(f"\nAnswers ({sum(len(v) for v in data['answers'].values())} problem groups):")
    for sec, probs in data['answers'].items():
        print(f"  {sec}:")
        for pnum, digits in probs.items():
            print(f"    問題{pnum}: {digits}")

    if data['listening_script']:
        print(f"\nListening script: {len(data['listening_script']):,} chars")
    if data['explanations']:
        print(f"\nExplanations: {len(data['explanations']):,} chars")


def export_text(session_id: str):
    """Export a session as readable text file."""
    parts = session_id.split('/')
    if len(parts) != 2:
        print("Usage: --export N1/2021.12")
        return

    level, ym = parts
    year = ym.split('.')[0]
    path = NORM_DIR / level / year / f"{ym}.json"
    if not path.exists():
        print(f"Not found: {path}")
        return

    with open(path) as f:
        data = json.load(f)

    out_path = Path(f"{session_id.replace('/', '_')}.txt")
    lines = []
    lines.append(f"{'='*60}")
    lines.append(f"  JLPT {data['level']} — {data['year']}.{data['month']:02d}" if data['month'] else f"  JLPT {data['level']} — {data['year']}")
    lines.append(f"{'='*60}\n")

    for sec, text in data['exam_sections'].items():
        lines.append(f"{'─'*40}")
        lines.append(f"  【{sec}】")
        lines.append(f"{'─'*40}")
        lines.append(text)
        lines.append("")

    if data['answers']:
        lines.append(f"{'─'*40}")
        lines.append(f"  【答案】")
        lines.append(f"{'─'*40}")
        for sec, probs in data['answers'].items():
            lines.append(f"\n  {sec}:")
            for pnum, digits in probs.items():
                lines.append(f"    問題{pnum}: {digits}")

    if data['listening_script']:
        lines.append(f"\n{'─'*40}")
        lines.append(f"  【聴解原文】")
        lines.append(f"{'─'*40}")
        lines.append(data['listening_script'])

    with open(out_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))

    print(f"Exported: {out_path}")


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="JLPT dataset quick inspector")
    p.add_argument("--level", choices=["N1","N2","N3","N4","N5"], help="Level detail")
    p.add_argument("--session", help="Session detail, e.g. N1/2021.12")
    p.add_argument("--export", help="Export session as text, e.g. N1/2021.12")
    args = p.parse_args()

    if args.export:
        export_text(args.export)
    elif args.session:
        session_detail(args.session)
    elif args.level:
        level_detail(args.level)
    else:
        overview()
