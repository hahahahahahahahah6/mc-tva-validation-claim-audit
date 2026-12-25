# MC TVA claim auditor

A static auditor comparing documentation claims with Python source evidence. It parses source without executing it and ignores fenced Markdown blocks. It recognizes the target module's validation functions, their import aliases, and appropriately named generic functions. Bare TVA and VAT number references are too broad to identify the subject, and French TVA is a different subject.

Install with `python3 -m pip install .`, then run:

```sh
mc-tva-validation-claim-audit audit PATH --json --verbose
```

Findings return exit status 1; clean audits return 0, and usage or I/O errors return 2. Use `--ignore ID` to suppress a finding and `--version` to display the version. Evidence confined to tests yields medium severity; production evidence yields high severity for a contradicted denial.

Runtime uses only the Python standard library and requires Python 3.9 or newer. Tests use `python3 -m unittest discover -s tests`; optional live checks require python-stdnum 2.2.
