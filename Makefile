# ChaOps-AI commands (PLAN.md section 5.4). Run them from the repo root.
.PHONY: setup api api2 worker watch-once web lb test scorecard reset check package k8s-get k8s-start k8s-setup

setup:            ## install Python and web packages
	uv sync
	cd web && npm install

api:              ## API copy 1 on port 8001, reloads on change
	uv run uvicorn cha_bagan.api.main:app --reload --port 8001

api2:             ## API copy 2 on port 8002
	uv run uvicorn cha_bagan.api.main:app --port 8002

worker:           ## the worker process
	uv run python -m cha_bagan.worker

watch-once:       ## one watcher sweep then exit (for cron; does nothing while watch_mode is off)
	uv run python -m cha_bagan.worker.watch --once

web:              ## web app on http://localhost:5173, proxies /api to port 8001
	cd web && npm run dev

lb:               ## web app and both API copies behind nginx on http://localhost:8080 (needs nginx installed)
	cd web && npm run build
	nginx -p $(CURDIR) -c ops/nginx.conf -g 'daemon off;'

test:             ## tests and lint
	uv run pytest
	uv run ruff check .

scorecard:        ## every scenario against the expected answers
	uv run python -m cha_bagan.scorecard

reset:            ## delete the local database
	rm -f data/platform.db data/platform.db-wal data/platform.db-shm
	rm -rf data/gitops

check: test scorecard   ## what the merger runs before every merge
	cd web && npm run build

package:          ## build the web app into the package, then the installable wheel (dist/). Run before the freeze
	cd web && npm run build
	rm -rf cha_bagan/cli/webapp && cp -r web/dist cha_bagan/cli/webapp
	uv build --wheel

k8s-get:          ## download kubectl, kube-apiserver and etcd (about 167 MB, checksums checked) into .stack/k8s
	bash ops/k8s-local/get.sh

k8s-start:        ## a real Kubernetes API server on 127.0.0.1:16443 (no nodes or pods). Leave it running
	bash ops/k8s-local/start.sh

k8s-setup:        ## load the DestinationRule type, Sardar's Role and the broken ledger-service object (again resets it)
	bash ops/k8s-local/setup.sh
