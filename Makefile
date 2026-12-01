PYTHON ?= python
ZIPNAME = Project_Phase_1_Uthayakumar.zip
FOLDER = $(notdir $(CURDIR))

.PHONY: data validate tables context pdf zip clean check

data:
	$(PYTHON) code/ingest_synthetic_data.py --raw data/_raw --out data/

validate:
	$(PYTHON) code/validate_data.py --data data/

tables:
	$(PYTHON) code/render_tables.py

context:
	$(PYTHON) code/export_gpt_context.py

pdf:
	$(PYTHON) code/build_analysis.py --out output/Analysis.pdf

check:
	$(PYTHON) -c "import sys; sys.path.insert(0,'code'); import state_schema, agent_contracts, router_stub, agents; print('ok')"

zip: pdf
	cd .. && zip -r "$(ZIPNAME)" "$(FOLDER)" \
		-x '*/.venv/*' '*/__pycache__/*' '*/.git/*' '*.pyc' '*/.DS_Store'

clean:
	find . -name __pycache__ -type d -exec rm -rf {} +
