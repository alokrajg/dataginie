# DataGenie CodeGen — coding standards (MVP)

Rules the codegen agent and human reviewers should follow for generated artifacts.

## General

- Match existing repo layout: `src/databricks_notebook/`, `src/config/metadata_json/`, `src/dag/*_dag.dir/`, `db/resources/<domain>/`, `iaac/services/databricks_resources/`.
- Prefer explicit names over abbreviations; use the **Databricks job name** from the LLD for file and symbol naming.
- Do not commit secrets, tokens, or connection strings into notebooks, JSON, or Terraform.

## PySpark notebooks

- Use the standard pipeline wrapper (widget params → metadata → truncate/process → audit → save → OPTIMIZE / VACUUM) consistent with `common_functions.py` / LOT patterns in the indexed repo.
- Parameterize catalog/schema via widgets or config — avoid hard-coded prod catalogs in generated code.
- Log BEGIN/SUCCESS/FAILURE with job metadata as in reference notebooks.

## JSON metadata

- Include every widget / job parameter documented in the LLD.
- Keep stable keys; align with existing `metadata_json` examples from RAG.

## DDL (Liquibase)

- Align columns and partitions with the LLD **Target table schema** and **Target physical** `LOCATION` / external table definition.
- One changeSet per logical step where that matches repo convention.

## Terraform (`databricks_resources`)

- Append one `module` block per notebook to `main.tf` and declare variables in `variable.tf` — never standalone `job_*.tf` files for this service.
- ETL **Airflow / TF `*_JOB_ID` variable names** are **agent-generated** from job name + pipeline id + user-supplied schema ids, batch identity, and target `LOCATION`; do not hard-code numeric Databricks catalog ids in the LLD.

## Airflow DAG

- Generate the DAG **after** all notebooks exist; wire `DatabricksRunNowOperator` with `var.value.<JOB>_JOB_ID` patterns consistent with examples.
- Do not require `JobID` in LLD parameters; inject only if the notebook template requires it.

## Tests

- Generated tests are skeletons; assert imports and smoke structure — full coverage is human-owned for MVP.
