SHELL := /bin/sh
.PHONY: setup dev dev-server fake-runtime api-types build check e2e e2e-smoke fmt record-fixtures eval-web eval-library deploy desktop voice craft connect-claude searxng image-update
setup:
	./scripts/setup.sh
dev:
	. scripts/tool-env.sh; npm run dev --prefix web
# Start only after stopping the installed service; the production bind never changes.
dev-server:
	. scripts/tool-env.sh; WORKBENCH_DEV=1 uv run --directory server uvicorn app.main:app --host 127.0.0.1 --port 8787 --workers 1
fake-runtime:
	. scripts/tool-env.sh; uv run --directory server uvicorn tests.fake_runtime:app --host 127.0.0.1 --port 18080 --workers 1
api-types:
	. scripts/tool-env.sh; uv run --directory server python ../scripts/generate_api_types.py
build:
	. scripts/tool-env.sh; npm run build --prefix web
check:
	. scripts/tool-env.sh; uv run --directory server ruff check app tests voice
	. scripts/tool-env.sh; uv run --directory server ruff format --check app tests voice
	. scripts/tool-env.sh; uv run --directory server mypy app tests
	. scripts/tool-env.sh; uv run --directory server python ../scripts/check_coverage.py
	. scripts/tool-env.sh; uv run --directory server python ../scripts/check_contrast.py
	. scripts/tool-env.sh; uv run --directory server python ../scripts/generate_api_types.py --check
	. scripts/tool-env.sh; uv run --directory server python ../scripts/check_api_additive.py
	. scripts/tool-env.sh; uv run --directory server python ../scripts/check_motion.py
	. scripts/tool-env.sh; uv run --directory server python ../scripts/check_names.py
	. scripts/tool-env.sh; uv run --directory server python ../scripts/privacy_audit.py
	. scripts/tool-env.sh; npm run check --prefix web
	. scripts/tool-env.sh; npm run check --prefix desktop
	. scripts/tool-env.sh; npm run build --prefix web
e2e: build
	. scripts/tool-env.sh; npm run e2e --prefix web
e2e-smoke: build
	. scripts/tool-env.sh; npm run e2e:smoke --prefix web
fmt:
	. scripts/tool-env.sh; uv run --directory server ruff check app tests voice --fix; uv run --directory server ruff format app tests voice
	. scripts/tool-env.sh; npm run fmt --prefix web
record-fixtures:
	. scripts/tool-env.sh; uv run --directory server python ../scripts/record_provider_fixtures.py
eval-web:
	. scripts/tool-env.sh; uv run --directory server python evals/web/run_eval.py $(if $(CASE),--case $(CASE),) $(if $(MODEL),--model $(MODEL),) $(if $(LIVE),--live,) $(if $(RANKING),--ranking $(RANKING),)
eval-web-record:
	. scripts/tool-env.sh; uv run --directory server python evals/web/run_eval.py --record $(if $(CASE),--case $(CASE),) $(if $(MODEL),--model $(MODEL),)
eval-library:
	. scripts/tool-env.sh; uv run --directory server python evals/library/run_eval.py $(if $(RETRIEVAL_ONLY),--retrieval-only,) $(if $(FAKE_EMBEDDING),--fake-embedding,) $(if $(MODEL),--model $(MODEL),)
deploy:
	./scripts/deploy.sh --apply $(DEPLOY_ARGS)
# Optional: build Aether for Mac (/Applications/Aether.app) and open it, Aether in its own window.
desktop:
	. scripts/tool-env.sh; ./scripts/desktop.sh
# Get the best voices and the ears of a conversation (ARGS=--remove to take them away).
voice:
	./scripts/voice.sh $(ARGS)
# Get the full editors: Word, Excel, PowerPoint, PDF and photos (ARGS=--remove to take them away).
craft:
	. scripts/tool-env.sh; uv run --directory server python ../scripts/craft.py $(ARGS)
# Let Claude's desktop app read Aether's transcripts (ARGS=--remove to undo). Run after deploy.
connect-claude:
	. scripts/tool-env.sh; uv run --directory server python ../scripts/connect_claude.py $(ARGS)
# Run SearXNG on this Mac as Aether's free, keyless web search (ARGS=--remove to stop it).
searxng:
	. scripts/tool-env.sh; uv run --directory server python ../scripts/searxng.py $(ARGS)
# Move this Mac's image tool to the reviewed packages, after a test drawing (ARGS=--back to undo).
image-update:
	. scripts/tool-env.sh; uv run --directory server python ../scripts/update_image_tool.py $(ARGS)
