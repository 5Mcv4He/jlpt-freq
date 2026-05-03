# JLPT 历年真题语料库

日本語能力試験（JLPT）N1–N5 历年真题的结构化文本数据集，包含题目原文、答案、听力原文及解析。

**158 场考试 · 431 份源 PDF · 10.7 MB 提取文本 · 覆盖 1992–2023**

## 目录结构

```
jlpt_freq/
├── extract_text.py              # PDF → 文本提取流水线
├── normalize.py                 # 文本 → 结构化 JSON 流水线
├── analyze_freq.py              # 词频分析工具
├── clean_data.py                # 数据清理（一次性）
├── extracted_text/              # 原始提取文本（按级别/年份组织）
│   ├── manifest.json            #   文件清单与元数据
│   └── {level}/{year}/*.txt
├── normalized/                  # 结构化 JSON（每场考试一个文件）
│   └── {level}/{year}/{year}.{month}.json
└── release/                     # 发布文档
    ├── README.md                #   数据集使用文档
    ├── dataset_summary.json     #   机器可读的统计信息
    └── quick_look.py            #   数据集速查工具
```

源 PDF 文件（~3GB）不入库，本地存放在 `N1/`、`N2/`、...、`N1真题/`、`N2真题/`... 目录下。

## 流水线

### 1. 文本提取 — `extract_text.py`

从 PDF 真题提取文本，支持两种来源：

| 来源 | 特征 | 提取方式 |
|------|------|---------|
| Google Drive（帝京日语等） | 清晰文字层 | PyMuPDF 直接提取 |
| 中国网站（百度网盘等） | 扫描版 | PyMuPDF + Tesseract OCR (日语) |

```bash
python3 extract_text.py                    # 处理全部等级
python3 extract_text.py --level N1         # 仅 N1
python3 extract_text.py --dry-run          # 预览不处理
python3 extract_text.py --force            # 强制重新处理
```

输出到 `extracted_text/{level}/{year}/`，在 `extracted_text/manifest.json` 记录元数据（来源文件、提取方式、字符数、时间戳）。

### 2. 文本结构化 — `normalize.py`

将提取的原始文本按考试场次分组，分离题目、答案、听力原文，输出统一 JSON。

```bash
python3 normalize.py                    # 处理全部等级
python3 normalize.py --level N1         # 仅 N1
python3 normalize.py --dry-run          # 预览分组
```

处理步骤：
1. **分组** — 按 (level, year, month) 归并多个源文件到同一场考试
2. **答案分离** — 通过 答案/正解 标记将文本切分为题目部分和答案部分
3. **题型检测** — 正则匹配 文字・語彙、文法、読解、聴解 等题型边界
4. **答案提取** — 从答案区域提取每道题的 1–4 选项编号
5. **听力识别** — 通过说话人标记（男：/女：）检测听力原文
6. **解析识别** — 通过文件名关键词标记解析文本

### 3. 词频分析 — `analyze_freq.py`

对结构化文本做词频统计，输出频率 JSON。

```bash
python3 analyze_freq.py --level N1 --top 100 --json
```

## 数据格式

每场考试一个 JSON 文件，结构如下：

```json
{
  "level": "N1",
  "year": 2021,
  "month": 12,
  "files": [
    {
      "source": "N1真题/2021年12月N1真题+答案+听力原文.pdf",
      "method": "text",
      "char_count": 16169,
      "labels": ["answers", "listening", "exam"]
    }
  ],
  "exam_sections": {
    "文字・語彙": "問題1 …（完整题目文本）",
    "文法": "問題5 …",
    "読解": "問題8 …",
    "聴解": "問題1 …"
  },
  "answers": {
    "文字・語彙": {
      "1": [4, 3, 1, 2, 3, 1],
      "2": [1, 4, 2, 4, 2, 3, 3],
      "3": [3, 1, 3, 2, 4, 1],
      "4": [3, 2, 4, 4, 2, 1]
    },
    "文法": { "5": [...], "6": [...], "7": [...] },
    "読解": { "8": [...], "9": [...], "10": [...] },
    "聴解": { "1": [...], "2": [...], "3": [...] }
  },
  "listening_script": "（听力原文，可能为空字符串）",
  "explanations": "（解析文本，可能为空字符串）"
}
```

### 字段说明

| 字段 | 类型 | 说明 |
|------|------|------|
| `level` | string | 考试等级 N1–N5 |
| `year` | int | 考试年份 |
| `month` | int\|null | 考试月份（7/12），早期试卷可能为 null |
| `files` | array | 该场考试涉及的源文件列表 |
| `files[].source` | string | 源 PDF 相对路径 |
| `files[].method` | string | 提取方式：`text`（直接提取）或 `ocr`（OCR） |
| `files[].labels` | array | 内容分类：`exam`/`answers`/`listening`/`analysis` |
| `exam_sections` | object | 按题型分段的题目原文 |
| `answers` | object | 按题型和题号组织的答案序列（1–4 选项编号） |
| `listening_script` | string | 听力对话原文 |
| `explanations` | string | 解析/详解文本 |

### 答案结构说明

答案按 `section → 問題番号 → [选项序列]` 组织。数字 1–4 对应题目选项：

- **文字・語彙 問題1**: 6 道题 → `[4, 3, 1, 2, 3, 1]` 即第1题选4、第2题选3、...
- **文法 問題5**: 10 道语法选择题
- **読解 問題8–13**: 阅读理解
- **聴解 問題1–5**: 听力（编号独立于前面的题目）

索引从 0 开始：`answers["文字・語彙"]["1"][2]` 即第 3 小题的答案。

部分 OCR 文件的答案以 `__flat__` 或 `__inline__` 段存储（详见已知限制）。

## 数据覆盖

```
Level  Sessions  AnsGroups  ListenSrc   Expl
N1           28        115         11     23
N2           44        113          5     19
N3           53        118         13     15
N4           23         23          4      1
N5           10         12          1      5
---------------------------------------------
Total      158        381         34     63
```

### N1（28 场，100% 有答案）

年份覆盖 2009–2023（缺 2009.07）。Google Drive 来源为主，答案为 text-based 提取，质量最高。代表场次：2019.07（20 组答案）、2021.12（22 组答案）、2021.07（8 组答案 + 听力原文）。

### N2（44 场，93% 有答案）

年份覆盖 1998–2023，场次最多。OCR 来源占相当比例，早期答案偏向 `__inline__` 内联提取。

### N3（53 场，70% 有答案）

年份覆盖 1992–2023，跨度最长。1992–2006 为分题型 PDF，答案多嵌套在解析文本中。

### N4（23 场，43% 有答案）

2000–2007 为 text-based（质量较好），2009–2018 多为 OCR 扫描件。

### N5（10 场，20% 有答案）

覆盖最稀疏。仅 2017 和 2023.07 有较完整答案。

## 快速使用

### 命令行速查

```bash
python3 release/quick_look.py                      # 总览
python3 release/quick_look.py --level N1           # N1 逐年明细
python3 release/quick_look.py --session N1/2021.12 # 单场详情
python3 release/quick_look.py --export N1/2021.12  # 导出可读文本
```

### Python 读取

```python
import json

# 加载某场考试
with open('normalized/N1/2021/2021.12.json') as f:
    exam = json.load(f)

# 获取题目文本
vocab_text = exam['exam_sections'].get('文字・語彙', '')

# 获取答案
answers = exam['answers']['文字・語彙']['1']  # → [4, 3, 1, 2, 3, 1]

# 筛选有听力原文的场次
if exam['listening_script']:
    print(exam['listening_script'][:200])
```

### 按年份追踪

```python
import os, json

for root, dirs, files in os.walk('normalized/N1'):
    for f in sorted(files):
        with open(os.path.join(root, f)) as fp:
            data = json.load(fp)
        total_ans = sum(len(v) for sec in data['answers'].values()
                        for v in sec.values() if isinstance(v, list))
        print(f"{data['year']}.{data['month']:02d}: {total_ans} answers")
```

## 已知限制

1. **答案完整性不均**: N1/N2 质量高（text-based），N4/N5 稀疏。早期试卷（1990s）答案多嵌入解析文本，提取有限
2. **OCR 噪声**: 扫描件 OCR 文本含识别错误，不宜直接用于精确字数统计。假名准确率 >90%，汉字偶有误识别
3. **`__flat__` / `__inline__` 段**: OCR 来源的答案提取回退到内联模式（`(50) 正解 : 1`），题型映射不完整，部分答案存储在 `__flat__` 或 `__inline__` 段中而非按题型组织
4. **3 个 PDF 提取失败**: 超大页面图片触发 PIL decompression bomb 保护
5. **分词粒度**: `analyze_freq.py` 用字符边界统计，非 MeCab 形态素分析
6. **听力原文不完整**: 仅部分源文件含听力原文

## 后续计划

- MeCab / fugashi 形态素分析集成
- 修复超大 PDF 的提取（调整 PIL 限制）
- N4/N5 补充真题源文件
- 答案准确率验证与噪声过滤优化
- Anki / Quizlet 导出格式
