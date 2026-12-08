.PHONY: install generate bronze warehouse quality phase0 phase1 all test clean

install:      ## install dependencies
	pip install -r requirements.txt

generate:     ## build synthetic raw CSVs (with injected DQ issues)
	python -m labflow.generate

bronze:       ## land raw CSVs into bronze Parquet, unchanged
	python -m labflow.bronze

warehouse:    ## build silver + contracts + gold, export to CSV/Parquet
	python -m labflow.warehouse

quality:      ## re-run the contract layer (quarantine + scorecard) on existing silver
	python -m labflow.quality

phase0: generate bronze          ## raw -> bronze
phase1: warehouse                ## bronze -> silver -> gold
all: generate bronze warehouse   ## run the whole pipeline

test:         ## run all tests
	python -m pytest -q

clean:        ## remove all generated data
	rm -rf data/raw/*.csv data/raw/*.json data/bronze/*.parquet \
	       data/silver/*.parquet data/gold/*.csv data/gold/*.parquet \
	       data/labflow.duckdb
