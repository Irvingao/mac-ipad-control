PYTHON ?= /usr/bin/python3
VERSION := 1.0.0
NAME := mac-ipad-control
export PYTHONDONTWRITEBYTECODE := 1

.PHONY: help pixels app test native-check check lint preview audit archive

help:
	@echo "make check       Offline unit tests and macOS native checks"
	@echo "make app         Build a separate Mac app from the pinned upstream release"
	@echo "make preview     Preview the local MCP and skill install"
	@echo "make lint        Optional Ruff checks"
	@echo "make audit       Inspect the staged Git files"
	@echo "make archive     Create a clean source-only ZIP from HEAD"

ifeq ($(shell uname -s),Darwin)
pixels: src/ipad_control/pixels.dylib
src/ipad_control/pixels.dylib: native/pixels.c scripts/build_pixels.sh
	/bin/sh scripts/build_pixels.sh

native-check:
	@set -eu; out="$$(mktemp -d)"; trap 'rm -f "$$out/check"; rmdir "$$out"' EXIT; \
	/usr/bin/clang -O1 -Wall -Wextra -Werror -fsanitize=address,undefined \
	-fno-omit-frame-pointer -framework CoreFoundation -framework CoreGraphics \
	-framework ImageIO tests/native_check.c -o "$$out/check"; "$$out/check"
else
pixels native-check:
	@echo "Skipping $@. Native checks require macOS."
endif

app:
	GIT_TERMINAL_PROMPT=0 $(PYTHON) -IB scripts/build_app.py

test: pixels
	PYTHONPATH=src $(PYTHON) -B -m unittest discover -s tests

check: test native-check

lint:
	ruff check src tests scripts skills
	ruff format --check src tests scripts skills

preview: pixels
	$(PYTHON) -IB scripts/install.py install

audit:
	$(PYTHON) -IB scripts/check_release.py

archive: audit
	git diff --quiet HEAD --
	mkdir -p dist
	git archive --format=zip --prefix=$(NAME)-$(VERSION)/ -o dist/$(NAME)-$(VERSION).zip HEAD
	cd dist && shasum -a 256 $(NAME)-$(VERSION).zip > $(NAME)-$(VERSION).zip.sha256
