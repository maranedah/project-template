# project-template (cookiecutter) — maintainer guide

This repo is a cookiecutter template. The generated project's own guide is
`{{cookiecutter.project_slug}}/.claude/CLAUDE.md`; edit that one for rules that new
projects should carry.

## Rules for changing the template

1. Run `make test` before every commit. It bakes every profile in `tests/profiles.json`
   and runs each project's ruff, import-linter and unit tests.
2. Files are rendered with Jinja. A file that contains `{{`, `{%` or `{#` and needs no
   project value goes in `_copy_without_render` (`cookiecutter.json`). A file that needs
   both wraps the literal part in `{% raw %}…{% endraw %}`.
3. An optional layer lives in its own files where possible. List those paths in
   `LAYER_PATHS` (`hooks/post_gen_project.py`); the hook deletes them when the option is
   off. Shared files (settings, composition root, compose, `.env.example`,
   requirements, Makefile) use `{% if cookiecutter.<option> ... %}` blocks.
4. Generated code must pass with every combination: an `import` of a removed module
   inside a shared file must sit in the same `{% if %}` as the module.
5. Lessons from real projects go into the generated docs
   (`{{cookiecutter.project_slug}}/docs/`), not here.
