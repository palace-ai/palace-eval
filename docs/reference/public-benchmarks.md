# Public Benchmarks

PALACE supports automatic downloading and conversion of public HuggingFace benchmarks into the PALACE tasklist format.

## Supported Benchmarks

The following public benchmarks can be downloaded with `palace download`:

| Benchmark | HuggingFace ID | Category | Task Type | Modality |
|-----------|----------------|----------|-----------|----------|
| BABILong | `RMT-team/babilong` | Literacy / Long Context | QA | Text |
| LongBench v2 | `zai-org/LongBench-v2` | Literacy / Long Context | Classification | Text |
| HotpotQA | `hotpotqa/hotpot_qa` | Skills / Tool Use | QA | Text |
| GAIA | `gaia-benchmark/GAIA` | Skills / Tool Use | QA | Text+Files |
| SimpleQA | `basicv8vc/SimpleQA` | Knowledge / General Knowledge | QA | Text |
| AssistantBench | `AssistantBench/AssistantBench` | Skills / Tool Use | QA | Text |
| Humanity's Last Exam | `cais/hle` | Reasoning / Expert Reasoning | QA | Text+Image |
| MMLU-Pro | `TIGER-Lab/MMLU-Pro` | Knowledge / General Knowledge | Classification | Text |
| MMLU | `cais/mmlu` | Knowledge / General Knowledge | Classification | Text |
| SuperGPQA | `m-a-p/SuperGPQA` | Reasoning / Expert Reasoning | Classification | Text |
| MMMLU | `openai/MMMLU` | Knowledge / General Knowledge | Classification | Text |
| Belebele | `facebook/belebele` | Literacy / Multilingual Comprehension | Classification | Text |
| HellaSwag | `Rowan/hellaswag` | Reasoning / Common Sense Reasoning | Classification | Text |
| MUSR | `edinburgh-dawg/labelchaos` | Reasoning / General Reasoning | Classification | Text |
| MATH-500 | `HuggingFaceH4/MATH-500` | Reasoning / Mathematical Reasoning | QA | Text |
| AIME 2025 | `AI-MO/aimo-validation-aime` | Reasoning / Mathematical Reasoning | QA | Text |
| MGSM | `juletxara/mgsm` | Reasoning / Multilingual Reasoning | QA | Text |
| BBH | `lukaemon/bbh` | Reasoning / General Reasoning | QA | Text |
| GPQA Diamond | `Idavidrein/gpqa` | Reasoning / Expert Reasoning | Classification | Text |
| MMMU | `MMMU/MMMU` | Reasoning / Visual Reasoning | Classification | Text+Image |
| MMMU Pro | `MMMU/MMMU_Pro` | Reasoning / Visual Reasoning | Classification | Text+Image |
| IFEval | `google/IFEval` | Skills / Instruction Following | Instruction Following | Text |

**Modality legend:**

- **Text**: Text-only tasks
- **Text+Image**: Multimodal tasks with image attachments (requires vision model)
- **Text+Files**: Tasks with file attachments (PDFs, spreadsheets, etc.)

## Downloading Benchmarks

Download all public benchmarks:

```bash
palace download --all
```

Download specific benchmarks:

```bash
palace download SimpleQA
palace download HotpotQA
palace download IFEval
```

Skip already downloaded benchmarks:

```bash
palace download --all --skip-existing
```

## Benchmark Details

### QA Benchmarks

#### BABILong

Long-context reasoning benchmark with 5 question types (qa1-qa5). Tests ability to find relevant information in long documents.

- **Source**: [RMT-team/babilong](https://huggingface.co/datasets/RMT-team/babilong)
- **Configs**: context lengths from 4k to 128k tokens (grouped by config)
- **Attachments**: Inline text documents
- **Verification**: LLM judge (semantic equivalence)

#### LongBench v2

Long-context multiple-choice benchmark with questions of varying difficulty and context lengths from 8k to 2M words (majority under 128k), grouped into short/medium/long categories.

- **Source**: [zai-org/LongBench-v2](https://huggingface.co/datasets/zai-org/LongBench-v2)
- **Attachments**: Inline text contexts
- **Verification**: Exact match (Classification with 4-choice answers A–D)

#### HotpotQA

Multi-hop question answering requiring reasoning across multiple documents.

- **Source**: [hotpotqa/hotpot_qa](https://huggingface.co/datasets/hotpotqa/hotpot_qa)
- **Difficulty levels**: easy, medium, hard
- **Verification**: LLM judge (semantic equivalence)

#### GAIA

General AI Assistant benchmark testing real-world task completion with file attachments.

- **Source**: [gaia-benchmark/GAIA](https://huggingface.co/datasets/gaia-benchmark/GAIA)
- **Attachments**: External files (PDFs, images, spreadsheets)
- **Difficulty levels**: 1, 2, 3
- **Verification**: LLM judge (semantic equivalence)

#### SimpleQA

Factual question answering benchmark from OpenAI testing general knowledge.

- **Source**: [basicv8vc/SimpleQA](https://huggingface.co/datasets/basicv8vc/SimpleQA)
- **Verification**: LLM judge (semantic equivalence)

#### AssistantBench

Web-based task completion benchmark requiring information retrieval and synthesis.

- **Source**: [AssistantBench/AssistantBench](https://huggingface.co/datasets/AssistantBench/AssistantBench)
- **Difficulty levels**: easy, hard
- **Verification**: LLM judge (semantic equivalence)

#### Humanity's Last Exam

Expert-level multimodal questions across diverse academic domains.

- **Source**: [cais/hle](https://huggingface.co/datasets/cais/hle)
- **Attachments**: Inline images (base64)
- **Verification**: LLM judge (semantic equivalence)
- **Requirements**: Vision-capable model

#### MATH-500

500 competition mathematics problems covering algebra, geometry, combinatorics, and number theory.

- **Source**: [HuggingFaceH4/MATH-500](https://huggingface.co/datasets/HuggingFaceH4/MATH-500)
- **Verification**: Custom verificator (numeric comparison)

#### AIME 2025

American Invitational Mathematics Examination problems (2025 edition).

- **Source**: [AI-MO/aimo-validation-aime](https://huggingface.co/datasets/AI-MO/aimo-validation-aime)
- **Verification**: Custom verificator (numeric comparison)

#### MGSM

Multilingual Grade School Math — arithmetic word problems in 11 languages upstream. `palace download MGSM` ships the English config (`en`) only.

- **Source**: [juletxara/mgsm](https://huggingface.co/datasets/juletxara/mgsm)
- **Verification**: Custom verificator (numeric comparison)

#### BBH

BIG-Bench Hard — 27 challenging subtasks from the BIG-Bench suite requiring multi-step reasoning.

- **Source**: [lukaemon/bbh](https://huggingface.co/datasets/lukaemon/bbh)
- **Configs**: 27 subtasks (boolean_expressions, causal_judgement, etc.)
- **Verification**: LLM judge (semantic equivalence)

### Classification Benchmarks

#### MMLU-Pro

Massive Multitask Language Understanding (Pro edition) with 10-choice questions across 14 disciplines.

- **Source**: [TIGER-Lab/MMLU-Pro](https://huggingface.co/datasets/TIGER-Lab/MMLU-Pro)
- **Verification**: Exact match (Classification with dynamic classes)

#### MMLU

Original Massive Multitask Language Understanding — 57 subjects, 4-choice questions.

- **Source**: [cais/mmlu](https://huggingface.co/datasets/cais/mmlu)
- **Configs**: 57 subjects
- **Verification**: Exact match (Classification with dynamic classes)

#### SuperGPQA

Graduate-level domain expertise across 285 academic disciplines.

- **Source**: [m-a-p/SuperGPQA](https://huggingface.co/datasets/m-a-p/SuperGPQA)
- **Verification**: Exact match (Classification with dynamic classes)

#### MMMLU

Multilingual MMLU — multiple-choice questions across languages.

- **Source**: [openai/MMMLU](https://huggingface.co/datasets/openai/MMMLU)
- **Verification**: Exact match (Classification with dynamic classes)

#### Belebele

Reading comprehension in 122 languages upstream — 4-choice multiple-choice questions. `palace download Belebele` ships the English config (`eng_Latn`) only.

- **Source**: [facebook/belebele](https://huggingface.co/datasets/facebook/belebele)
- **Verification**: Exact match (Classification with dynamic classes)

#### HellaSwag

Commonsense natural language inference — 4-choice sentence completion.

- **Source**: [Rowan/hellaswag](https://huggingface.co/datasets/Rowan/hellaswag)
- **Split**: validation (test split has no labels)
- **Verification**: Exact match (Classification with dynamic classes)

#### MUSR

Multi-step reasoning with uncertainty — complex reasoning scenarios.

- **Source**: [edinburgh-dawg/labelchaos](https://huggingface.co/datasets/edinburgh-dawg/labelchaos)
- **Config**: clean
- **Verification**: Exact match (Classification with dynamic classes)

#### GPQA Diamond

Graduate-level science questions (198 tasks). Requires expert knowledge in physics, chemistry, and biology.

- **Source**: [Idavidrein/gpqa](https://huggingface.co/datasets/Idavidrein/gpqa)
- **Config**: gpqa_diamond
- **Access**: Gated — requires HuggingFace token
- **Verification**: Exact match (Classification with shuffled 4-choice answers)

#### MMMU

Multimodal multi-discipline understanding — 900 tasks across 30 academic subjects with images.

- **Source**: [MMMU/MMMU](https://huggingface.co/datasets/MMMU/MMMU)
- **Configs**: 30 subjects (Accounting, Agriculture, Architecture, etc.)
- **Split**: validation
- **Attachments**: Up to 7 images per task as shipped in the dataset (multi-image); PALACE sends all of them in a single request, it does not impose its own cap
- **Verification**: Exact match (Classification with dynamic classes)
- **Requirements**: Vision-capable model

#### MMMU Pro

Harder version of MMMU with more answer options.

- **Source**: [MMMU/MMMU_Pro](https://huggingface.co/datasets/MMMU/MMMU_Pro)
- **Config**: standard (4 options)
- **Split**: test
- **Attachments**: Up to 7 images per task as shipped in the dataset (multi-image); PALACE sends all of them in a single request, it does not impose its own cap
- **Verification**: Exact match (Classification with dynamic classes)
- **Requirements**: Vision-capable model

### Instruction Following Benchmarks

#### IFEval

Instruction-Following Evaluation benchmark — 541 tasks with 25 types of syntactic constraints (word count, format, keywords, case, etc.). Verification is fully deterministic.

- **Source**: [google/IFEval](https://huggingface.co/datasets/google/IFEval)
- **Verification**: Deterministic constraint checkers (no LLM judge)
- **Metrics**: Constraint satisfaction score + accuracy

---

## Related Pages

- [Add Public Benchmark](../howto/add-public-benchmark.md) — How to add new benchmarks
- [Official Tasklists](tasklists/index.md) — JRC-developed benchmarks
- [CLI Reference](cli.md) — Command-line documentation
- [Evaluation Pipeline](../concepts/evaluation-pipeline.md) — Multimodal support details
