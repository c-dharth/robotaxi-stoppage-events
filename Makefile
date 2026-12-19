PY ?= python3
export PYTHONPATH := src

.PHONY: all audit figures paper test clean

all: audit figures paper

audit:
	$(PY) -m cpuc_audit.cli --raw data/raw --out outputs

figures:
	$(PY) -m cpuc_audit.figures --out outputs

paper:
	$(PY) paper/make_numbers.py > /dev/null
	cd paper && pdflatex -interaction=nonstopmode -halt-on-error main.tex > /dev/null \
	         && pdflatex -interaction=nonstopmode -halt-on-error main.tex > /dev/null
	@echo "paper/main.pdf"

test:
	$(PY) -m pytest -q tests

clean:
	rm -f src/cpuc_audit/csvscan paper/*.aux paper/*.log paper/*.out
