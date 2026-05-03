#!/usr/bin/env python3
"""
JLPT exam text normalization pipeline.
Groups extracted text files by exam session, classifies content type,
detects sections, extracts answer keys, and outputs structured JSON.

Usage:
  python normalize.py                  # Process all levels
  python normalize.py --level N1       # Only N1
  python normalize.py --dry-run        # Show grouping without processing
"""

import re
import json
import argparse
from pathlib import Path
from collections import defaultdict, OrderedDict
from typing import Optional

BASE_DIR = Path("/Volumes/SSD/work/jlpt_freq")
TEXT_DIR = BASE_DIR / "extracted_text"
MANIFEST_FILE = TEXT_DIR / "manifest.json"
OUTPUT_DIR = BASE_DIR / "normalized"
CACHE_FILE = OUTPUT_DIR / ".normalize_cache.json"

# ── Section definitions ───────────────────────────────────────────

QUESTION_SECTIONS = [
    (r'言語知識\s*[（(]\s*文字\s*[・·]\s*語[彙汇]\s*[）)]', '言語知識（文字・語彙）'),
    (r'文字\s*[・·]\s*語[彙汇]', '文字・語彙'),
    (r'言語知識\s*[（(]\s*文法\s*[）)]', '言語知識（文法）'),
    (r'文法', '文法'),
    (r'読解', '読解'),
    (r'聴解\s*(?:問題|原文)', '聴解'),
    (r'聴解(?!\s*問題|\s*原文)', '聴解'),
]

ANSWER_MARKERS = [
    r'答案',
    r'正解[一覧表]?',
    r'解答\s*(?:用紙|番号)?',
    r'参考答案',
    r'[Ss]olution',
]


def find_sections_in_text(text: str, patterns: list[tuple[str, str]]) -> list[tuple[str, int, str]]:
    """Find section boundaries in text. Returns [(section_name, char_pos, matched_text)]."""
    found = []
    for pattern, name in patterns:
        for m in re.finditer(pattern, text, re.IGNORECASE):
            found.append((name, m.start(), m.group()))
    found.sort(key=lambda x: x[1])
    deduped = []
    for name, pos, matched in found:
        if deduped and deduped[-1][0] == name and pos - deduped[-1][1] < 150:
            continue
        deduped.append((name, pos, matched))
    return deduped


def split_by_sections(text: str, sections: list[tuple[str, int, str]]) -> OrderedDict:
    """Split text into named sections based on detected markers."""
    result = OrderedDict()
    for i, (name, pos, _matched) in enumerate(sections):
        next_pos = sections[i + 1][1] if i + 1 < len(sections) else len(text)
        chunk = text[pos:next_pos].strip()
        if len(chunk) > 10:
            chunk = re.sub(r'^.+\n?', '', chunk, count=1).strip()
            result[name] = chunk
    return result


def split_at_answer_marker(text: str) -> tuple[str, str]:
    """Split text into (questions_part, answers_part) at the 答案/正解 marker."""
    positions = []
    for pat in ANSWER_MARKERS:
        for m in re.finditer(pat, text, re.IGNORECASE):
            positions.append((m.start(), m.group()))

    if not positions:
        return text, ''

    positions.sort(key=lambda x: x[0])

    for pos, _matched in positions:
        if pos < len(text) * 0.15:
            after = text[pos:pos + 500]
            if not re.search(r'(?:問題\d|問\d)', after):
                continue
        return text[:pos], text[pos:]

    return text, ''


# ── Answer key extraction ─────────────────────────────────────────

def extract_answer_block(text: str) -> OrderedDict:
    """Extract answer keys from an answers-part text block."""
    if not text.strip():
        return OrderedDict()

    section_patterns = [
        (r'言語知識\s*[（(]\s*文字\s*[・·]\s*語[彙汇]\s*[）)]', '言語知識（文字・語彙）'),
        (r'文字\s*[・·]\s*語[彙汇]', '文字・語彙'),
        (r'言語知識\s*[（(]\s*文法\s*[）)]', '言語知識（文法）'),
        (r'文法', '文法'),
        (r'読解', '読解'),
        (r'聴解', '聴解'),
    ]

    secs = find_sections_in_text(text, section_patterns)

    if not secs:
        answers = extract_problems_from_text(text)
        if answers:
            return OrderedDict([('__flat__', answers)])
        return OrderedDict()

    result = OrderedDict()
    for i, (sec_name, pos, _matched) in enumerate(secs):
        next_pos = secs[i + 1][1] if i + 1 < len(secs) else len(text)
        chunk = text[pos:next_pos]
        answers = extract_problems_from_text(chunk)
        if answers:
            result[sec_name] = answers

    return result


def extract_problems_from_text(text: str) -> OrderedDict:
    """Extract per-problem-number answer digits from an answer-key block.

    Handles two physical layouts:
      A) Two rows per problem: question numbers row then answers row
      B) One digit per line (common in Google-Drive PDFs)

    Uses consecutive-ascending prefix detection to separate question
    numbers from answer digits regardless of layout.
    """
    result = OrderedDict()

    prob_markers = list(re.finditer(r'問題\s*(\d+)', text))
    if not prob_markers:
        q_markers = re.findall(r'問\s*(\d+)\s*[・·.]\s*([1-4])', text)
        if q_markers:
            qa = OrderedDict()
            for qnum, ans in q_markers:
                qa[int(qnum)] = int(ans)
            result['問別'] = qa
        return result

    for i, m in enumerate(prob_markers):
        prob_num = int(m.group(1))
        start = m.end()
        next_pos = prob_markers[i + 1].start() if i + 1 < len(prob_markers) else min(len(text), start + 1000)
        chunk = text[start:next_pos]

        all_nums = []
        for line in chunk.split('\n'):
            stripped = line.strip()
            if not stripped:
                continue
            if re.search(r'[぀-ヿ一-鿿]', stripped):
                continue
            nums = [int(x) for x in re.findall(r'\b(\d+)\b', stripped)]
            all_nums.extend(nums)

        if not all_nums:
            continue

        # Longest consecutive-ascending prefix (step = +1)
        asc_end = 0
        prev = all_nums[0] - 1
        for idx, d in enumerate(all_nums):
            if d == prev + 1:
                asc_end = idx + 1
                prev = d
            else:
                break

        ascending_prefix = all_nums[:asc_end]
        rest = all_nums[asc_end:]

        has_high = any(n > 4 for n in ascending_prefix)
        is_substantial = asc_end >= len(all_nums) * 0.4 and bool(rest)

        if has_high or is_substantial:
            answer_nums = [d for d in rest if 1 <= d <= 4]
        else:
            answer_nums = [d for d in all_nums if 1 <= d <= 4]

        # Sanity: no JLPT problem has >20 answers
        # Filter noise: repeating [1,2,3,4] patterns are question-number rows,
        # not real answers.  Also reject answer lists > 20 (JLPT max is ~13).
        if answer_nums and len(answer_nums) <= 20:
            if _looks_like_question_numbers(answer_nums):
                continue
            result[prob_num] = answer_nums

    return result


def _looks_like_question_numbers(digits: list[int]) -> bool:
    """Return True if digits look like question-number rows, not real answers.

    Real JLPT answers are 1-4 in random-looking order.
    Question-number rows are ascending sequences like [1,2,3,4,5,6]
    or repeating [1,2,3,4] patterns concatenated."""
    if len(digits) < 4:
        return False
    # Pure consecutive ascending (1,2,3,4,5,6) — definitely question numbers
    if digits == list(range(digits[0], digits[0] + len(digits))):
        return True
    # Repeating [1,2,3,4] pattern — question numbers from multi-row layout
    if len(digits) % 4 == 0:
        chunks = [digits[i:i+4] for i in range(0, len(digits), 4)]
        if all(chunk == [1, 2, 3, 4] for chunk in chunks):
            return True
    return False


def extract_inline_answers(text: str) -> OrderedDict:
    """Fallback: extract inline answers like '(50) 正解 : 1' from explanation text."""
    inline = re.findall(r'[（(]\s*(\d+)\s*[）)]\s*正解\s*[：:]\s*([1-4])', text)
    if not inline:
        raw = re.findall(r'正解\s*[：:]\s*([1-4])', text)
        if raw:
            return OrderedDict([('__inline__', {0: [int(a) for a in raw]})])
        return OrderedDict()

    prob_sections = list(re.finditer(r'問題\s*(\d+)', text))

    if not prob_sections:
        answers = [int(a) for _, a in inline]
        return OrderedDict([('__inline__', {0: answers})])

    section_map = OrderedDict()
    for qnum_str, ans in inline:
        qnum = int(qnum_str)
        assigned = None
        for i, pm in enumerate(prob_sections):
            prob_num = int(pm.group(1))
            prob_start = pm.start()
            prob_end = prob_sections[i + 1].start() if i + 1 < len(prob_sections) else len(text)

            ans_pos = text.find(f'({qnum_str})', pm.start())
            if ans_pos == -1:
                ans_pos = text.find(f'（{qnum_str}）', pm.start())
            if ans_pos == -1:
                continue
            if prob_start <= ans_pos < prob_end:
                assigned = prob_num
                break
        if assigned is None:
            assigned = 0
        section_map.setdefault(assigned, []).append(int(ans))

    result = OrderedDict()
    for prob_num, answers in section_map.items():
        result[prob_num] = answers
    return OrderedDict([('__inline__', result)])


# ── Listening script detection ────────────────────────────────────

def has_dialogue(text: str, min_exchanges: int = 3) -> bool:
    """Check if text contains dialogue patterns (speaker markers)."""
    speakers = re.findall(
        r'(?:[男女子娘親父母兄弟姉妹先生生徒]+\d*|アナウンサー|司会|店員|社員|学生|先生|[MF]\d?)'
        r'\s*[：:]\s*\S',
        text[:5000]
    )
    return len(speakers) >= min_exchanges


# ── File classification ───────────────────────────────────────────

def classify_file(filename: str) -> list[str]:
    """Classify what a file contains by filename patterns."""
    labels = []

    has_answer = any(kw in filename for kw in ['答案', '解答', '正解', 'Answer', 'answer'])
    has_listening = any(kw in filename for kw in ['听力原文', '聴解原文', '听力文本', '听力材料', 'Script'])
    has_analysis = any(kw in filename for kw in ['解析', '详解', '解説', '讲解', '解析&'])
    has_exam = any(kw in filename for kw in ['真题', '問題', '试题', '试卷'])

    if '听力解析' in filename:
        has_listening = True
        has_analysis = True

    if has_analysis:
        labels.append('analysis')
    if has_answer:
        labels.append('answers')
    if has_listening:
        labels.append('listening')
    if has_exam or not labels:
        labels.append('exam')

    return labels


# ── Main processing ───────────────────────────────────────────────

def group_by_session(manifest: list[dict]) -> dict:
    """Group manifest entries by (level, year, month)."""
    sessions = defaultdict(list)
    for entry in manifest:
        key = (entry['level'], entry['year'], entry.get('month'))
        sessions[key].append(entry)
    return dict(sessions)


def process_session(level: str, year: int, month: Optional[int],
                    entries: list[dict]) -> dict:
    """Process one exam session: read, classify, split, extract."""

    files_info = []
    exam_sections = OrderedDict()
    answer_sections = OrderedDict()
    listening_script_text = ''
    explanation_text = ''

    for entry in entries:
        filepath = BASE_DIR / entry['output_file']
        if not filepath.exists():
            continue

        with open(filepath, encoding='utf-8') as f:
            text = f.read()

        if not text.strip():
            continue

        source = entry['source_file']
        labels = classify_file(source)

        questions_part, answers_part = split_at_answer_marker(text)

        q_sections = find_sections_in_text(questions_part, QUESTION_SECTIONS)
        q_split = split_by_sections(questions_part, q_sections)

        a_sections = find_sections_in_text(answers_part, QUESTION_SECTIONS)
        a_split = split_by_sections(answers_part, a_sections)

        if not q_split and 'exam' in labels:
            q_split['全文'] = questions_part.strip()

        for sec_name, content in q_split.items():
            if sec_name not in exam_sections or len(content) > len(exam_sections[sec_name]):
                exam_sections[sec_name] = content

        # Extract answer keys
        answer_data = extract_answer_block(answers_part)
        if answer_data:
            for sec_name, problems in answer_data.items():
                if sec_name not in answer_sections or len(problems) > len(answer_sections[sec_name]):
                    answer_sections[sec_name] = problems

        # Fallback: if answer extraction found nothing but file claims answers
        if not answer_sections and 'answers' in labels:
            direct = extract_problems_from_text(answers_part)
            if not direct:
                direct = extract_problems_from_text(text)
            if not direct:
                direct = extract_inline_answers(answers_part)
                if not direct:
                    direct = extract_inline_answers(text)
            if direct:
                # extract_problems_from_text returns {prob_num: [answers]}
                # extract_inline_answers returns {'__inline__': {prob_num: [answers]}}
                # Normalise: wrap flat problem dicts under a section key
                if '__inline__' in direct or '__flat__' in direct:
                    answer_sections.update(direct)
                else:
                    answer_sections['__flat__'] = direct

        if 'listening' in labels:
            for sec_name, content in q_split.items():
                if sec_name == '聴解' and has_dialogue(content):
                    if len(content) > len(listening_script_text):
                        listening_script_text = content
            if not listening_script_text and has_dialogue(text):
                listening_script_text = text

        if 'analysis' in labels:
            analysis_content = answers_part if answers_part else questions_part
            if len(analysis_content) > len(explanation_text):
                explanation_text = analysis_content

        files_info.append({
            'source': source,
            'method': entry['method'],
            'char_count': len(text),
            'labels': labels,
            'sections_found': list(q_split.keys()),
            'has_answers': bool(answer_sections) or bool(answers_part.strip()),
        })

    # Build clean answer structure
    clean_answers = OrderedDict()
    for sec_name, problems in answer_sections.items():
        if not hasattr(problems, 'items'):
            # Flat list — wrap as a single unnamed problem
            clean_answers[str(sec_name)] = {'__values__': problems}
        else:
            clean_answers[str(sec_name)] = {}
            for prob_num, digits in problems.items():
                clean_answers[str(sec_name)][str(prob_num)] = digits

    return {
        'level': level,
        'year': year,
        'month': month,
        'files': files_info,
        'exam_sections': {k: v for k, v in exam_sections.items()},
        'answers': {k: v for k, v in clean_answers.items()},
        'listening_script': listening_script_text,
        'explanations': explanation_text,
    }


def run(dry_run: bool = False, target_level: str = None):
    """Main entry point."""
    if not MANIFEST_FILE.exists():
        print("Manifest not found. Run extract_text.py first.")
        return

    with open(MANIFEST_FILE) as f:
        manifest = json.load(f)

    sessions = group_by_session(manifest)

    if target_level:
        sessions = {k: v for k, v in sessions.items() if k[0] == target_level}

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    total = len(sessions)
    processed = 0
    errors = 0

    print(f"Exam sessions: {total}")
    if target_level:
        print(f"Level filter: {target_level}")
    print(f"Output: {OUTPUT_DIR}")
    print()

    type_stats = defaultdict(lambda: defaultdict(int))

    sort_key = lambda x: (x[0][0], x[0][1], x[0][2] or 0)
    for (level, year, month), entries in sorted(sessions.items(), key=sort_key):
        ym_str = f"{year}.{month:02d}" if month else str(year)
        session_id = f"{level}/{ym_str}"

        print(f"[{processed+1}/{total}] {session_id} ({len(entries)} files)", flush=True)

        if dry_run:
            for e in entries:
                labels = classify_file(e['source_file'])
                print(f"  {e['source_file']}")
                print(f"    -> {', '.join(labels)}")
            processed += 1
            continue

        try:
            result = process_session(level, year, month, entries)

            out_path = OUTPUT_DIR / level / str(year) / f"{ym_str}.json"
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with open(out_path, 'w', encoding='utf-8') as f:
                json.dump(result, f, ensure_ascii=False, indent=2)

            for fi in result['files']:
                for label in fi['labels']:
                    type_stats[level][label] += 1

            exam_secs = list(result['exam_sections'].keys())
            ans_secs = list(result['answers'].keys())
            num_ans = sum(len(v) for v in result['answers'].values()) if result['answers'] else 0
            has_listening = '✓' if result.get('listening_script') else '✗'
            print(f"  exam: {exam_secs}, answers: {ans_secs} ({num_ans} groups), listening: {has_listening}")
            processed += 1

        except Exception as e:
            print(f"  ERROR: {e}")
            import traceback
            traceback.print_exc()
            errors += 1
            continue

    print()
    print("=" * 60)
    print(f"Done: {processed} processed, {errors} errors")
    print()
    for lv in ["N1", "N2", "N3", "N4", "N5"]:
        stats = type_stats.get(lv, {})
        if stats:
            parts = [f"{k}={v}" for k, v in sorted(stats.items())]
            print(f"  {lv}: {sum(stats.values())} files ({', '.join(parts)})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="JLPT exam text normalization")
    parser.add_argument("--level", choices=["N1", "N2", "N3", "N4", "N5"],
                        help="Only process specified level")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show grouping without processing")
    args = parser.parse_args()

    run(dry_run=args.dry_run, target_level=args.level)
