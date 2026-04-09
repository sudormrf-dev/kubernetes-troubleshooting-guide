# Contributing to kubernetes-troubleshooting-guide

Thank you for helping make Kubernetes on-call less painful!

## Ways to Contribute

- **Add a new crash cause pattern** to `diagnosis_script.py`
- **Write a new guide** for a Kubernetes issue not yet covered
- **Add kubectl commands** to the cheatsheet
- **Improve test coverage** — mocked kubectl tests especially welcome
- **Share a war story** — real-world incident analyses in guide markdown files

## Development Setup

```bash
git clone https://github.com/YOUR_USERNAME/kubernetes-troubleshooting-guide
cd kubernetes-troubleshooting-guide
pip install -r requirements.txt
```

## Code Standards

- Python 3.11+ with `from __future__ import annotations`
- Full type hints on all public functions
- Docstrings on all classes and public methods
- No shell injection: use `subprocess` with `shell=False` and `shlex.split()`
- All subprocess calls injectable via parameters for testability

## Running Checks

```bash
ruff check .          # linting
mypy guides/ scripts/ # type checking
bandit -r guides/ scripts/ -ll  # security scan
pytest --cov=guides --cov=scripts -q  # tests
```

All four checks must pass before submitting a PR.

## Pull Request Process

1. Fork the repository
2. Create a branch: `git checkout -b feat/your-feature`
3. Make your changes with tests
4. Run all checks (see above)
5. Open a PR with a clear description of what problem it solves

## Reporting Issues

Open a GitHub issue with:
- Kubernetes version
- The exact error you saw
- What you expected vs what happened
- kubectl output if relevant (redact sensitive data)
