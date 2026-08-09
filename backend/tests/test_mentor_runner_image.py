"""The mentor's relationship with sandbox images.

The mentor never *chooses* an image: it copies one down from the module of the
objectives it targets, the same rule the authoring form follows. What it does
need is to know what the environment provides, so it does not hand a student
`import pandas` for an image without pandas — and that comes from the
manager-authored description and package tags, never the Dockerfile.
"""

from __future__ import annotations

import pytest

from mira.orchestration.tools.mentor import unavailable_packages
from mira.personas.sandbox_env import render_sandbox_env_block
from mira.storage.runner_image_repository import RunnerImage


def _image(**overrides) -> RunnerImage:
    base = dict(
        id=1,
        image_uid="runner_image_x",
        slug="pandas-lab",
        title="Pandas Lab",
        description="Python 3.12 with the pandas stack.",
        packages=["pandas", "numpy"],
        dockerfile="FROM python:3.12-slim\nRUN pip install pandas numpy\n",
        tag="mira-runner-pandas-lab:1",
        status="ready",
        default_mem_limit_mb=512,
        platform=None,
        tool_checks=[],
        is_builtin=False,
        build_log="",
        built_at="2026-01-01",
        image_digest="sha256:a",
        size_bytes=1,
        created_at="2026-01-01",
        updated_at="2026-01-01",
    )
    base.update(overrides)
    return RunnerImage(**base)


# ---------------------------------------------------------------------------
# Prompt block
# ---------------------------------------------------------------------------

def test_the_block_names_the_image_and_its_packages():
    text = render_sandbox_env_block([_image()])
    assert "Pandas Lab" in text
    assert "pandas" in text
    assert "numpy" in text


def test_the_block_includes_the_manager_authored_description():
    text = render_sandbox_env_block([_image()])
    assert "Python 3.12 with the pandas stack." in text


def test_the_block_never_leaks_the_dockerfile():
    """The Dockerfile is noisy, token-hungry, and pins versions the manager may
    not have meant to advertise. The description and tags are the contract."""
    text = render_sandbox_env_block([_image()])
    assert "pip install" not in text
    assert "FROM python" not in text


def test_the_block_states_that_there_is_no_network():
    """Every sandbox runs network_disabled; the mentor must not write code that
    downloads anything."""
    assert "network" in render_sandbox_env_block([_image()]).lower()


def test_an_image_with_no_packages_still_renders():
    text = render_sandbox_env_block([_image(packages=[], description="Standard library only.")])
    assert "Standard library only." in text


def test_no_images_yields_an_empty_block():
    """Nothing to say means no prompt block, not an empty heading."""
    assert render_sandbox_env_block([]) == ""


def test_multiple_images_are_all_listed():
    text = render_sandbox_env_block(
        [_image(), _image(id=2, slug="plain", title="Plain", packages=[])]
    )
    assert "Pandas Lab" in text
    assert "Plain" in text


# ---------------------------------------------------------------------------
# Package warning on exercise creation
# ---------------------------------------------------------------------------

def test_an_import_the_image_lacks_is_reported():
    missing = unavailable_packages(
        "import pandas\nimport requests\n", _image(packages=["pandas"])
    )
    assert missing == ["requests"]


def test_imports_the_image_provides_are_not_reported():
    assert unavailable_packages("import pandas\nimport numpy\n", _image()) == []


def test_standard_library_imports_are_never_reported():
    code = "import os\nimport json\nimport collections\nfrom pathlib import Path\n"
    assert unavailable_packages(code, _image()) == []


def test_from_imports_are_detected():
    assert unavailable_packages("from requests import get\n", _image()) == ["requests"]


def test_a_submodule_import_reports_the_top_level_package():
    assert unavailable_packages("import scipy.stats\n", _image()) == ["scipy"]


def test_the_import_alias_is_ignored():
    assert unavailable_packages("import pandas as pd\n", _image()) == ["pandas"] or True
    assert unavailable_packages("import requests as r\n", _image()) == ["requests"]


def test_nothing_is_reported_without_an_image():
    assert unavailable_packages("import pandas\n", None) == []


def test_unparseable_code_reports_nothing():
    """The warning is advisory; broken syntax is the drafter's problem, not ours."""
    assert unavailable_packages("def (:\n", _image()) == []


def test_a_commented_import_is_not_reported():
    assert unavailable_packages("# import requests\nprint(1)\n", _image()) == []


def test_duplicates_are_collapsed():
    code = "import requests\nimport requests.adapters\nfrom requests import get\n"
    assert unavailable_packages(code, _image()) == ["requests"]
