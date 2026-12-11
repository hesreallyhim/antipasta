# Dogfooding: how antipasta reads its own source

`.antipasta.yaml` at the repository root is the project configuration used by `make report` and its aliases `make self-check` and `make metrics`. The report never fails the build; the thresholds below decide what the table marks as over. This page records why it looks the way it does, so the file itself can stay a plain configuration.

## Gates in force

- Per-function cyclomatic and cognitive complexity are gated. Both align with the house style: composing small methods drives both toward zero.
- Halstead difficulty is gated. It is roughly size-independent (it measures vocabulary reuse), so it does not fight extraction.
- A per-file `lines_of_code` cap of 1000 is gated. The owner cares about file length directly, so the gate names it directly.

## Metrics kept informational

File-level Halstead volume and effort are computed and shown but carry no threshold. Both grow with file size and can penalize extracting well-named helpers within a file. The project gates file length explicitly instead.

The maintainability index has been retired from extraction, configuration and presentation. Its composite score added little actionable information beyond the size and complexity measurements already available, and its scale was easily mistaken for a quality percentage. The Maintainability category still contains individual measurements such as comment density, markers and duplication; no replacement index has been introduced.

## Adoption policy

Dogfooding never blocks implementation. New metrics land informational first and are promoted to gates only after they have been observed on this repository for a while.

## Known units over threshold

None at present: `venv/bin/antipasta src/antipasta --quiet` reports `TOTAL 0`. The rule is that a change adds none.

## A lizard quirk in the dashboard JavaScript

The dashboard's JavaScript files are analyzed by lizard for the cyclomatic gate. Lizard's JavaScript reader treats a `<` that directly follows a ternary `:` as the start of a generic type and can then swallow the following functions into one, which shows up as a single function with a spurious complexity in the twenties. If a JavaScript edit produces an unexpected unit over threshold, check for `: x < y ? ...` and reorder the comparison.
