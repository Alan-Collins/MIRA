"""Authoring-time resolution of the sandbox image an exercise should inherit.

Images follow the `language` precedent exactly: the chain is walked **when a
manager saves**, and the resolved image is copied down onto the exercise row as
a concrete FK. Nothing walks it on a student's turn.

That is deliberate. Resolving at run time would mean editing a module's image
silently changes the environment of every exercise beneath it — including ones
already authored and smoke-tested against a different one. Copying down keeps an
exercise's environment stable until someone changes it, and makes re-imaging a
whole module an explicit, previewable action (see the module re-image sweep in
``course/routes.py``) rather than a side effect.

The chain is section → module → exercise, matching `language`; there is no
course-run level.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ImageSource = Literal["module", "section", "default"]


@dataclass(frozen=True)
class ResolvedImage:
    """What a new exercise under this module should inherit.

    ``source`` is for the UI, which shows provenance next to the pre-filled
    value ("pandas-lab (from section 'Data Analysis')") so a manager can see
    whether they are accepting an inherited default or overriding one.
    """

    image_id: int | None
    source: ImageSource


DEFAULT_IMAGE = ResolvedImage(image_id=None, source="default")


async def resolve_image_for(course_repo, *, module_id: int | None) -> ResolvedImage:
    """Resolve the image a module's exercises inherit by default.

    Safe for an exercise with no module (a standalone or mentor-created one
    before it is filed) and for a module id that no longer exists — both yield
    the deployment default rather than raising, because a missing parent must
    never block a save.
    """
    if module_id is None:
        return DEFAULT_IMAGE

    module = await course_repo.get_module(module_id)
    if module is None:
        return DEFAULT_IMAGE
    if module.runner_image_id is not None:
        return ResolvedImage(image_id=module.runner_image_id, source="module")

    section = await course_repo.get_section(module.section_id)
    if section is not None and section.runner_image_id is not None:
        return ResolvedImage(image_id=section.runner_image_id, source="section")

    return DEFAULT_IMAGE


async def resolve_language_for(course_repo, *, module_id: int | None) -> str:
    """The code language a module's exercises inherit: module override, else the
    section's language, else ``python``.

    The authoring form resolves the same chain client-side and copies the result
    onto the exercise. A mentor-created exercise has no form, so without this it
    stored no language and ran as Python whatever module it was filed under.
    """
    if module_id is None:
        return "python"
    module = await course_repo.get_module(module_id)
    if module is None:
        return "python"
    if module.language:
        return module.language
    section = await course_repo.get_section(module.section_id)
    return section.language if section is not None and section.language else "python"
