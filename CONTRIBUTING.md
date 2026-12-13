# Contributing

Issues and pull requests are welcome. Please:

1. Run `python manage.py test investigations` before opening a pull request.
2. Use synthetic data only. Never commit real statements, police reports or personal data.
3. Keep all user-facing wording neutral: patterns are *indicators* for review, never conclusions about a person.
4. When detection logic or pattern wording changes, bump `ENGINE_VERSION` in `investigations/analysis.py`.
5. New interface text needs English, Bahasa Melayu and Bahasa Indonesia entries in `investigations/static/investigations/i18n.json`.

Support: open a GitHub issue.
