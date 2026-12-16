"""Reject inconsistent option combinations before anything is written."""

import re
import sys

slug = "{{ cookiecutter.project_slug }}"
prefix = "{{ cookiecutter.resource_prefix }}"
auth = "{{ cookiecutter.auth }}"
use_entra = "{{ cookiecutter.use_entra }}"
use_claveunica = "{{ cookiecutter.use_claveunica }}"
use_google = "{{ cookiecutter.use_google }}"

errors = []
if not re.fullmatch(r"[a-z][a-z0-9-]*", slug):
    errors.append(f"project_slug {slug!r}: lowercase letters, digits and '-' only")
if not re.fullmatch(r"[a-z][a-z0-9-]{0,11}", prefix):
    errors.append(f"resource_prefix {prefix!r}: max 12 chars, lowercase, digits, '-'")
for port_name, port in (
    ("backend_port", "{{ cookiecutter.backend_port }}"),
    ("frontend_port", "{{ cookiecutter.frontend_port }}"),
    ("db_port", "{{ cookiecutter.db_port }}"),
    ("mail_port", "{{ cookiecutter.mail_port }}"),
):
    if not port.isdigit() or not 1024 < int(port) < 65536:
        errors.append(f"{port_name} {port!r}: must be a port number above 1024")
if auth == "none" and "yes" in (use_entra, use_claveunica, use_google):
    errors.append("use_entra / use_google / use_claveunica sign users in: they need auth=password")

if errors:
    print("cookiecutter: invalid options:\n  " + "\n  ".join(errors), file=sys.stderr)
    sys.exit(1)
