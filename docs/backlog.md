# Workroom Agent backlog

## Rendering

- The fallback Qt window still uses software rendering. When updating PySide6, run `tests/qt_vram_runner.py --backend auto` to check for the leak present in 6.10.3 and 6.12.0.

## History import

- Subagent steps in `history.jsonl` are written to the shared log without an owner ID. On import, those steps appear in order in the main stream. To show them in their own tab, the engine must record the subagent ID.

## Interface

- Python errors are translated using the `errors` section of the dictionaries. New messages appear in English until they are added there.
- Image attachments in the message field.
