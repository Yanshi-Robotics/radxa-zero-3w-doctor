# Agent interface

Use this repository to inspect a Radxa ZERO 3W with 2 GB RAM, no eMMC and a pre-soldered 40-pin header. Run on the target board with the owner's authorization. Do not power, flash, reconfigure or stress-test a device as part of this check.

```sh
python3 -I -B doctor.py --json
```

Append `--sku PART_NUMBER` only when the user supplied the actual package part number. Never infer it from the expected product. Omit serial numbers. Do not use sudo. The program needs no network, package installation or model access.

## Output contract v1

Capture stdout and exit status even on nonzero exits. Parse exactly one JSON object. Check `schema_version == 1`, `exit_code` against the process status, and `authenticity == "unverified"`. Treat a parse error, unsupported schema, missing required check or inconsistent exit as a tool error. An invalid CLI invocation can also exit 2 with usage on stderr and no JSON.

| verdict | Exit | Action |
|---|---|---|
| `consistent` | 0 | Report consistency with the visible specification. Request physical inspection. |
| `mismatch` | 1 | List all conflicting evidence and ask for a trusted image and label check. |
| `inconclusive` | 2 | Identify missing or inconsistent evidence. Check the execution host, image and drivers. |

`tool_version` and `target` describe the check. `checks` contains `board`, `cpu`, `memory`, `storage`, `wifi` and optionally `label`. Each provides `status`, a machine-readable `reason` and a bounded `observed` object. Memory values `dt_bytes` and `memtotal_bytes` are bytes or null. `gib` is present only when both readings support one capacity class. Report missing data as unknown. A mismatch takes precedence over missing evidence.

Always surface `manual_checks`. A label match is user-supplied evidence. Software cannot prove physical header soldering, an empty eMMC footprint, provenance, or fitness for use. Never auto-accept a board, claim it is genuine or counterfeit, or silently retry with elevated access.

## Development

Run `python3 -B -m unittest discover -s tests` from the repository root. Keep the standalone script dependency-free. Keep tests synthetic and avoid collecting identifiers. Update this contract and the README when changing results.
