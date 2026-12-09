## v0.11.0 (2026-12-09)

### Feat

- **agent-management**: discover agents across connected platforms, track agent metrics, and set risk ratings (#239)
- **govern**: manage governance documentation, workflows, risk, and sign-offs for Dataiku projects, models, and agents (#174)
- **cobuild**: select Dataiku Agent Skills for Cobuild messages and choose the intelligence level (#244)
- **tags**: inspect global tags (#237)
- **cobuild**: allow scoped managed-folder file edits (#243)

### Fix

- **setup**: simplify uv and package installation

### Dependencies

- **dataiku-api-client**: update the Dataiku Python API client from 14.7.2 to 15.3.0. Dataiku instances running 14.7.0+ remain supported and do not require upgrading; some Headless functionality requires newer instance versions.

## v0.10.0 (2026-11-24)

### Feat

- **api-services**: create real-time API services from ML models, SQL queries, Python functions, and more (#220)
- **project bundles**: create and publish project bundles from Design nodes (#215)
- **deployer**: deploy API services to API infrastructures and project bundles to Automation nodes (#194)
- **antigravity**: dedicated Antigravity plugin support (#225)
- **users**: expose optional login and session activity (#221)
- **cobuild**: return links to Dataiku objects back to the user (#218)
- **macros**: discover and run project macros
- **runtime**: support Python 3.15 (#223)

### Fix

- **setup**: sort instance manager names alphabetically (#219)
- **datasets**: keep dataset analysis in Dataiku by default (#224)

## v0.9.0 (2026-11-05)

### Feat

- **setup**: manage saved instance connections (#199)
- **plugins**: install from Git and manage plugin code environments (#193)
- **tools**: enforce instance-type policies (#179)
- **plugins**: support GitHub Copilot CLI (#198)

### Fix

- **tls**: trust operating system certificate authorities (#204)
- **datasets**: recompute metrics before reading them (#205)
- **plugins**: shorten Claude Code plugin and tool names for Bedrock; reinstall with `/plugin install headless@dataiku` (#201, #207)

## v0.8.0 (2026-10-08)

### Feat

- add instance types (#176)
- **auth**: support Code Studio API ticket authentication (#171)

### Fix

- **auth**: tag SDK requests with headless application header (#172)

## v0.7.0 (2026-09-30)

### Feat

- **plugins**: add Cursor-native manifest (#164)
- **projects**: support Cobuild instructions in project settings (#162)
- **coco**: added plugin.json for coco support (#160)
- **tools**: configure container execution settings (#140)

### Fix

- **libraries**: place Python source under /python/ by convention (#161)

## v0.6.0 (2026-09-21)

### Feat

- **mcp**: add HTTP JWT delegation (#125)
- **plugins**: manage installed instance plugins (#138)
- **tools**: add titles, intent descriptions, and annotations to inspection, data, admin, and execution tools (#146–#149)
- **jobs**: add abort_job tool to stop a running Dataiku job (#144)
- **cobuild**: add tool titles, intent descriptions, and annotations (#139)
- **setup**: warm the uv runtime before first server launch (#136)
- **cobuild**: return the project UI URL in Cobuild payloads (#133)

### Fix

- **plugins**: support Claude-hosted uploads (#153)
- **onboarding**: handle "discovered" but bad credentials better (#143)
- **cobuild**: add the trailing slash to the project Flow URL (#145)

## v0.5.0 (2026-09-02)

### Feat

- **instances**: report the active Dataiku instance version (#135)

## v0.4.0 (2026-08-26)

### Feat

- **plugins**: add agent-assisted setup (#129)
- add project settings tools (#123)
- **code-envs**: filter environments by packages (#119)

### Fix

- redact encoded connection keys (#121)
- preserve existing upload datasets (#107)

## v0.3.0 (2026-08-19)

## v0.2.0 (2026-06-09)

### Feat

- **packaging**: publish as dataiku-headless bundling server, skills, and docs
- **mcp**: reconcile compaction stack #161–#165 onto main (lossless tool-result trimming) (#169)
- **flow**: emit get_flow_items as [ref, type] pairs (lossless) (#160)
- **recipes**: omit engineParams from get_recipe_settings by default (#159)
- **datasets**: compact get_dataset_profile (top-N arrays + compact JSON) (#157)
- **datasets**: columnar get_dataset_sample + lower default n_rows (#156)
- **datasets**: add include_schema opt-out to create_upload_dataset
- **join,datasets**: H2 FULL OUTER trap + sticky-bigint inference
- **recipes/prepare**: add MultiColumnFold + removeFoldedColumns param
- **recipes/prepare**: add MultiColumnByPrefixFold processor reference
- **recipes,datasets**: gotchas surfaced by migration testing
- **data-collections**: list collections and their objects
- **cross-project-sharing**: surface required permissions on forbidden
- **cross-project-sharing**: expose_objects tools as a dedicated module
- **jobs**: surface recipe_name and outputs per job activity
- **kb**: add delete_knowledge_bank tool
- **webapps**: add delete_webapp MCP tool and update skill docs

### Fix

- **mcp**: remove conflict markers shipped to main in datasets.py (#168)
- **datasets**: require upload connection
- **datasets**: correct create_upload_dataset connection docs (required)
- **ml**: honor full_reguess when target/prediction_type unchanged
- enable create_recipe for NLP recipe types (summarization, classification)
- **agents**: enforce build-run-inspect loop for dependent recipes
- **prepare**: quote numval column in flag formula example
- **prepare**: always quote column names in val/strval/numval examples
- **recipes**: support sql_query recipe code read/write/create
- **ml**: skip mltask.guess() no-ops and respect mutual exclusivity

### Refactor

- **mcp**: compact JSON for all tool results (shared compact_json helper) (#158)
- **datasets**: drop sticky-bigint bullet (Excel-specific, not general)
- **recipes**: trim gotcha clauses to rule-only
- **recipes**: PR140 review feedback — relocate/tighten gotchas
- **recipes,datasets**: caveman style — drop autodiscoverable + prose
- **cross-project-sharing**: rename expose/unexpose to share/unshare
- **cross-project-sharing**: drop item validation, document constraint in skill
- **cross-project-sharing**: simplify expose/unexpose to single target_project
