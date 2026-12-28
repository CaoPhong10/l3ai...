# Python Code Review Checklist

Evaluate the target Python code across these five dimensions in priority order:

## 1. Security & Trust Boundaries (`BLOCKER`)
- Hardcoded API keys, tokens, passwords, or private URLs in source code.
- SQL string interpolation (`f"SELECT ... {user_input}"`) instead of parameterized queries (`?` / `%s`).
- Arbitrary code/command execution: `eval()`, `exec()`, `pickle.loads()` on untrusted bytes, or `subprocess.run(..., shell=True)` with external input.
- Path traversal when joining user-supplied filenames without `.resolve()` boundary checks.

## 2. Correctness & Data Integrity (`BLOCKER` / `MAJOR`)
- Mutable default arguments (`def add_item(item, bucket=[]):`).
- Off-by-one boundary errors, silent division-by-zero, or floating-point money math (`float` instead of `Decimal` / integer cents).
- Race conditions or shared mutable module-level state across requests.

## 3. Reliability & Error Handling (`MAJOR`)
- Bare `except:` or `except Exception: pass` swallowing `KeyboardInterrupt`, `SystemExit`, or root-cause tracebacks.
- Outbound network requests (`requests.get/post`, `httpx`, DB sockets) missing an explicit `timeout=...`.
- File handles or connections opened without a `with` context manager.

## 4. API Contract & Typing (`MINOR`)
- Public functions missing type annotations or returning inconsistent types (`dict | None | bool`).
- Mutating caller-owned input collections unexpectedly instead of returning a new value.

## 5. Maintainability (`NIT`)
- Dead code, shadowed built-ins (`id`, `list`, `dict`, `type`), or magic numbers lacking named constants.
