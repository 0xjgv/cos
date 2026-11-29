BUMP ?= patch
PYTHON ?= python3.13

.PHONY: help test package install release

help:
	@printf '%s\n' \
	    'make test                              Run every test' \
	    'make package                           Build dist/: the wheel, install.sh and checksums.txt' \
	    'make install                           Build dist/ and install it as the cos uv tool (honours UV_TOOL_DIR, UV_TOOL_BIN_DIR, COS_HOME, CLAUDE_CONFIG_DIR)' \
	    'make release [BUMP=patch|minor|major]  Tag the next version on main and push it; CI publishes it (needs the GitHub remote)'

test: export PATH := $(CURDIR)/tests/stubs:$(PATH)
test: export HC_SOCKET = /nonexistent/cos-test/hc.sock
test: export COS_HC_NAME =
test: export COS_HC_LAUNCH =
test: export COS_HC_MACHINE =
test: export HC_TERMINAL_ID =
test: export LEDGER_AS = leaked-ledger-as
test: export LEDGER_DIR = /nonexistent/leaked-ledger-dir
test: export COS_RESTATE_INGRESS = http://127.0.0.1:9
test: export COS_RESTATE_ADMIN = http://127.0.0.1:9
test:
	$(PYTHON) scripts/reflow.py --check README.md AGENTS.md tests/*.md $(wildcard changes/*.md)
	@set -e; for t in tests/*.sh; do bash "$$t"; done
	$(PYTHON) -m unittest discover -s tests -p 'test_*.py'

package:
	sh scripts/package.sh dist

install: package
	COS_DOWNLOAD_BASE="$(CURDIR)/dist" sh dist/install.sh

release:
	BUMP=$(BUMP) sh scripts/release.sh
