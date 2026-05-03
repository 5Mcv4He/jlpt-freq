#!/usr/bin/env python3
"""Conservative cleanup: only remove fallback sections when main sections exist."""
import os, json
from pathlib import Path

NORM_DIR = Path("/Volumes/SSD/work/jlpt_freq/normalized")
EXTRACTED_DIR = Path("/Volumes/SSD/work/jlpt_freq/extracted_text")


def clean_answers(answers: dict) -> dict:
    """If main sections exist, drop __flat__/__inline__ duplicates.
    If only fallback sections exist, keep everything."""
    main = {k for k in answers if not k.startswith('__')}
    fallback = {k for k in answers if k.startswith('__')}

    if not main:
        return answers  # fallback is all we have — keep it

    if not fallback:
        return answers  # nothing to clean

    # Main sections exist: drop fallback
    return {k: v for k, v in answers.items() if not k.startswith('__')}


def main():
    cleaned = 0
    removed = 0

    for root, dirs, files in os.walk(NORM_DIR):
        for fname in files:
            if not fname.endswith('.json') or fname.startswith('.'):
                continue
            path = os.path.join(root, fname)
            with open(path) as f:
                data = json.load(f)

            if 'answers' not in data:
                continue

            old_ans = data['answers']
            new_ans = clean_answers(old_ans)

            if set(old_ans.keys()) != set(new_ans.keys()):
                dropped = set(old_ans.keys()) - set(new_ans.keys())
                rel = os.path.relpath(path, NORM_DIR)
                print(f'{rel}: dropped {dropped}')
                removed += len(dropped)

            data['answers'] = new_ans
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            cleaned += 1

    print(f'\nRewrote {cleaned} files, dropped {removed} redundant sections')


def remove_temp_files():
    """Remove .DS_Store, cache files, __pycache__."""
    removals = []
    for root, dirs, files in os.walk(Path("/Volumes/SSD/work/jlpt_freq")):
        # Skip venv and source PDF dirs
        if 'venv' in root or '真题' in root:
            continue
        for fname in files:
            if fname.startswith('.') and fname != '.gitignore':
                path = os.path.join(root, fname)
                os.remove(path)
                removals.append(path)

    # Remove cache files
    for pattern in ['*.cache.json', '__pycache__']:
        for p in Path("/Volumes/SSD/work/jlpt_freq").glob(pattern):
            if p.is_dir():
                import shutil
                shutil.rmtree(p)
            else:
                p.unlink()
            removals.append(str(p))

    print(f'Removed {len(removals)} temp files')
    for r in removals:
        print(f'  {r}')


if __name__ == '__main__':
    main()
    print()
    remove_temp_files()
