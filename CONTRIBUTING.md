# Contributing to VoxtraML

Thank you for your interest in improving **VoxtraML**!

## Guiding Principles

1. **Vendor-neutral & open**: VoxtraML is an intermediate representation (IR) shared between TTS systems, audio aligners, singing analyzers, and 2D/3D animation rigs. Features must not hard-code proprietary engine internals.
2. **Bidirectional by design**: Every addition should consider both `descriptive` (captured from audio) and `prescriptive` (generated for synthesis) workflows.
3. **Strict schema + semantic invariants**: Any change to `SPECIFICATION.md` must stay 100% synchronized with `schema/voxtraml-1.0.xsd` and `tools/validate_voxtraml.py`.
4. **Unix-composable tooling**: Reference CLI tools should read/write XML via `stdin`/`stdout`, send diagnostics to `stderr`, and follow the exit-code contract in `docs/UNIX_CLI_AND_AI_TOOLING.md`.

## Proposing Changes

1. Open an issue describing the use case (e.g., new curve type, viseme mapping table, or CLI tool).
2. Update `SPECIFICATION.md`, `schema/voxtraml-1.0.xsd`, and `tools/validate_voxtraml.py` together.
3. Add or update an example in `examples/` demonstrating the feature.
4. Run the validator on all examples before opening a pull request:

```bash
python3 tools/validate_voxtraml.py examples/*.voxtraml
```

## Versioning

VoxtraML follows Semantic Versioning for the specification and XML namespace:
- Minor/patch clarifications that do not break existing valid documents remain under `https://voxtraml.org/ns/1.0`.
- Breaking schema changes increment the major version and namespace URI.
