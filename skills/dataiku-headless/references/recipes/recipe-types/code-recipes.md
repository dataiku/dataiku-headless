---
name: code-recipes
description: Interpret Dataiku Code recipes and gather context for Cobuild.
---

# Code Recipes

Use this reference when inspecting an existing Code recipe, when Cobuild proposes one, or when the user requests code. Leave recipe selection to Cobuild within the user's requirements and verified constraints. If specifying a type, prefer a visual recipe unless the user requests code. For migrations, follow the [visual-only rule](../../migrations.md#visual-only-rule).

| Type | Purpose |
| --- | --- |
| `python` | Python transformation. |
| `r` | R transformation. |
| `sql_query` | Single-statement SQL transformation. |
| `sql_script` | Multi-statement SQL workflow. |
| `pyspark` | Python Spark work. |
| `spark_scala` | Scala Spark work. |
| `spark_sql_query` | Spark SQL work. |
| `shell` | Explicit shell workflow. |

## Selection Notes

- Inspect existing code before requesting a change to an existing Code recipe.
- Select a code environment from discovered names only when explicit environment selection is needed.
- Use project-library context when the recipe depends on shared source files.
- For SQL, inspect dataset and storage context before describing the intended query behavior.
