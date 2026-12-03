# Diagrams

All cloud diagrams of Delivery 4 and of the prototype are drawn with the official AWS Architecture
Icons ([`icons/`](icons/README.md)) by one script, so they stay consistent and can be regenerated:

```bash
pip install matplotlib
python3 delivery_4/diagrams/render_diagrams.py              # every diagram, English and Spanish
python3 delivery_4/diagrams/render_diagrams.py prototype_slice
```

| File | Shows | Used in |
|---|---|---|
| `prototype_slice.png` | The 42 Terraform resources of the slice on Floci, plus the PostgreSQL and receiver containers | D4 report §2, prototype report, docs §2.4, README, presentation |
| `revised_architecture.png` | Revised production cell (us-east-1, 3 AZs) with the Delivery 4 changes highlighted | D4 report §6, prototype report, docs §2.2 |
| `d3_to_prototype.png` | How each D3 component was replaced in the prototype (ADR-D4-01…05) | prototype report, docs §2.3 |
| `sequence_sync.png` · `sequence_async.png` | Synchronous and asynchronous paths of a payment | prototype report, docs §2.5-2.6 |
| `setup_pipeline.png` | What `prototype/setup.sh` does | prototype report, docs §3.2 |
| `dashboard_architecture.png` | How the dashboard reaches Floci, PostgreSQL, jobs and evidence | prototype report, docs §6.2 |

`awsdraw.py` is the small renderer (icons, AWS group styles, arrows and sequence diagrams). Files
ending in `.es.png` are the Spanish copies used only by `docs/es/`. Orange boxes mark the changes
introduced by the Delivery 4 findings.
