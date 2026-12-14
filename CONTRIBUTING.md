# Contributing to Leads Hunter Skill

Contributions are welcome! Whether you want to add new regional platform fingerprints, support another LLM coding agent in the universal installer, improve documentation, or add tests, please keep these principles in mind:

## Guiding Principles

1. **Zero external runtime dependencies**: Keep `skills/leads-hunter/scripts/` on the Python 3.10+ standard library and keep installers dependency-free.
2. **Zero personal data or secrets**: Never include real API keys, personal domains, private client lists, or real customer contact data in PRs, fixtures, or examples.
3. **Strict ToS & privacy compliance**: Do not add scrapers for Google Maps web pages, logged-in social networks, or automated bulk outreach senders.
4. **Verify everything locally**: Run the full test suite before submitting a pull request:
   ```bash
   python -m unittest discover -s tests -v
   ```

## Common Ways to Contribute

- **Platform fingerprints**: Add verified booking, delivery, CMS, or payment patterns in `skills/leads-hunter/scripts/engine/platforms.py` with unit tests in `tests/test_engine.py`.
- **LLM installer targets**: Add new agent skill paths to both `install.py` and `scripts/install.mjs`, update `README.md`, and add coverage in `tests/test_installer.py`.
- **Scoring or route improvements**: Keep all scoring rules deterministic, explainable, and capped at `0–100`.
