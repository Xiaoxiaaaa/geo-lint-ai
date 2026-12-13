"""Regenerate tests/fixtures/long_doc_with_code.html (deterministic)."""

from pathlib import Path

PARA = (
    "The ingestion service reads events from the queue, validates the schema and writes "
    "them to the warehouse in batches of 500 rows. Each batch is retried up to 3 times "
    "with exponential backoff before it is moved to the dead-letter queue for review."
)
ORPHAN = (
    "It also keeps a checksum of every batch so that replays are idempotent. This means "
    "operators can re-run a whole day of traffic without creating duplicate rows."
)


def section(i: int, n: int = 6) -> str:
    return f"<h2>Stage {i}</h2>\n" + "\n".join(
        f"<p>{PARA if j % 2 == 0 else ORPHAN}</p>" for j in range(n)
    )


code = "\n".join(
    f'def step_{i}(batch):\n    """Process stage {i} of the pipeline."""\n'
    f"    rows = [normalise(r) for r in batch if r.get('stage') == {i}]\n"
    f"    return write_rows(rows, table='events_{i}')\n"
    for i in range(40)
)
rows = "\n".join(
    f"<tr><td>events_{i}</td><td>{1000 * (i + 1)}</td><td>{(i % 7) + 1} days</td>"
    "<td>partitioned by day, clustered by customer id and event type</td></tr>"
    for i in range(60)
)
html = f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>Pipeline reference | Acme Docs</title></head>
<body>
<main>
<article>
<h1>Pipeline reference</h1>
<p>This page documents the event pipeline end to end: stages, the reference implementation and the tables it writes.</p>
{section(1)}
<p>The reference implementation of every stage is shown below.</p>
<pre><code class="language-python">{code}</code></pre>
{section(2)}
<h2>Tables</h2>
<table>
<thead><tr><th>Table</th><th>Rows per day</th><th>Retention</th><th>Layout</th></tr></thead>
<tbody>
{rows}
</tbody>
</table>
{section(3)}
{section(4, 24)}
</article>
</main>
</body>
</html>
"""
out = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "long_doc_with_code.html"
out.write_text(html, encoding="utf-8")
print(f"wrote {out}")
