# Build:  make -C docs html   (output in docs/_build/html)
SPHINXBUILD ?= sphinx-build
# the screenshots and figures come from settylab/annzarro-docs-assets (docs/assets.lock)
assets:
	python ../scripts/docs_assets.py
html: assets
	$(SPHINXBUILD) -W --keep-going -b html . _build/html
linkcheck:
	$(SPHINXBUILD) -b linkcheck . _build/linkcheck
clean:
	rm -rf _build
