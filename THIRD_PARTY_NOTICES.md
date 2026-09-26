# Third-party notices

antipasta is MIT licensed (see [LICENSE](LICENSE)). This file lists the third-party software it redistributes and the software it depends on at runtime.

## Bundled in the package and in generated reports

### d3 7.9.0

- Source: https://d3js.org/d3.v7.min.js (https://github.com/d3/d3)
- Where: `src/antipasta/report/assets/vendor/d3.v7.min.js`, inlined verbatim into every HTML report that `antipasta --html` writes
- License: ISC

```
Copyright 2010-2023 Mike Bostock

Permission to use, copy, modify, and/or distribute this software for any purpose
with or without fee is hereby granted, provided that the above copyright notice
and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH
REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND
FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT,
INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS
OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER
TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF
THIS SOFTWARE.
```

No other third-party code is copied into this repository or the wheel.

## Runtime dependencies

These are installed from PyPI alongside antipasta, not bundled; each ships its own license text in its distribution.

| Package | Role in antipasta | License |
| --- | --- | --- |
| [radon](https://github.com/rubik/radon) | Python cyclomatic complexity, Halstead, maintainability index, line counts | MIT |
| [complexipy](https://github.com/rohaquinlop/complexipy) | Python cognitive complexity | MIT |
| [lizard](https://github.com/terryyin/lizard) | JavaScript and TypeScript cyclomatic complexity and line counts | MIT |
| [tree-sitter](https://github.com/tree-sitter/py-tree-sitter) | Parser runtime for the JavaScript and TypeScript structural rows | MIT |
| [tree-sitter-javascript](https://github.com/tree-sitter/tree-sitter-javascript) | JavaScript and JSX grammar | MIT |
| [tree-sitter-typescript](https://github.com/tree-sitter/tree-sitter-typescript) | TypeScript and TSX grammars | MIT |
| [pydry-cli](https://github.com/hesreallyhim/pydry) | Duplication detection | MIT |
| [pydantic](https://github.com/pydantic/pydantic) | Configuration model and validation | MIT |
| [PyYAML](https://pyyaml.org/) | Configuration files | MIT |
| [pathspec](https://github.com/cpburnz/python-pathspec) | gitignore-style exclusion patterns | MPL-2.0 |
| [click](https://github.com/pallets/click) | Command line | BSD-3-Clause |

Metric definitions follow published work rather than copied code: cognitive complexity as specified by SonarSource, the maintainability index as implemented by radon, LCOM4 and Robert C. Martin's package metrics as described in the literature; see [docs/metrics-design.md](docs/metrics-design.md).
