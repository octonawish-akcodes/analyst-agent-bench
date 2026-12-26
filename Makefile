PY ?= .venv/bin/python
setup:   ; uv venv --python 3.12 .venv && uv pip install --python $(PY) -e ".[dev]"
build:   ; $(PY) -m bench build
test:    ; $(PY) -m pytest -q
oracle:  ; $(PY) -m bench eval --variant oracle --label oracle
# needs ANTHROPIC_API_KEY. Runs both prompt variants so the report shows what the semantic layer is worth.
eval:    ; $(PY) -m bench eval --variant schema --label schema && $(PY) -m bench eval --variant semantic --label semantic
report:  ; $(PY) -m bench report && open site/report.html
serve:   ; $(PY) -m bench serve
