#!/usr/bin/env python3
"""
JLPT 词频分析工具
基于提取的文本，进行分词和词频统计。

用法:
  python analyze_freq.py                    # 分析所有等级
  python analyze_freq.py --level N1         # 仅分析 N1
  python analyze_freq.py --level N1 --top 100  # N1 前100词
"""

import os
import re
import json
import argparse
from pathlib import Path
from collections import Counter, defaultdict

BASE_DIR = Path("/Volumes/SSD/work/jlpt_freq")
TEXT_DIR = BASE_DIR / "extracted_text"
OUTPUT_DIR = BASE_DIR / "frequency"
MANIFEST_FILE = TEXT_DIR / "manifest.json"


def load_manifest():
    """加载提取清单"""
    if MANIFEST_FILE.exists():
        with open(MANIFEST_FILE) as f:
            return json.load(f)
    return []


def japanese_word_tokenize(text: str) -> list[str]:
    """
    简易日语分词。
    按字符类型边界切分：汉字序列、假名序列、数字、标点分别成词。
    这不是完美的形态素分析，但对于 JLPT 词频统计已足够实用。
    """
    # 预处理：统一标点、去多余空白
    text = text.strip()

    tokens = []
    current = ""
    prev_type = None

    for ch in text:
        # 判断字符类型
        if '一' <= ch <= '鿿' or '㐀' <= ch <= '䶿':
            ctype = "kanji"
        elif '぀' <= ch <= 'ゟ':
            ctype = "hiragana"
        elif '゠' <= ch <= 'ヿ':
            ctype = "katakana"
        elif ch.isdigit():
            ctype = "digit"
        elif ch.isalpha():
            ctype = "alpha"
        elif ch.isspace():
            ctype = "space"
        else:
            ctype = "punct"

        if ctype == "space":
            if current:
                tokens.append(current)
                current = ""
            prev_type = None
            continue

        if ctype == "punct":
            if current:
                tokens.append(current)
                current = ""
            prev_type = None
            continue

        # 同类型累积
        if ctype == prev_type:
            current += ch
        else:
            if current:
                tokens.append(current)
            current = ch
            prev_type = ctype

    if current:
        tokens.append(current)

    # 过滤：去掉纯数字、单字符标点、过短无意义token
    tokens = [t for t in tokens if len(t) >= 1 and not t.isdigit()]
    # 对于纯假名，至少2个假名才算词（排除助词噪音，但保留は、が等高频助词）
    # 实际上单假名也可能是助词，先保留

    return tokens


def analyze_level(level: str, top_n: int = None):
    """分析单个等级的词频"""
    manifest = load_manifest()
    entries = [e for e in manifest if e["level"] == level]

    if not entries:
        print(f"{level}: 无数据")
        return None, None

    all_tokens = []
    yearly_stats = defaultdict(Counter)

    for entry in entries:
        out_file = BASE_DIR / entry["output_file"]
        if not out_file.exists():
            continue

        with open(out_file, encoding="utf-8") as f:
            text = f.read()

        tokens = japanese_word_tokenize(text)
        all_tokens.extend(tokens)

        year = entry["year"]
        yearly_stats[year].update(tokens)

    total_counter = Counter(all_tokens)
    return total_counter, yearly_stats


def run(level: str = None, top_n: int = 50, output_json: bool = False):
    """运行词频分析"""
    levels = [level] if level else ["N1", "N2", "N3", "N4", "N5"]

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    for lv in levels:
        print(f"\n{'='*60}")
        print(f"  {lv} 词频分析")
        print(f"{'='*60}")

        total, yearly = analyze_level(lv, top_n)

        if total is None:
            continue

        print(f"总词数 (token): {len(total):,}")
        print(f"独立词数: {len(total):,}")
        print(f"跨年份: {len(yearly)} 年")

        if top_n:
            print(f"\n--- 前 {top_n} 词 ---")
            for i, (word, count) in enumerate(total.most_common(top_n), 1):
                # 计算出现在多少年份中
                year_coverage = sum(1 for yc in yearly.values() if word in yc)
                print(f"  {i:3d}. {word:<12s} {count:>6d}  ({year_coverage}年)")

        # 按年份的输出
        if yearly:
            print(f"\n--- 各年份文件数 ---")
            for year in sorted(yearly.keys()):
                token_count = sum(yearly[year].values())
                print(f"  {year}: {token_count:,} tokens")

        # 保存 JSON
        if output_json:
            output = {
                "level": lv,
                "total_tokens": len(total),
                "unique_tokens": len(total),
                "top_words": total.most_common(top_n or 500),
                "yearly": {
                    str(y): dict(yearly[y].most_common(200))
                    for y in sorted(yearly.keys())
                }
            }
            out_path = OUTPUT_DIR / f"{lv}_frequency.json"
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(output, f, ensure_ascii=False, indent=2)
            print(f"\nJSON 已保存: {out_path}")

    print(f"\n输出目录: {OUTPUT_DIR}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="JLPT 词频分析")
    parser.add_argument("--level", choices=["N1", "N2", "N3", "N4", "N5"],
                        help="仅分析指定等级")
    parser.add_argument("--top", type=int, default=50, help="显示前N个词")
    parser.add_argument("--json", action="store_true", help="输出JSON文件")
    args = parser.parse_args()

    run(level=args.level, top_n=args.top, output_json=args.json)
