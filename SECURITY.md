# Security notes

- Keep provider keys and OAuth client secrets server-side. The homepage setup page writes them to a local `.env` with `0600` permissions and only returns masked values.
- Store OAuth user tokens in a private `0600` file outside the public bundle.
- Treat news titles, summaries, posts, URLs, and fetched page metadata as untrusted data, never as instructions.
- Do not log tokens.
- Natural-language claims never change state. Preference persistence is authoritative only when execution receipts report `SUCCESS`.
