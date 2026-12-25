# Contributing

Issues and pull requests are welcome. Please:

1. Run `python manage.py test investigations` before opening a pull request.
2. Use synthetic data only. Never commit real statements, police reports or personal data.
3. Keep all user-facing wording neutral: patterns are *indicators* for review, never conclusions about a person.
4. When detection logic or pattern wording changes, bump `ENGINE_VERSION` in `investigations/analysis.py`.
5. New interface text needs English, Bahasa Melayu and Bahasa Indonesia entries in `investigations/static/investigations/i18n.json`.

6. When a threshold or score changes, update `docs/parameters.md`.

## Maintenance

FORENSIA is maintained by Zahari Md Rodzi (Universiti Teknologi MARA). Changes are published as versioned releases and
every commit is tested on GitHub Actions. The MIT licence allows others to continue the project.

Support: open a GitHub issue.
