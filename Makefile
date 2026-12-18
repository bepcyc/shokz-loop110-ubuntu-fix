.PHONY: check test lint
check: lint test

lint:
	bash -n setup
	shellcheck setup
	udevadm verify 69-shokz-loop110.rules
	/usr/bin/python3 -IB tests/check_tree.py

test:
	/usr/bin/python3 -IB tests/test_loop110.py -v
