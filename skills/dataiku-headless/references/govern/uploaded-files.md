---
name: govern-uploaded-files
description: Upload evidence to an artifact field and download a stored file.
---

# Uploaded files

Use an uploaded file when reviewers need a document, such as a validation report.
[Govern field types](https://doc.dataiku.com/dss/latest/governance/blueprint-designer/blueprint-version-design.html)

Use `upload_file` with the local path. Put the returned file ID in the artifact's
upload field with `update_artifact_fields`, then read the field back to verify
the reference. For a download, give `download_uploaded_file` an explicit
destination on the host running the stdio server. Check the returned byte count
and SHA-256 if verifying a transfer. Set `overwrite: true` only to replace an existing destination. Use `get_uploaded_file` for metadata and
`delete_uploaded_file` to remove the stored file.
