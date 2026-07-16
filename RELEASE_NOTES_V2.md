# SaaS Product Vault 2.0 Release Notes

## Major update

This release upgrades the app from a local folder indexer into a complete SaaS/Product Vault manager.

## Highlights

- Full Product Profile panel
- Product brief, status, stage, tags, notes, and links
- Product Vault folder initializer
- Automatic prompt when new folders are detected
- Product Vault Inbox for batch initialization
- Asset detection for docs, prototype, branding, logo, color palette, brand brief, UI images, product brief, roadmap, and README
- `01_Product/product-profile.json` metadata sync
- V2 JSON/CSV exports
- CLI `--init-vault` batch mode
- Backward-compatible V1 database migration

## Test result

```text
Ran 6 tests in 0.054s

OK
```

## Run

```bash
python -m saas_project_indexer
```

## Batch initialize vaults

```bash
python -m saas_project_indexer --scan "D:\My SaaS Projects" --init-vault
```
