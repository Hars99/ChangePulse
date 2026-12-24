"""Deterministic symbol and line citation checks for public code evidence."""

from packages.rag.core import chunk_source_text


def test_python_definitions_keep_names_and_line_ranges() -> None:
    code = (
        "import os\n\nclass Widget:\n"
        "    def run(self, value: str) -> str:\n        return value\n\n"
        "def helper() -> int:\n    return 1\n"
    )
    parts = chunk_source_text(code, "github_code_python", 160, 30)
    locators = [part.locator for part in parts]
    assert "symbol:Widget:line:3-3" in locators
    assert "symbol:Widget.run:line:4-5" in locators
    assert "symbol:helper:line:7-8" in locators


def test_php_fixture_extracts_real_symbols_without_commented_fakes() -> None:
    code = (
        "<?php\n// function fake() {}\nclass Widget {\n"
        "    public function run() {\n        return 1;\n    }\n}\n"
    )
    locators = [part.locator for part in chunk_source_text(code, "github_code_php", 160, 30)]
    assert any(locator.startswith("symbol:Widget:line:3-") for locator in locators)
    assert any(locator.startswith("symbol:run:line:4-") for locator in locators)
    assert not any("fake" in locator for locator in locators)


def test_php_runtime_c_symbols_have_line_citations() -> None:
    code = (
        "/* PHP_FUNCTION(fake) {} */\nPHP_FUNCTION(real) {\n"
        "    RETURN_TRUE;\n}\nZEND_API zend_result zend_example(void) {\n"
        "    return SUCCESS;\n}\n"
        "zval * ZEND_FASTCALL zend_hash_find(void) {\n    return NULL;\n}\n"
    )
    locators = [part.locator for part in chunk_source_text(code, "github_code_c", 160, 30)]
    assert "symbol:real:line:2-4" in locators
    assert "symbol:zend_example:line:5-7" in locators
    assert "symbol:zend_hash_find:line:8-10" in locators
    assert not any("fake" in locator for locator in locators)
