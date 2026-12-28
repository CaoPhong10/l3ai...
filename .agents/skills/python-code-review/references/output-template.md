# Code Review Output Template

Use this exact Markdown structure when delivering a review:

```markdown
## Code Review Summary — `<filename>`
- **Static Pre-Scan**: `<N>` automated findings verified
- **Verdict**: `APPROVE` | `COMMENT` | `REQUEST_CHANGES`

### Findings (Ordered by Severity)

1. **[BLOCKER | MAJOR | MINOR | NIT]** `L<line>` — <Short title>
   - **Impact**: <Why this fails or creates risk in production>
   - **Fix**:
     ```python
     # minimal corrected snippet
     ```

### Positive Observations
- <1-2 concise strengths worth keeping>
```

**Verdict Rules**:
- `REQUEST_CHANGES`: Any `BLOCKER` or `MAJOR` finding exists.
- `COMMENT`: Only `MINOR` or `NIT` findings exist.
- `APPROVE`: Zero actionable defects found.
