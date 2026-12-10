BUMP ?= patch
PYTHON ?= python3.13
UNITS ?=

.PHONY: help test package install release

help:
	@printf '%s\n' \
	    'make test [UNITS="<unit>..."]          Run every test, or the units named (scripts/test.py filters)' \
	    'make package                           Build dist/: the wheel, install.sh and checksums.txt' \
	    'make install                           Build dist/, carry this machine'"'"'s Restate state into wakes.db (scripts/restate_cutover.py), then install it as the cos uv tool (honours UV_TOOL_DIR, UV_TOOL_BIN_DIR, COS_HOME, CLAUDE_CONFIG_DIR, HOME)' \
	    'make release [BUMP=patch|minor|major]  Tag the next version on main and push it; CI publishes it (needs the GitHub remote)'

test:
	$(PYTHON) scripts/reflow.py --check README.md AGENTS.md tests/*.md $(wildcard changes/*.md)
	uvx ruff@0.17.6 check
	$(PYTHON) scripts/test.py $(UNITS)

package:
	sh scripts/package.sh dist

install: package
	python3 scripts/restate_cutover.py
	COS_DOWNLOAD_BASE="$(CURDIR)/dist" sh dist/install.sh

release:
	BUMP=$(BUMP) sh scripts/release.sh
