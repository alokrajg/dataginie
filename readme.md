# DataGenie CodeGen Agent

**AI-powered code generator for DataGenie Databricks pipelines**

> Give it an LLD. Get back review-ready notebooks, JSON configs, Terraform, DDL, and a DAG — all following your team's standards, committed to your repo, and raised as a GitHub PR for human review. **MVP:** generation and PR automation only; execution validation comes later.

---

## Table of contents

- [Motivation](#motivation)
- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [Where files go in your repo](#where-files-go-in-your-repo)
- [Multi-notebook pipelines](#multi-notebook-pipelines)
- [Project structure](#project-structure)
- [Setup](#setup)
- [Usage](#usage)
- [End-to-end example](#end-to-end-example)
- [Knowledge base](#knowledge-base)
- [Agent robustness (MVP)](#agent-robustness-mvp)
- [Limitations](#limitations-mvp)

---

## Motivation

Every DataGenie pipeline follows the same pattern. Roughly 80% is boilerplate:

Widget params → config object → getMetadata → log BEGIN → read params → create class objects → truncate → process → audit_info → saveTable → OPTIMIZE → VACUUM → log SUCCESS.

The only unique part is the transformation logic — roughly 20% of the code.

| Without this agent | With this agent |
| --- | --- |
| 3–5 days per pipeline (read LLD, write boilerplate, debug schema errors, fix pattern violations in review) | 2–4 hours (review generated code, adjust transformation logic, merge PR) |

---

## What it does

Given an LLD document (Markdown, PDF, or plain text), the agent:

1. Parses the LLD and extracts all notebooks, tables, rules, and parameters.
2. Detects how many notebooks the pipeline needs.
3. Generates all artifacts for all notebooks.
4. Writes files directly into your DataGenie repo.
5. Creates a Git branch, commits, and pushes.
6. Opens a **draft GitHub PR** for your review.

### Generated artifacts per pipeline

| Artifact | Count | Description |
| --- | --- | --- |
| Notebooks | One per notebook in LLD | Full PySpark Databricks notebooks |
| JSON configs | One per notebook | Metadata config with all parameters |
| DDL | One per target table | Liquibase-formatted DDL |
| Terraform | One **module** per notebook | Single Terraform service only: `iaac/services/databricks_resources/`. Each notebook adds one **`module`** block to **`main.tf`**; parameters for those modules are declared in **`variable.tf`**. No separate `.tf` file per notebook. |
| DAG | One per pipeline | Airflow DAG (only after all notebooks are done) |
| Tests | One per notebook | Unit test skeleton |

### LLD inputs beyond narrative _(recommended)_

Including **source DDL**, **target table schema** (columns, types, partitions), and/or a path to authoritative DDL materially reduces wrong columns and types in generated notebooks and Liquibase scripts. **You** supply **source / target schema ids**, target **`LOCATION` / S3**, **batch identity** (`BatchID` + partitions), and any **non-ETL** platform job ids (external registration, UC evolution) if your org uses them. The **agent** generates **unique** ETL **Airflow / Terraform `*_JOB_ID` variable names** (and optional notebook `JobID` wiring) from **Databricks job name** + **pipeline job id** + those inputs — **no** numeric Databricks catalog ids in the LLD (values after `terraform apply` / job sync). Secrets never go in the LLD. See **`knowledge_base/standards/LLD_TEMPLATE.scaffold.md`** for empty tables; **`LLD_TEMPLATE.blank.md`** / **`LLD_TEMPLATE.md`** for the filled example.

---

## How it works

```text
You provide LLD document
        ↓
Agent parses LLD and extracts:
  • How many notebooks (e.g. Notebook 1 → Notebook 2)
  • Source tables + source DDL (inline, pasted DESCRIBE, or path to SQL in repo)
  • Target tables, **target column schema** (for Liquibase / UC DDL), write mode, and physical layer (LOCATION, format, EXTERNAL vs MANAGED, partitions)
  • **Source / target schema ids**, **batch identity**, and optional **non-ETL** platform job ids (external registration, UC evolution) — **user-supplied**
  • **ETL** Airflow / Terraform `*_JOB_ID` **names** — **agent-generated** (deterministic from job name + pipeline job id + batch + schemas + target LOCATION; numeric id after apply)
  • Transformation logic per notebook
  • Business rules (gap days, lookback, eligibility)
  • Parameters per notebook
  • Data domain (patient_vaccines, claims_cdm, etc.)
        ↓
For EACH notebook (in order):
  • Generate JSON config
  • Generate DDL (for that notebook's target table)
  • Append Terraform: one **module** to `iaac/services/databricks_resources/main.tf` and matching **variables** to `variable.tf` in the same folder
  • Generate Notebook (.py)
  • Generate unit test
        ↓
After ALL notebooks are generated:
  • Generate DAG (needs all task keys and dependencies)
        ↓
Write all files to correct locations in your repo
        ↓
Create Git branch → Commit → Push → Open draft PR
```

---

## Where files go in your repo

### Databricks notebooks

```text
knowledge_base/repo/
└── src/
    └── databricks_notebook/                        ← singular
        └── CLAIMS_ARD/                           ← All pipeline notebooks go here
            ├── DG_CLM_TRANS_TEMP_PATIENT_VACCINE_PROFILE_LOAD.py
            ├── DG_CLM_TRANS_ADP_PATIENT_VACCINE_PROFILE_DETAILS_LOAD.py
            └── common_functions.py                 ← Already exists (not touched)
```

### JSON metadata configs

```text
knowledge_base/repo/
└── src/
    └── config/
        └── metadata_json/                                 ← All JSON configs go here
            ├── DG_CLM_TRANS_TEMP_PATIENT_VACCINE_PROFILE_LOAD_config.json
            └── DG_CLM_TRANS_ADP_PATIENT_VACCINE_PROFILE_DETAILS_LOAD_config.json
```

### DDL scripts

```text
knowledge_base/repo/
└── db/
    └── resources/
        └── <domain>/                               ← Domain inferred from job name
            ├── patient_vaccines/
            │   ├── int_patient_vaccine_profile.sql
            │   └── patient_vaccine_profile_detail.sql
            └── claims_cdm/
                └── ...
```

### Terraform (single service: `databricks_resources`)

All Databricks job infrastructure for notebooks produced by codegen goes through **one** Terraform service: **`databricks_resources`**. The repo keeps exactly two root files there — **`main.tf`** and **`variable.tf`**. For **each** new notebook, the agent adds **one `module` block** to `main.tf` (calling your existing job module / pattern) and adds the **parameter variables** those modules need to **`variable.tf`** (types, defaults, descriptions as your standard requires).

```text
knowledge_base/repo/
└── iaac/
    └── services/
        └── databricks_resources/                 ← Only this service; all notebooks extend it
            ├── main.tf                         ← One module { ... } block per notebook (appended)
            └── variable.tf                     ← Variables referenced by those modules
```

DDL and other assets may still use a **data domain** path (e.g. `db/resources/patient_vaccines/`); Terraform for Databricks jobs does **not** get a per-domain folder — it always updates `databricks_resources`.

### Airflow DAG

```text
knowledge_base/repo/
└── src/
    └── dag/
        └── dg_clm_trans_patient_vaccine_pipeline_dag.dir/                                   ← All DAGs go here
            └── dg_clm_trans_patient_vaccine_pipeline_dag.py
```

### Unit tests

```text
knowledge_base/repo/
└── test/
    └── unit/
        ├── test_dg_clm_trans_temp_patient_vaccine_profile_load.py
        └── test_dg_clm_trans_adp_patient_vaccine_profile_details_load.py
```

### Full picture — two-notebook pipeline example

```text
knowledge_base/repo/
├── src/
│   ├── databricks_notebook/
│   │   └── CLAIMS_ARD/
│   │       ├── DG_CLM_TRANS_TEMP_PATIENT_VACCINE_PROFILE_LOAD.py       ← Notebook 1
│   │       ├── DG_CLM_TRANS_ADP_PATIENT_VACCINE_PROFILE_DETAILS_LOAD.py ← Notebook 2
│   │       └── common_functions.py
│   ├── config/
│   │   └── metadata_json/
│   │       ├── DG_CLM_TRANS_TEMP_PATIENT_VACCINE_PROFILE_LOAD_config.json
│   │       └── DG_CLM_TRANS_ADP_PATIENT_VACCINE_PROFILE_DETAILS_LOAD_config.json
│   └── dag/
│       └── dg_clm_trans_patient_vaccine_pipeline_dag.dir/             ← DAG (last)
│           └── dg_clm_trans_patient_vaccine_pipeline_dag.py
├── db/resources/patient_vaccines/
│   ├── int_patient_vaccine_profile.sql
│   └── patient_vaccine_profile_detail.sql
├── iaac/services/databricks_resources/
│   ├── main.tf                               ← +module for notebook 1, +module for notebook 2
│   └── variable.tf                           ← +variables for both modules
└── test/unit/
    ├── test_dg_clm_trans_temp_patient_vaccine_profile_load.py
    └── test_dg_clm_trans_adp_patient_vaccine_profile_details_load.py
```

---

## Multi-notebook pipelines

This is the most important design decision in the agent.

### Why the DAG comes last

A DAG defines execution order and dependencies between notebooks. It cannot be generated until all notebooks exist because it needs:

- All task keys (one per notebook)
- All notebook paths (must exist in the repo)
- All dependencies (e.g. Notebook 2 depends on Notebook 1)
- All parameters per task

**Wrong order (typical generic AI):** generate DAG → Notebook 1 → Notebook 2.

- DAG references notebooks that do not exist yet.
- DAG has wrong task keys and dependencies.

**Correct order (this agent):** parse LLD → detect all notebooks → for each notebook generate config, DDL, append one Terraform **module** (and **variables**) in `databricks_resources`, notebook, tests → then generate DAG.

- DAG has correct task keys, paths, and dependencies.

### How the agent detects multiple notebooks from an LLD

The agent looks for patterns such as:

| Pattern | Example |
| --- | --- |
| Explicit notebook sections | `Notebook 1: Load intermediate table`, `Notebook 2: Apply dose rules and write final table` |
| Job names listed | `Job 1: DG_CLM_TRANS_TEMP_PATIENT_VACCINE_PROFILE_LOAD` |
| Sequential steps with different targets | `Step 1: Write to int_patient_vaccine_profile`, `Step 2: Read from int_..., write to patient_vaccine_profile_detail` |
| Dependency language | `This job reads the output of the previous job`, `Depends on: DG_CLM_TRANS_TEMP_...` |

### Generated DAG example

```python
# dg_clm_trans_patient_vaccine_pipeline_dag.py
# Auto-generated by DataGenie CodeGen Agent
from airflow import DAG
from airflow.providers.databricks.operators.databricks import DatabricksRunNowOperator
from datetime import datetime, timedelta

default_args = {
    "owner": "DG_CLAIMS",
    "depends_on_past": False,
    "retries": 0,
    "retry_delay": timedelta(minutes=5),
}

with DAG(
    dag_id="dg_clm_trans_patient_vaccine_pipeline",
    default_args=default_args,
    schedule_interval="0 2 * * *",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    tags=["DG_CLAIMS", "vaccine", "claims"],
) as dag:
    # job_id + notebook JobID: agent emits stable Airflow var names from LLD (Databricks job name,
    # pipeline job id, BatchID, source/target schema ids, target LOCATION); numeric catalog ids after apply.
    # Task 1: Load intermediate vaccine profile
    int_vaccine_profile = DatabricksRunNowOperator(
        task_id="int_patient_vaccine_profile_load",
        databricks_conn_id="databricks_default",
        job_id="{{ var.value.DG_CLM_TRANS_TEMP_PATIENT_VACCINE_PROFILE_LOAD_JOB_ID }}",
        notebook_params={
            "BatchID": "{{ var.value.BATCH_ID }}",
            "BatchRunID": "{{ run_id }}",
        },
    )
    # Task 2: Load vaccine profile detail (depends on Task 1)
    vaccine_profile_detail = DatabricksRunNowOperator(
        task_id="patient_vaccine_profile_details_load",
        databricks_conn_id="databricks_default",
        job_id="{{ var.value.DG_CLM_TRANS_ADP_PATIENT_VACCINE_PROFILE_DETAILS_LOAD_JOB_ID }}",
        notebook_params={
            "BatchID": "{{ var.value.BATCH_ID }}",
            "BatchRunID": "{{ run_id }}",
        },
    )
    # Dependencies
    int_vaccine_profile >> vaccine_profile_detail
```

---

## Project structure

```text
datagenie-codegen/
├── .env                                        ← Local config (API keys, Git, GitHub); gitignored
├── requirements.txt
├── readme.md
│
├── config/
│   ├── __init__.py
│   └── settings.py                             ← Reads .env (python-dotenv)
│
├── knowledge_base/
│   ├── __init__.py
│   ├── builder.py                              ← Indexes repo into FAISS vector store
│   ├── retriever.py                            ← RAG retriever (similar patterns)
│   ├── chunker.py                              ← Smart file chunker by type
│   │
│   ├── repo/                                   ← Your full DataGenie git repo
│   │   ├── configuration/
│   │   ├── db/
│   │   │   ├── changelog/
│   │   │   ├── properties/
│   │   │   └── resources/                      ← DDLs indexed from here
│   │   │       └── <domain>/
│   │   │           └── *.sql
│   │   ├── iaac/
│   │   │   ├── env/
│   │   │   ├── modules/
│   │   │   └── services/
│   │   │       └── databricks_resources/       ← Single Databricks TF service (main.tf + variable.tf)
│   │   │           ├── main.tf
│   │   │           └── variable.tf
│   │   ├── plugins/
│   │   ├── res/
│   │   ├── src/
│   │   │   ├── BRMS/                           ← Business rules CSVs indexed here
│   │   │   │   └── *.csv
│   │   │   ├── databricks_notebook/            ← Notebooks indexed from here
│   │   │   │   └── CLAIMS_ARD/
│   │   │   │       ├── common_functions.py
│   │   │   │       └── *.py
│   │   │   ├── config/
│   │   │   │   └── metadata_json/              ← JSON configs indexed from here
│   │   │   │       └── *.json
│   │   │   └── dag/                            ← DAGs live under src/dag/
│   │   │       └── <pipeline>_dag.dir/       ← e.g. dg_clm_trans_..._dag.dir
│   │   │           └── <pipeline>_dag.py
│   │   └── test/
│   │       ├── unit/
│   │       └── integration/
│   │
│   ├── standards/
│   │   ├── coding_standards.md                 ← Rules the agent must follow
│   │   ├── LLD_TEMPLATE.md                     ← Filled example LLD (patient vaccine)
│   │   ├── LLD_TEMPLATE.blank.md               ← Same filled example (alternate path)
│   │   └── LLD_TEMPLATE.scaffold.md            ← Empty scaffold — copy for new LLDs
│   │
│   └── data/
│       └── faiss_index/                        ← Auto-generated (do not edit)
│           ├── index.faiss
│           ├── index.pkl
│           └── manifest.json
│
├── tools/
│   ├── __init__.py
│   ├── lld_parser.py                           ← Parse LLD → structured dict
│   ├── json_generator.py
│   ├── notebook_generator.py
│   ├── terraform_generator.py
│   ├── ddl_generator.py
│   ├── dag_generator.py
│   ├── test_generator.py
│   └── git_tools.py                            ← Git branch, commit, push, PR
│
├── agents/
│   ├── __init__.py
│   ├── codegen_agent.py                        ← Main orchestrator
│   └── review_agent.py                         ← Validates generated artifacts
│
├── templates/
│   ├── notebook_base.py.j2
│   ├── json_config.json.j2
│   ├── terraform_job.tf.j2                     ← Fragment: one module block (+ var stubs) for main.tf / variable.tf
│   ├── ddl_table.sql.j2
│   └── dag_pipeline.py.j2
│
└── run_codegen.py                              ← Entry point — run this
```

---

## Setup

### Step 1: Install dependencies

Use a virtual environment on macOS / PEP 668 systems (`python3 -m venv .venv && source .venv/bin/activate`).

```bash
cd datagenie-codegen
pip install -r requirements.txt
```

### Step 2: Configure `.env`

Create or edit **`.env`** at the repo root (see **`config/settings.py`** for variables). Set at least `OPENAI_API_KEY`; for draft PRs set `GITHUB_TOKEN` and `GITHUB_REPO`.

```env
# OpenAI
OPENAI_API_KEY=sk-your-actual-key-here
LLM_MODEL=gpt-4o
LLM_TEMPERATURE=0.0
LLM_MAX_TOKENS=8192

# DataGenie — path to shared notebook helpers (under cloned repo)
COMMON_FUNCTIONS_PATH=./knowledge_base/repo/src/databricks_notebook/CLAIMS_ARD/common_functions.py
DATAGENIE_ENV=dev

# Databricks (optional in MVP — reserved for post-MVP live validation)
# DATABRICKS_HOST=https://your-workspace.azuredatabricks.net
# DATABRICKS_TOKEN=dapi-your-token-here

# Paths (codegen project)
KNOWLEDGE_BASE_PATH=./knowledge_base/data/faiss_index
STANDARDS_PATH=./knowledge_base/standards
REPO_PATH=./knowledge_base/repo
# KB_EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2

# Git
GIT_BASE_BRANCH=main
GIT_BRANCH_PREFIX=codegen
GIT_COMMIT_AUTHOR_NAME=DataGenie CodeGen Agent
GIT_COMMIT_AUTHOR_EMAIL=codegen@your-org.com

# GitHub (draft PR)
GITHUB_TOKEN=ghp-your-github-token-here
GITHUB_REPO=your-org/your-datagenie-repo

# Logging
LOG_LEVEL=INFO
```

### Step 3: Copy your repo

```bash
mkdir -p knowledge_base/repo
cp -r /path/to/your/datagenie/project/* knowledge_base/repo/
```

### Step 4: Build knowledge base (one time)

```bash
cd datagenie-codegen
PYTHONPATH=. python -c "
from knowledge_base.builder import KnowledgeBaseBuilder
KnowledgeBaseBuilder().build()
"
```

### Step 5: Verify config

```bash
python run_codegen.py --status
```

---

## Usage

### From an LLD document

```bash
python run_codegen.py \
  --lld ./knowledge_base/standards/LLD_TEMPLATE.blank.md \
  --job-name "DG_CLM_TRANS_PATIENT_VACCINE_PIPELINE"
```

### Interactive mode

```bash
python run_codegen.py --interactive
```

### Check config status

```bash
python run_codegen.py --status
```

---

## End-to-end example

### Input: LLD document

Use **`knowledge_base/standards/LLD_TEMPLATE.blank.md`** (filled patient vaccine example) or a copy of **`LLD_TEMPLATE.scaffold.md`** for new pipelines.

### What the agent does (example console output)

```text
Parsing LLD...
  Detected 2 notebooks
Pre-flight check...
  Files to be created:
  src/databricks_notebook/CLAIMS_ARD/DG_CLM_TRANS_TEMP_PATIENT_VACCINE_PROFILE_LOAD.py
  src/databricks_notebook/CLAIMS_ARD/DG_CLM_TRANS_ADP_PATIENT_VACCINE_PROFILE_DETAILS_LOAD.py
  src/config/metadata_json/DG_CLM_TRANS_TEMP_PATIENT_VACCINE_PROFILE_LOAD_config.json
  src/config/metadata_json/DG_CLM_TRANS_ADP_PATIENT_VACCINE_PROFILE_DETAILS_LOAD_config.json
  db/resources/patient_vaccines/int_patient_vaccine_profile.sql
  db/resources/patient_vaccines/patient_vaccine_profile_detail.sql
  iaac/services/databricks_resources/main.tf
  iaac/services/databricks_resources/variable.tf
  src/dag/dg_clm_trans_patient_vaccine_pipeline_dag.dir/dg_clm_trans_patient_vaccine_pipeline_dag.py
  test/unit/test_dg_clm_trans_temp_patient_vaccine_profile_load.py
  test/unit/test_dg_clm_trans_adp_patient_vaccine_profile_details_load.py
...
```

### Output: GitHub PR

- **Title:** `[CodeGen] DG_CLM_TRANS_PATIENT_VACCINE_PIPELINE`
- **Status:** DRAFT

**Files (11):** paths as in pre-flight above (two notebooks, two JSON, two DDL, `main.tf` / `variable.tf`, DAG, two tests).

### Review checklist

- [ ] Transformation logic matches LLD
- [ ] Source table names are correct
- [ ] Target table columns in LLD **Target table schema** match generated DDL and notebook output
- [ ] JSON config parameters are complete
- [ ] New `module` blocks in `main.tf` match your job pattern; `variable.tf` entries are complete, typed, and include sizing / policy parameters your modules require
- [ ] DAG schedule and dependencies are correct
- [ ] Run on dev before merging

---

## Knowledge base

The agent learns from your production code — not only from generic templates.

### What gets indexed

| Location in repo | Indexed as | Used for |
| --- | --- | --- |
| `src/databricks_notebook/CLAIMS_ARD/*.py` | `notebook` | Notebook generation |
| `src/databricks_notebook/CLAIMS_ARD/common_functions.py` | `framework` | LOTFunctions patterns |
| `src/config/metadata_json/*.json` | `json_config` | JSON config generation |
| `src/dag/**/*_dag.dir/*.py` | `dag` | DAG generation |
| `src/BRMS/*.csv` | `brms_csv` | Business rules context |
| `db/resources/**/*.sql` | `ddl` | DDL generation |
| `iaac/services/databricks_resources/*.tf` | `terraform` | `main.tf` / `variable.tf` patterns for modules and vars |
| `test/**/*.py` | `test` | Test generation |

### Rebuilding after adding new files

```bash
PYTHONPATH=. python -c "
from knowledge_base.builder import KnowledgeBaseBuilder
KnowledgeBaseBuilder().rebuild()
"
```

---

## Agent robustness (MVP)

This section spells out how the MVP mitigates risks that raw “LLM codegen” usually hits.

| Risk | MVP approach |
| --- | --- |
| **PDF / messy LLDs** | Treat **Markdown (or plain text) as the source of truth** for codegen. PDF is best-effort only; for PDF-only sources, require an export to Markdown or a short structured appendix (tables as Markdown) before running the agent. |
| **Wrong notebook split or dependencies** | Copy **`knowledge_base/standards/LLD_TEMPLATE.scaffold.md`** for new LLDs. Filled two-notebook example: **`LLD_TEMPLATE.md`** or **`LLD_TEMPLATE.blank.md`**. Parser uses headings first; heuristic patterns in [Multi-notebook pipelines](#multi-notebook-pipelines) are fallback. Optional **pre-flight summary** in CLI: user confirms notebook count and order before files are written. |
| **Hallucinated transformation logic** | Tagline and docs call output **review-ready**, not production-ready. **RAG** pulls real patterns from your cloned repo; the **review checklist** and PR review gate catch logic drift. Post-MVP: SparkPilot / execution feedback. |
| **DDL out of sync with reality** | MVP: **human review** against catalog and LLD. Post-MVP (already on roadmap): **Unity Catalog schema validation** and/or Liquibase dry-run in CI. |
| **Terraform / Airflow ETL job wiring** | The agent emits **deterministic** `*_JOB_ID` **variable names** (and DAG `job_id` Jinja) from the LLD identity fields; **numeric** Databricks job ids land in Airflow/TF **after** apply or job sync. Modules in **`databricks_resources`** still declare those vars as today. Optional **`JobID`** notebook widget is **agent-generated**, not copied from the LLD. |
| **`review_agent` overpromise** | Scope is **static**: schema of JSON, required keys, path conventions, task ids vs notebook list, obvious broken references — **not** Spark correctness. Documented as lint/consistency, not substitute for CI or Databricks runs. |
| **“2–4 hours” vs reality** | Assumes a **structured LLD** and a reviewer who already knows the domain. Fuzzy or first-of-kind pipelines stay manual-heavy; the table in [Motivation](#motivation) is a **typical** case, not a guarantee. |
| **GitHub / Git failure** | Document **token scopes**: classic PAT needs **`repo`** (covers PRs); fine-grained PATs need **contents** and **pull requests** on the target repo. Call out **branch protection** (required reviews, no direct push): agent may need a bot account or users run codegen locally and push from allowed clients. MVP documents prerequisites rather than automating policy exceptions. |

---

## Limitations (MVP)

- Generated code needs human review — treat as not production-ready without checking.
- Transformation logic (the unique ~20%) may need manual adjustment.
- The agent does not execute or test generated code in this MVP.
- PDF parsing may miss complex tables or diagrams.
- Works best when the LLD is detailed and structured.
- DAG schedule (cron) defaults to a placeholder — adjust manually.
- GitHub PR creation requires `GITHUB_TOKEN` with `repo` and `pull_request` permissions (as appropriate for your org).

### Next steps after MVP

- Connect to SparkPilot — auto-submit generated notebook; let SparkPilot handle errors.
- Confluence integration — read LLD directly from Confluence pages.
- Learn from edits — track manual changes to improve future generation.
- Schema validation — compare generated DDL against existing Unity Catalog tables.
