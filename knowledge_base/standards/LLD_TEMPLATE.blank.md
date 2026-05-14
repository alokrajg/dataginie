# Low Level Design (LLD) — Patient Vaccine Profile Pipeline

> **Filled LLD** (realistic example data in this file). For an **empty** copy-paste scaffold use **`LLD_TEMPLATE.scaffold.md`**. The same example is kept in **`LLD_TEMPLATE.md`** for stable readme links. Markdown only for MVP.

---

## Pipeline overview

| Field | Value |
| --- | --- |
| **Pipeline name** | Patient Vaccine Profile (claims CDM → ADP patient vaccines) |
| **Pipeline job id** | `DG_CLM_TRANS_PATIENT_VACCINE_PIPELINE` |
| **Owner / domain** | Claims / `DG_CLAIMS` |
| **Airflow schedule** | `0 2 * * *` |
| **Notes** | Two-notebook pipeline: temp layer builds `int_patient_vaccine_profile`; ADP layer applies BRMS dose rules and writes `patient_vaccine_profile_detail`. Both targets are **EXTERNAL** Delta with UC storage credentials (names only). |

---

## Notebook 1

| Field | Value |
| --- | --- |
| **Databricks job name** | `DG_CLM_TRANS_TEMP_PATIENT_VACCINE_PROFILE_LOAD` |
| **Depends on** | none |

**Source table(s)**

- `hh_us_dev_temp.claims.vw_fct_elaad_claims_vaccine_cdm`

**Source DDL**

| Source object | DDL reference |
| --- | --- |
| `hh_us_dev_temp.claims.vw_fct_elaad_claims_vaccine_cdm` | Canonical DDL: `db/resources/claims_cdm/vw_fct_elaad_claims_vaccine_cdm.sql` _(example path — team repo)_ |

**Target table**

- `hh_us_dev_temp.claims.int_patient_vaccine_profile`

**Target table schema** _(required for Liquibase / UC DDL — columns must match notebook output and **Target physical** partition columns.)_

| Column | Spark type | Nullable | Key / partition | Notes |
| --- | --- | --- | --- | --- |
| `member_id` | STRING | N | cluster / join key | Member identifier |
| `market` | STRING | N |  | BRMS market |
| `vaccine` | STRING | Y |  | Product / vaccine label |
| `age` | STRING | Y |  | Age band |
| `cohort` | STRING | Y |  | Marketing cohort |
| `latest_evidence_date` | DATE | Y |  | Latest supporting claim date |
| `batch_id` | STRING | Y |  | Orchestration batch |
| `ingest_ts` | TIMESTAMP | Y |  | Row ingest audit |
| `batch_year` | INT | N | **PARTITION** | Must match **Target physical** |
| `batch_month` | INT | N | **PARTITION** | Must match **Target physical** |

**Target physical, UC identity & jobs**

> **You supply:** target **`LOCATION` / S3**, **source schema id**, **target schema id**, and **batch identity** (e.g. `BatchID` + partition keys). The **agent** derives a **unique** Databricks ETL job binding and matching Airflow / Terraform `*_JOB_ID` variable names from **Databricks job name** + **pipeline job id** + those inputs — **do not** put numeric Databricks catalog job ids in the LLD.

| Field | Value |
| --- | --- |
| `LOCATION` / S3 URI _(target)_ | `s3://hh-us-dev-dataplatform-us-east-1/temp/claims/delta/int_patient_vaccine_profile/` _(user)_ |
| Format | `delta` |
| Table type | `EXTERNAL` |
| Partition keys | `batch_year`, `batch_month` |
| **Source schema id** _(UC / catalog scope for reads)_ | `hh_us_dev_temp.claims` _(user)_ |
| **Target schema id** _(UC scope for this notebook’s target)_ | `hh_us_dev_temp.claims` _(user)_ |
| **Batch identity** _(orchestration grain)_ | Runtime widget `BatchID` + partitions above; agent mixes with job name for unique generated job keys / vars _(user defines semantics, agent encodes)_ |
| **ETL** Databricks job + Airflow / TF vars | **Agent-generated** — e.g. `var.value.DG_CLM_TRANS_TEMP_PATIENT_VACCINE_PROFILE_LOAD_JOB_ID`; numeric id after apply/sync only |
| **External** table / location registration job id | `J910011` _(user if your platform uses a separate registration job; else `N/A`)_ |
| **Schema / UC** registration job id | `N/A` — _(user)_ |
| Storage credential / external location name | `cred_hh_us_dev_temp_claims_s3` _(user, name only)_ |

**Write mode**

- `overwrite`

**Transformation logic**

- Restrict to vaccine-eligible claim lines using NDC and CPT lists maintained in config (no BRMS dose logic in this notebook).
- Join to internal vaccine reference dimension to set `MARKET`, `VACCINE`, age band `AGE`, and marketing `COHORT`.
- Derive member-level grain one row per patient-vaccine-market with latest evidence date per window.
- Standard pipeline wrapper: widget params → metadata → truncate target → write → audit columns → `OPTIMIZE` / `VACUUM` per team standards.

**Parameters** _(widget / job params, if any)_

| Parameter | Example / default | Notes |
| --- | --- | --- |
| `BatchID` | `2026051301` | **User** — batch id; agent uses with schema ids + target `LOCATION` + job name for unique generated ETL wiring |
| `BatchRunID` | Airflow `run_id` | Correlation id for audit |

_(No `JobID` in LLD — agent generates notebook widget + DAG/TF references from **Databricks job name** + **pipeline job id** + **BatchID** + **source/target schema ids** + **target `LOCATION`**.)_

---

## Notebook 2

| Field | Value |
| --- | --- |
| **Databricks job name** | `DG_CLM_TRANS_ADP_PATIENT_VACCINE_PROFILE_DETAILS_LOAD` |
| **Depends on** | `Notebook 1` (`DG_CLM_TRANS_TEMP_PATIENT_VACCINE_PROFILE_LOAD`) |

**Source table(s)**

- `hh_us_dev_temp.claims.int_patient_vaccine_profile` (output of Notebook 1)
- `hh_us_dev_adp.patient_vaccines.vw_brms_vaccine_dose_rules` (BRMS dose / interval rules; version pinned by `rules_version` param)

**Source DDL**

| Source object | DDL reference |
| --- | --- |
| `hh_us_dev_temp.claims.int_patient_vaccine_profile` | Output of Notebook 1; **DESCRIBE** snapshot checked into `db/resources/patient_vaccines/int_patient_vaccine_profile_describe.txt` _(example)_ — codegen should align to that file when generating reads |
| `hh_us_dev_adp.patient_vaccines.vw_brms_vaccine_dose_rules` | `db/resources/patient_vaccines/vw_brms_vaccine_dose_rules.sql` |

BRMS view — columns the dose engine depends on (excerpt):

```sql
-- vw_brms_vaccine_dose_rules (logic-critical columns)
-- vaccine_id STRING, dose_number INT, market STRING,
-- min_interval_days INT, max_gap_days INT, accelerated_allowed_flag TINYINT,
-- prerequisite_dose_numbers ARRAY<INT>, rule_version DATE,
-- age_band STRING, risk_group STRING, combination_map_json STRING
```

**Target table**

- `hh_us_dev_adp.patient_vaccines.patient_vaccine_profile_detail`

**Target table schema** _(required for Liquibase / UC DDL — include all columns the notebook writes; partition columns must match **Target physical**.)_

| Column | Spark type | Nullable | Key / partition | Notes |
| --- | --- | --- | --- | --- |
| `member_id` | STRING | N |  | Member |
| `plan_year` | INT | N | **PARTITION** | Plan year |
| `market` | STRING | N | **PARTITION** | BRMS market |
| `batch_id` | STRING | N | **PARTITION** | Load batch |
| `vaccine_id` | STRING | Y |  | BRMS vaccine id |
| `dose_number` | INT | Y |  | Dose index in series |
| `dose_series_id` | INT | Y |  | Series after max-gap split |
| `dose_received` | TINYINT | Y |  | 0/1 numerator |
| `time_to_dose` | INT | Y |  | Days from prior dose |
| `dose_sequence_flag` | STRING | Y |  | e.g. `VALID` / `INVALID` |
| `service_date` | DATE | Y |  | Attributed claim date |
| `administering_npi` | STRING | Y |  | Provider |
| `billing_npi` | STRING | Y |  | Provider |
| `place_of_service` | STRING | Y |  | POS code |
| `rule_version_applied` | DATE | Y |  | BRMS version stamped |
| `brms_match_key` | STRING | Y |  | Rule match fingerprint |
| `exclusion_reason` | STRING | Y |  | Nullable enum |
| `component_vaccine_ids` | ARRAY<STRING> | Y |  | Combo vaccine components |
| `rolling_12m_start` | DATE | Y |  | Snapshot window |
| `rolling_12m_end` | DATE | Y |  | Snapshot window |
| `batch_run_id` | STRING | Y |  | Airflow / run correlation |
| `ingest_ts` | TIMESTAMP | Y |  | Audit |

```sql
-- Example CREATE fragment (Delta EXTERNAL; LOCATION from **Target physical**)
-- PARTITIONED BY (plan_year, market, batch_id)
```

**Target physical, UC identity & jobs**

> Same contract as Notebook 1: **you** supply S3 `LOCATION`, **source/target schema ids**, **batch identity**, and optional platform job ids; **agent** generates unique ETL **Airflow / TF `*_JOB_ID` names** (and notebook `JobID` wiring) from **Databricks job name** + **pipeline job id** + those inputs.

| Field | Value |
| --- | --- |
| `LOCATION` / S3 URI _(target)_ | `s3://hh-us-dev-dataplatform-us-east-1/adp/patient_vaccines/delta/patient_vaccine_profile_detail/` _(user)_ |
| Format | `delta` |
| Table type | `EXTERNAL` |
| Partition keys | `plan_year`, `market`, `batch_id` |
| **Source schema id** _(reads)_ | `hh_us_dev_temp.claims` + `hh_us_dev_adp.patient_vaccines` _(user — list all read scopes)_ |
| **Target schema id** _(write)_ | `hh_us_dev_adp.patient_vaccines` _(user)_ |
| **Batch identity** | `BatchID` + `plan_year` partitions; must align with Notebook 1 when joining _(user)_ |
| **ETL** Databricks job + Airflow / TF vars | **Agent-generated** — e.g. `DG_CLM_TRANS_ADP_PATIENT_VACCINE_PROFILE_DETAILS_LOAD_JOB_ID` |
| **External** table / location registration job id | `J910022` _(user)_ |
| **Schema / UC** registration job id | `J880305` _(user — optional platform job)_ |
| Storage credential / external location name | `cred_hh_us_dev_adp_patient_vaccines_s3` _(user)_ |

**Write mode**

- `append`

**Transformation logic**

**Eligibility and cohorting**

- Keep only members present in Notebook 1 output with non-null `VACCINE` and `MARKET` aligned to BRMS taxonomy.
- Apply plan-year window: include claims with `service_date` in `[plan_year_start, plan_year_end]` from params; exclude retroactive adjustments when `adjustment_ind = 'Y'` unless `include_adjustments=true`.
- Minimum observation: require at least `min_observation_days` of history before first dose episode for cohort `COHORT in ('COMM','MEDICAID')`.

**BRMS dose rules (heavy)**

- For each patient-vaccine-market, order candidate claim events by `service_date`, then by claim line sequence within day.
- Merge BRMS `vw_brms_vaccine_dose_rules` on `vaccine_id`, `dose_number`, `market`, and optional `age_band` / `risk_group` keys when present in both sides.
- Enforce **minimum interval** between doses: `next_dose_earliest_date = prior_dose_date + min_interval_days` from BRMS; drop claim lines that fall inside forbidden gap unless `allow_accelerated_schedule` and BRMS `accelerated_allowed_flag = 1`.
- Enforce **maximum gap** (lookback): if gap from prior dose exceeds `max_gap_days`, start a **new dose series** (increment `dose_series_id`); reset `dose_number` within series per BRMS series rules.
- Cross-product vaccines: when BRMS indicates combination mapping, attribute dose to primary `vaccine_id` for ACIP ordering and set `component_vaccine_ids` array from rule metadata JSON.
- Invalid sequences: if a dose number appears without prior required dose per BRMS `prerequisite_dose_numbers`, flag `dose_sequence_flag = 'INVALID'` and exclude from `DOSE_RECEIVED` numerator unless `lenient_sequence_mode=true`.

**Derived clinical / ops fields**

- `DOSE_NUMBER`, `DOSE_RECEIVED` (0/1 per BRMS numerator definition), `TIME_TO_DOSE` days from prior dose in same series.
- Provider attribution: `administering_npi`, `billing_npi`, `place_of_service`; prefer administering when non-null else billing.
- Split-window logic for rolling 12m: compute `rolling_12m_start` / `rolling_12m_end` from anchor `as_of_date` param for snapshot tables.

**Quality and audit**

- Join to reference `vw_dim_calendar` for business-day adjustments on interval checks when `use_business_days_for_intervals=true`.
- Write audit columns: `rule_version_applied`, `dose_series_id`, `brms_match_key`, `exclusion_reason` (nullable enum).
- Standard wrapper: read params → merge rules → append to target → row counts to metadata → `OPTIMIZE` / `VACUUM` on partition keys `plan_year`, `market`.

**Parameters**

| Parameter | Example / default | Notes |
| --- | --- | --- |
| `BatchID` | `2026051301` | Must align with Notebook 1 batch for joinable run |
| `BatchRunID` | Airflow `run_id` | |
| `plan_year` | `2026` | Drives plan-year filter and target partition |
| `plan_year_start` | `2026-01-01` | Inclusive |
| `plan_year_end` | `2026-12-31` | Inclusive |
| `rules_version` | `2026.03.01` | BRMS view version; fail job if view max(version) < this |
| `min_observation_days` | `30` | Eligibility for first dose |
| `max_gap_days` | `120` | New dose series after gap |
| `include_adjustments` | `false` | Include adjustment claims |
| `allow_accelerated_schedule` | `false` | BRMS accelerated path |
| `lenient_sequence_mode` | `false` | Softer invalid-sequence handling for QA only |
| `use_business_days_for_intervals` | `true` | Interval math on business days |
| `as_of_date` | `2026-05-13` | Anchor for rolling windows |

_(No `JobID` in LLD — agent generates notebook widget + DAG/TF `*_JOB_ID` names from **Databricks job name** + **pipeline job id** + **BatchID** + **source/target schema ids** + **target `LOCATION`**.)_

---

## Out of scope for codegen _(optional)_

- One-off historical backfill before `plan_year_start` for closed book years.
- Manual publication of new BRMS rows in source systems (assumed done before this job runs).
