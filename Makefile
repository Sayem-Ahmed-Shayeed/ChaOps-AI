# ChaOps-AI commands (PLAN.md section 5.4). Run them from the repo root.
.PHONY: setup api api2 worker web lb test scorecard reset check

setup:            ## install Python and web packages
	uv sync
	cd web && npm install

api:              ## API copy 1 on port 8001, reloads on change
	uv run uvicorn cha_bagan.api.main:app --reload --port 8001

api2:             ## API copy 2 on port 8002
	uv run uvicorn cha_bagan.api.main:app --port 8002

worker:           ## the worker process
	uv run python -m cha_bagan.worker

web:              ## web app on http://localhost:5173, proxies /api to port 8001
	cd web && npm run dev

lb:               ## nginx on port 8080 in front of both API copies (needs nginx installed)
	nginx -c $(CURDIR)/ops/nginx.conf -g 'daemon off;'

test:             ## tests and lint
	uv run pytest
	uv run ruff check .

scorecard:        ## every scenario against the expected answers
	uv run python -m cha_bagan.scorecard

reset:            ## delete the local database
	rm -f data/platform.db data/platform.db-wal data/platform.db-shm

check: test scorecard   ## what the merger runs before every merge
	cd web && npm run build
