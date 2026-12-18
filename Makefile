.PHONY: setup dev check test e2e check-arch vcr activate-feature verify-feature regress session-start session-end clean-check

PY ?= python

setup:
	uv sync || $(PY) -m pip install -r requirements.txt

dev:
	$(PY) manage.py start

check: check-arch test
	$(PY) -m compileall -q -x '(^|/)(\.?venv|node_modules|dist|__pycache__)(/|$)' .

test:
	$(PY) -m pytest -q || [ $$? -eq 5 ]

e2e:
	$(PY) -m pytest tests/e2e -q || [ $$? -eq 5 ]

check-arch:
	bash scripts/check-arch.sh

vcr:
	@$(PY) -c "import json; f=json.load(open('feature_list.json',encoding='utf-8'))['features']; p=sum(x['state']=='passing' for x in f); a=sum(x['state']=='active' for x in f); tot=p+a; print(f'VCR: {p}/{tot} ({(p/tot if tot else 1.0):.2f}) | passing={p}, active={a}, total={len(f)}')"

activate-feature:
	bash scripts/activate-feature.sh $(F)

verify-feature:
	bash scripts/verify-feature.sh $(F)

regress:
	bash scripts/regress.sh $(F)

session-start:
	bash scripts/session-trace.sh start "$(NOTE)"

session-end:
	bash scripts/session-trace.sh end "$(NOTE)"

clean-check:
	bash scripts/clean-state-check.sh .
