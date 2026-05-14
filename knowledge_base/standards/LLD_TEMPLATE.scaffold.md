# Low Level Design (LLD) — template (scaffold)

> **Empty scaffold** — copy this file when starting a new pipeline LLD. Filled example: **`LLD_TEMPLATE.blank.md`** (same content as **`LLD_TEMPLATE.md`**). Markdown only for MVP.

**Source DDL**, **target table schema**, and **target physical / UC identity** are strongly recommended. **You** supply source/target **schema ids**, target **S3 `LOCATION`**, and **batch identity**; the **agent** generates unique **ETL** Airflow / Terraform `*_JOB_ID` names from the **Databricks job name** + **pipeline job id** + those inputs (no numeric Databricks catalog ids in the LLD). Do **not** put secrets in the LLD.

---

## Pipeline overview

| Field | Value |
| --- | --- |
| **Pipeline name** | _(human-readable)_ |
| **Pipeline job id** | _(e.g. `DG_CLM_TRANS_PATIENT_VACCINE_PIPELINE`)_ |
| **Owner / domain** | _(e.g. claims, `DG_CLAIMS`)_ |
| **Airflow schedule** | _(cron, e.g. `0 2 * * *`, or `manual`)_ |
| **Default S3 / storage account** _(optional)_ | _(e.g. `s3://my-org-dev-claims-us-east-1/` — shared prefix for this pipeline)_ |
| **Notes** | _(optional context)_ |

---

## Notebook 1

| Field | Value |
| --- | --- |
| **Databricks job name** | _(required, e.g. `DG_CLM_TRANS_TEMP_PATIENT_VACCINE_PROFILE_LOAD`)_ |
| **Depends on** | _(none, or prior section e.g. `Notebook 1` / job name)_ |

**Source table(s)**

- _(fully qualified, e.g. `catalog.schema.table`)_

**Source DDL** _(≥1: repo path to `.sql`, or inline `CREATE` / `DESCRIBE` excerpt)_

| Source object | DDL reference |
| --- | --- |
| _(catalog.schema.table)_ | _(e.g. `db/resources/<domain>/vw_....sql` **or** paste DDL below)_ |

_(Optional: fenced `sql` block with column names + types the job must honor.)_

**Target table**

- _(fully qualified)_

**Target table schema** _(required for generated Liquibase / UC DDL — use column table and/or fenced `CREATE TABLE`; partition columns must match **Target physical**.)_

| Column | Spark / SQL type | Nullable | Key / partition | Notes |
| --- | --- | --- | --- | --- |
| _(column)_ | _(e.g. STRING, INT, DATE, ARRAY<STRING>)_ | _(Y / N)_ | _(PK, **PARTITION**, none)_ | _(comments)_ |

_(Optional: fenced `sql` with full `CREATE TABLE` … `PARTITIONED BY` … aligned with **Target physical** `LOCATION`.)_

**Target physical, UC identity & jobs**

> **You supply:** target **`LOCATION` / S3**, **source schema id**, **target schema id**, **batch identity** (`BatchID` + partition keys), optional non-ETL platform job ids. **Agent** generates unique **ETL** Airflow / Terraform `*_JOB_ID` variable names from **Databricks job name** + **pipeline job id** + those inputs — **do not** put numeric Databricks catalog job ids in the LLD.

| Field | Value |
| --- | --- |
| `LOCATION` / S3 (or cloud) URI _(target)_ | _(e.g. `s3://bucket/prefix/table/` — trailing slash per team norm)_ |
| Format | _(e.g. `delta`, `parquet`)_ |
| Table type | _`EXTERNAL` / `MANAGED` / `VIEW` target (rare)_ |
| Partition keys | _(comma-separated, or `none`)_ |
| **Source schema id** _(UC / catalog scope for reads)_ | _(e.g. `my_catalog.my_schema`)_ |
| **Target schema id** _(UC scope for this notebook’s target)_ | _(e.g. `my_catalog.my_schema`)_ |
| **Batch identity** | _(how `BatchID` + partitions define this run — agent uses for unique generated job wiring)_ |
| **ETL** Databricks job + Airflow / TF vars | **Agent-generated** — deterministic `*_JOB_ID` names; numeric id after apply/sync only |
| **External** table or **storage location registration** job id | _(if your platform uses a separate job; else `N/A`)_ |
| **Schema / Unity Catalog** registration (or evolution) job id | _(if separate from ETL; else `N/A`)_ |
| Storage credential / external location name | _(UC object **name** only — no secrets)_ |

**Write mode**

- _(one of: `overwrite`, `append`, `merge`)_

**Transformation logic**

_(Short bullet list: filters, joins, key business rules. Enough for a human to verify generated code.)_

**Parameters** _(widget / job params, if any — **omit `JobID`**; agent generates ETL wiring from job name + pipeline id + batch + schemas + `LOCATION`)_

| Parameter | Example / default | Notes |
| --- | --- | --- |
| _(param name)_ | _(value)_ | _(optional)_ |

---

## Notebook 2

| Field | Value |
| --- | --- |
| **Databricks job name** | _(required)_ |
| **Depends on** | _(`Notebook 1` or prior job name)_ |

**Source table(s)**

- _(fully qualified)_

**Source DDL**

| Source object | DDL reference |
| --- | --- |
| _(catalog.schema.table)_ | _(path or “see SQL block below”)_ |

_(Optional: fenced `sql` block.)_

**Target table**

- _(fully qualified)_

**Target table schema** _(required for generated Liquibase / UC DDL — use column table and/or fenced `CREATE TABLE`; partition columns must match **Target physical**.)_

| Column | Spark / SQL type | Nullable | Key / partition | Notes |
| --- | --- | --- | --- | --- |
| _(column)_ | _(e.g. STRING, INT, DATE, ARRAY<STRING>)_ | _(Y / N)_ | _(PK, **PARTITION**, none)_ | _(comments)_ |

_(Optional: fenced `sql` with full `CREATE TABLE` … `PARTITIONED BY` … aligned with **Target physical** `LOCATION`.)_

**Target physical, UC identity & jobs**

> Same as Notebook 1: **you** supply `LOCATION`, schema ids, batch identity, optional platform jobs; **agent** generates ETL `*_JOB_ID` names.

| Field | Value |
| --- | --- |
| `LOCATION` / S3 URI _(target)_ | _(required for EXTERNAL)_ |
| Format | _(e.g. delta)_ |
| Table type | _(EXTERNAL / MANAGED)_ |
| Partition keys | _(comma-separated or `none`)_ |
| **Source schema id** _(reads)_ | _(one or more `catalog.schema`)_ |
| **Target schema id** _(write)_ | _( `catalog.schema` )_ |
| **Batch identity** | _(e.g. `BatchID` + partitions)_ |
| **ETL** Databricks job + Airflow / TF vars | **Agent-generated** |
| **External** registration job id | _(or `N/A`)_ |
| **Schema / UC** job id | _(or `N/A`)_ |
| Storage credential / external location name | _(UC object name or `N/A`)_ |

**Write mode**

- _(overwrite / append / merge)_

**Transformation logic**

_(bullets)_

**Parameters** _(widget / job params — **omit `JobID`**; agent-generated)_

| Parameter | Example / default | Notes |
| --- | --- | --- |
| _(param name)_ | _(value)_ | _(optional)_ |

---

## Notebook 3 _(add more sections as needed)_

_(Same subsections as Notebook 1: job table → sources → source DDL → target → **target table schema** → **target physical, UC identity & jobs** → write mode → logic → parameters. Omit `JobID` from parameters — agent generates.)_

---

## Out of scope for codegen _(optional)_

- _(e.g. manual BRMS updates, one-off backfills)_
