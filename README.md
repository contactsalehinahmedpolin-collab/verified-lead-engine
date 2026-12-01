# Verified Lead Engine

Multi-stage B2B lead sourcing, deduplication, domain catch-all probing, and runway buffer controller built in Python.

## Core Modules

- **`main.py`**: CLI controller displaying daily niche targets, ready-lead runway buffer, and staging pipeline.
- **`verifier.py`**: Candidate verification & catch-all domain probing to protect sender reputation.
- **`dedupe.py`**: Fast cross-campaign domain & contact deduplication index.
- **`validator.py`**: Strict row schema and LinkedIn note length/hygiene validation.
- **`storage.py`**: Safe staging writes, live appends, and daily operational summaries.
- **`config.py`**: Weekday niche rotation, inbox pacing targets, and buffer runway math.

## Quickstart

```bash
python3 main.py --status
```

## License

MIT © Salehin Ahmed Polin
