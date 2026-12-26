# The multi-agent-loop course creator on Microsoft Agent Framework, generated from the YAML specs of
# multi-agent-loop-agents-cli: specs/ -> build/, on Microsoft Foundry and Azure Container Apps.

TRIALS ?= 1
RUNS ?= 5
TARGET ?= local
FROM ?=
PROMPT ?= Create a course about the history of coffee.

LOOPGEN := python3 -m loopgen

.PHONY: all help sync lock install lint test test-image check plan diff generate foundry up up-docker ask eval apply measure destroy clean

all: help

help:
	@echo "make sync        copy specs/ from multi-agent-loop-agents-cli (FROM=../checkout for a local one)"
	@echo "make plan        what generate would change"
	@echo "make diff        plan, with a unified diff of every changed file"
	@echo "make generate    specs/ -> build/"
	@echo "make up-docker   run the four agents on 8501-8504 in their containers"
	@echo "make up          the same with python3"
	@echo "make ask         one prompt through the orchestrator (PROMPT=... TARGET=local|azure)"
	@echo "make eval        the specs' eval cases on each leaf (TRIALS=n)"
	@echo "make foundry     create the Foundry project and model deployment in maf.yaml (az login)"
	@echo "make apply       the four agents on Azure Container Apps; only this machine's IP may call them"
	@echo "make measure     four topics through the orchestrator (RUNS=n TARGET=local|azure)"
	@echo "make destroy     delete what apply made; the Foundry project stays"
	@echo "make install     what loopgen, make up and the tests need, into python3"
	@echo "make lock        resolve loopgen/template/requirements.txt again (needs uv)"
	@echo "make lint        ruff"
	@echo "make test        offline: renderer, and the pipeline over A2A with a scripted model"
	@echo "make test-image  the pipeline tests inside the image, on its pinned packages"
	@echo "make check       lint, test, specs/ matches its lock, build/ matches specs/"

sync:
	$(LOOPGEN) sync $(if $(FROM),--from $(FROM))

lock:
	cd loopgen/template && uv pip compile -q --upgrade --prerelease=if-necessary-or-explicit --python-version 3.14 --no-header --no-annotate requirements.in -o requirements.txt

install:
	python3 -m pip install --pre pyyaml -r loopgen/template/requirements.in

lint:
	ruff check .
	ruff format --check .
	@echo "lint OK"

test:
	python3 -m unittest discover -s tests -t .
	@echo "test OK"

test-image: generate
	docker build -q -t loopgen-maf-azure-test build/researcher
	docker run --rm -v $(CURDIR):/repo:ro -w /repo -e PYTHONDONTWRITEBYTECODE=1 loopgen-maf-azure-test python3 -m unittest tests.test_pipeline tests.test_leaf

check: lint test
	$(LOOPGEN) check

plan:
	$(LOOPGEN) plan

diff:
	$(LOOPGEN) plan --diff

generate:
	$(LOOPGEN) generate

up:
	$(LOOPGEN) up

up-docker:
	$(LOOPGEN) up --docker

ask:
	$(LOOPGEN) ask --target $(TARGET) "$(PROMPT)"

eval:
	$(LOOPGEN) eval --trials $(TRIALS)

foundry:
	$(LOOPGEN) foundry

apply:
	$(LOOPGEN) apply

measure:
	$(LOOPGEN) measure --target $(TARGET) --runs $(RUNS)

destroy:
	$(LOOPGEN) destroy

clean:
	rm -rf .loopgen .ruff_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
