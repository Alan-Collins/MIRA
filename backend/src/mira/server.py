"""FastAPI app entry point.

Builds the ASGI app, opens the SQLite pool, preloads prompts, mounts the
``/ws`` route, and (when built) serves the React bundle from
``frontend/dist``.
"""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from .auth.repository import UserRepository
from .auth.routes import router as auth_router
from .auth.user_routes import router as user_router
from .config import get_settings
from .conversations.routes import router as conversations_router
from .conversations.history_routes import router as exercise_history_router
from .course.routes import router as course_router
from .course.routes import template_router as course_template_router
from .course.assignment_digest_service import AssignmentDigestService
from .course.material_indexing_service import MaterialIndexingService
from .course.module_review_service import ModuleReviewService
from .course.objective_extraction_service import ObjectiveExtractionService
from .export.routes import router as export_router
from .execution.docker_runner import DockerCodeRunner
from .execution.image_build import ImageBuildService
from .execution.image_files import RunnerImageFileStore
from .exercise.changelog_routes import router as exercise_changelog_router
from .exercise.routes import router as exercise_router
from .learning.state_service import LearningStateService
from .llm.registry import get_default_registry
from .llm.service import LLMService
from .logging_setup import configure_logging
from .manager.analytics_routes import router as manager_analytics_router
from .manager.analytics_service import ManagerAnalyticsService
from .manager.calibration_routes import router as manager_calibration_router
from .learning.calibration_service import CalibrationService
from .storage.calibration_repository import CalibrationLabelRepository
from .manager.banner_routes import router as banner_router
from .manager.config_routes import llm_router as manager_llm_router
from .manager.config_routes import router as manager_config_router
from .manager.issue_routes import router as manager_issue_router
from .manager.runner_image_routes import router as manager_runner_image_router
from .manager.stats_routes import router as manager_stats_router
from .manager.user_routes import router as manager_user_router
from .learning.routes import router as learning_router
from .usage.routes import router as usage_router
from .playground.file_service import PlaygroundFileStore
from .playground.routes import router as playground_router
from .ui_state.routes import router as ui_state_router
from .lti.embedding import (
    X_FRAME_OPTIONS_VALUE,
    compute_frame_ancestors,
    frame_ancestors_header_value,
)
from .lti.keys import load_public_jwk
from .lti.launch_store import LaunchStore
from .lti.launch_tickets import LaunchTicketStore
from .lti.routes import router as lti_router
from .lti.verify import PlatformKeyCache
from .mentor.routes import router as mentor_router
from .storage.lti_registration_repository import (
    LtiRegistrationRepository,
    parse_registration_env,
)
from .orchestration.chat_service import ChatService
from .personas.prompt_loader import PromptLoader
from .personas.registry import build_default_registry
from .storage.config_repository import ConfigRepository
from .storage.course_repository import CourseRepository
from .storage.module_review_repository import ModuleReviewRepository
from .storage.runner_image_file_repository import RunnerImageFileRepository
from .storage.runner_image_repository import RunnerImageRepository
from .exercise.drafter import ExerciseDrafter
from .storage.exercise_repository import ExerciseRepository
from .storage.exercise_file_repository import ExerciseFileRepository
from .storage.exercise_sandbox_repository import ExerciseSandboxRepository
from .exercise.file_service import ExerciseFileStore
from .storage.evidence_repository import EvidenceRepository
from .storage.optout_repository import StudentObjectiveOptoutRepository
from .storage.issue_report_repository import IssueReportRepository
from .storage.pipeline_audit_repository import PipelineAuditRepository
from .storage.profile_repository import ProfileRepository
from .storage.shared_exercise_repository import SharedExerciseRepository
from .storage.sqlite import SqliteRepository
from .storage.batch_repository import BatchJobRepository
from .storage.usage_repository import UsageRepository
from .storage.exercise_changelog_repository import ExerciseChangelogRepository
from .storage.ui_state_repository import UiStateRepository
from .observability.latency_recorder import LatencyRecorder
from .storage.latency_repository import LatencyRepository
from .storage.user_exercise_state_repository import UserExerciseStateRepository
from .summarization.summarizer import Summarizer
from .ws.connection_manager import ConnectionManager
from .ws.handler import WSHandler
from .ws.routes import router as ws_router

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]
FRONTEND_DIST = REPO_ROOT / "frontend" / "dist"


def _warn_once_if_missing_proxy_headers(request) -> None:
    """Warn (once) when an ``https://`` public deployment sees plain-``http`` requests.

    A public LTI deployment runs behind a TLS reverse proxy (``MIRA_PUBLIC_BASE_URL``
    is ``https://…``). If uvicorn is not started with ``--proxy-headers
    --forwarded-allow-ips=<proxy-ip>`` the app sees the proxy's ``http`` hop and the
    proxy's IP — collapsing every per-IP rate limit into one global bucket (review G4).
    We can't see the missing flags directly, but a request whose scheme is ``http`` with
    no forwarding header while the public base URL is ``https`` is the tell. Logged once
    so it surfaces in ops logs without spamming.
    """
    state = request.app.state
    if getattr(state, "_proxy_header_warning_emitted", False):
        return
    settings = getattr(state, "settings", None)
    base = getattr(settings, "public_base_url", None) if settings else None
    if not base or not base.startswith("https://"):
        return
    forwarded = "x-forwarded-proto" in request.headers or "forwarded" in request.headers
    if request.url.scheme == "http" and not forwarded:
        state._proxy_header_warning_emitted = True
        logger.warning(
            "MIRA_PUBLIC_BASE_URL is https but requests arrive as http with no "
            "forwarding headers — run uvicorn with --proxy-headers "
            "--forwarded-allow-ips=<proxy-ip> so client IPs (and per-IP rate limits) "
            "are real. See docs/operations/canvas-lti-setup.md."
        )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_file)
    logger.info("starting mira backend — db=%s", settings.db_path)
    if os.environ.get("MIRA_MODEL"):
        # Removed: a provider-agnostic pin outlived an in-app provider switch and
        # sent one vendor's model id to another's API. Pins are per-provider now.
        logger.warning(
            "MIRA_MODEL is set but no longer used — the model comes from the "
            "in-app quality tier on the active provider. For an exact-model pin, "
            "use that provider's own variable (MIRA_ANTHROPIC_MODEL, "
            "MIRA_OPENAI_MODEL, LOCAL_LLM_MODEL)."
        )

    repo = SqliteRepository(settings.db_path)
    await repo.connect()

    user_repo = UserRepository(repo._conn)
    await user_repo.initialize(admin_password=settings.admin_password)

    # --- Canvas LTI 1.3 SSO wiring (dormant unless a tool key is configured) ---
    lti_registration_repo = LtiRegistrationRepository(repo._conn)
    if settings.lti_registration_json:
        # Seed the single-course registration from env, mirroring the admin seed.
        # parse_registration_env raises on a malformed blob so startup fails loudly.
        await lti_registration_repo.ensure_seeded(
            parse_registration_env(settings.lti_registration_json)
        )
    # Derive the public JWK once; None keeps /lti/jwks dormant (404). load_public_jwk
    # raises only when a key IS configured but invalid — never on the unconfigured path.
    lti_public_jwk = load_public_jwk(settings)
    # Canvas origins permitted to iframe MIRA (clickjacking posture, Session 04).
    # Derived once at startup from the seeded registration(s) + config: registrations
    # are static after the env seed (context_id pinning doesn't change the host), so a
    # per-request DB read would be wasted work.
    lti_frame_ancestors = compute_frame_ancestors(
        await lti_registration_repo.list_all(),
        settings.lti_frame_ancestors_list,
    )
    lti_launch_store = LaunchStore()
    lti_launch_ticket_store = LaunchTicketStore()
    lti_key_cache = PlatformKeyCache()

    exercise_repo = ExerciseRepository(repo._conn)
    exercise_file_repo = ExerciseFileRepository(repo._conn)
    exercise_file_store = ExerciseFileStore(exercise_file_repo, settings.data_files_dir)
    exercise_sandbox_repo = ExerciseSandboxRepository(repo._conn)
    user_exercise_state_repo = UserExerciseStateRepository(repo._conn)
    evidence_repo = EvidenceRepository(repo._conn)
    optout_repo = StudentObjectiveOptoutRepository(repo._conn)
    course_repo = CourseRepository(repo._conn)
    config_repo = ConfigRepository(repo._conn)
    # After config_repo/course_repo: the recorder resolves the usage timezone
    # through both, so it cannot be built before they exist.
    latency_repo = LatencyRepository(repo._conn)
    latency_recorder = LatencyRecorder(latency_repo, config_repo, course_repo)
    app.state.latency_repo = latency_repo
    profile_repo = ProfileRepository(repo._conn)
    calibration_repo = CalibrationLabelRepository(repo._conn)
    issue_report_repo = IssueReportRepository(repo._conn)
    shared_exercise_repo = SharedExerciseRepository(repo._conn)
    pipeline_audit_repo = PipelineAuditRepository(repo._conn)
    module_review_repo = ModuleReviewRepository(repo._conn)
    runner_image_repo = RunnerImageRepository(repo._conn)
    runner_image_file_store = RunnerImageFileStore(
        RunnerImageFileRepository(repo._conn), settings.runner_image_files_dir
    )
    playground_file_store = PlaygroundFileStore(settings.playground_files_dir)
    usage_repo = UsageRepository(repo._conn)
    ui_state_repo = UiStateRepository(repo._conn)
    exercise_changelog_repo = ExerciseChangelogRepository(repo._conn)
    batch_repo = BatchJobRepository(repo._conn)
    learning_state_service = LearningStateService(
        evidence_repo=evidence_repo,
        course_repo=course_repo,
    )

    # Provider registry: built-ins register on import; drop-in plugins are
    # discovered from MIRA_LLM_PROVIDER_DIR (a missing dir is a no-op). A plugin
    # that raises on import is logged and skipped — it can't block startup.
    provider_registry = get_default_registry()
    provider_registry.load_external_providers(settings.llm_provider_dir)
    if provider_registry.first_configured() is None:
        available = ", ".join(
            f"{info.display_name} ({info.name})"
            for info in provider_registry.available()
        )
        raise RuntimeError(
            "No LLM provider is configured. Set the API-key environment variable "
            "for one of the registered providers and restart. "
            "AnthropicProvider looks for ANTHROPIC_API_KEY. "
            f"Registered providers: {available or '(none)'}."
        )
    llm = LLMService(
        registry=provider_registry,
        env_provider=settings.llm_provider,
        config_repo=config_repo,
        usage_repo=usage_repo,
        batch_repo=batch_repo,
        # Only for the usage timezone's default (the course run's own zone).
        course_repo=course_repo,
        latency_recorder=latency_recorder,
    )
    app.state.provider_registry = provider_registry
    app.state.batch_repo = batch_repo
    objective_extraction_service = ObjectiveExtractionService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=pipeline_audit_repo,
        prompt_loader=PromptLoader(settings.prompts_dir),
        config_repo=config_repo,
    )
    material_indexing_service = MaterialIndexingService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=pipeline_audit_repo,
        prompt_loader=PromptLoader(settings.prompts_dir),
        config_repo=config_repo,
    )
    assignment_digest_service = AssignmentDigestService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=pipeline_audit_repo,
        prompt_loader=PromptLoader(settings.prompts_dir),
        config_repo=config_repo,
    )
    summarizer = Summarizer(
        llm=llm,
        profile_repo=profile_repo,
        prompts_dir=settings.prompts_dir,
        evidence_repo=evidence_repo,
        exercise_repo=exercise_repo,
        course_repo=course_repo,
        audit_repo=pipeline_audit_repo,
        config_repo=config_repo,
        state_service=learning_state_service,
    )

    try:
        runner = DockerCodeRunner(
            image=settings.docker_runner_image,
            docker_host=settings.docker_host,
            max_concurrent=settings.docker_max_concurrent,
            queue_timeout=settings.docker_queue_timeout,
            latency_recorder=latency_recorder,
        )
        runner._client.images.get(settings.docker_runner_image)
        logger.info("using Docker code runner with image %s", settings.docker_runner_image)
    except Exception as exc:
        raise RuntimeError(
            f"Docker code runner unavailable: {exc}. "
            "Build the runner image with: docker build -t mira-runner:1 backend/docker/mira-runner/"
        ) from exc

    # Manager-supplied images. Unlike the default image above, a missing or
    # broken manager image must never stop the server: it is flagged on the
    # Runner Images page and its exercises fall back to the default.
    image_build_service = ImageBuildService(
        repo=runner_image_repo,
        docker_client=runner._client,
        runner=runner,
        allow_builds=settings.allow_image_builds,
        build_timeout_s=settings.image_build_timeout_s,
        default_image=settings.docker_runner_image,
        file_store=runner_image_file_store,
    )

    exercise_drafter = ExerciseDrafter(
        llm=llm,
        loader=PromptLoader(settings.prompts_dir),
        course_repo=course_repo,
        runner=runner,
    )
    # Constructed after the runner so the module review's sandbox-setup check can prepare
    # each exercise's environment (mount data files + run before-script) the same way a
    # live session does.
    module_review_service = ModuleReviewService(
        review_repo=module_review_repo,
        course_repo=course_repo,
        exercise_repo=exercise_repo,
        audit_repo=pipeline_audit_repo,
        llm=llm,
        prompt_loader=PromptLoader(settings.prompts_dir),
        config_repo=config_repo,
        runner=runner,
        file_store=exercise_file_store,
        image_repo=runner_image_repo,
    )

    conn_manager = ConnectionManager()
    manager_analytics_service = ManagerAnalyticsService(
        repo=repo,
        profile_repo=profile_repo,
        runner=runner,
        evidence_repo=evidence_repo,
        exercise_repo=exercise_repo,
        course_repo=course_repo,
        image_repo=runner_image_repo,
    )
    calibration_service = CalibrationService(
        conn=repo._conn,
        audit_repo=pipeline_audit_repo,
        evidence_repo=evidence_repo,
        exercise_repo=exercise_repo,
        course_repo=course_repo,
        calibration_repo=calibration_repo,
    )
    chat_service = ChatService(
        repo=repo,
        llm=llm,
        runner=runner,
        prompt_loader=PromptLoader(settings.prompts_dir),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        exercise_repo=exercise_repo,
        exercise_file_store=exercise_file_store,
        playground_file_store=playground_file_store,
        exercise_sandbox_repo=exercise_sandbox_repo,
        runner_image_repo=runner_image_repo,
        user_exercise_state_repo=user_exercise_state_repo,
        config_repo=config_repo,
        profile_repo=profile_repo,
        user_repo=user_repo,
        evidence_repo=evidence_repo,
        optout_repo=optout_repo,
        course_repo=course_repo,
        objective_extraction_service=objective_extraction_service,
        learning_state_service=learning_state_service,
        summarizer=summarizer,
    )
    ws_handler = WSHandler(chat_service=chat_service, conn_manager=conn_manager)

    app.state.settings = settings
    app.state.repo = repo
    app.state.user_repo = user_repo
    app.state.lti_registration_repo = lti_registration_repo
    app.state.lti_public_jwk = lti_public_jwk
    app.state.lti_frame_ancestors = lti_frame_ancestors
    app.state.lti_kid = settings.lti_kid
    app.state.lti_launch_store = lti_launch_store
    app.state.lti_launch_ticket_store = lti_launch_ticket_store
    app.state.lti_key_cache = lti_key_cache
    app.state.exercise_repo = exercise_repo
    app.state.exercise_drafter = exercise_drafter
    app.state.exercise_file_repo = exercise_file_repo
    app.state.exercise_file_store = exercise_file_store
    app.state.exercise_sandbox_repo = exercise_sandbox_repo
    app.state.user_exercise_state_repo = user_exercise_state_repo
    app.state.evidence_repo = evidence_repo
    app.state.optout_repo = optout_repo
    app.state.course_repo = course_repo
    app.state.config_repo = config_repo
    app.state.usage_repo = usage_repo
    app.state.ui_state_repo = ui_state_repo
    app.state.exercise_changelog_repo = exercise_changelog_repo
    app.state.conv_repo = repo
    app.state.profile_repo = profile_repo
    app.state.issue_report_repo = issue_report_repo
    app.state.shared_exercise_repo = shared_exercise_repo
    app.state.pipeline_audit_repo = pipeline_audit_repo
    app.state.manager_analytics_service = manager_analytics_service
    app.state.calibration_service = calibration_service
    app.state.objective_extraction_service = objective_extraction_service
    app.state.material_indexing_service = material_indexing_service
    app.state.module_review_service = module_review_service
    app.state.module_review_repo = module_review_repo
    app.state.assignment_digest_service = assignment_digest_service
    app.state.learning_state_service = learning_state_service
    app.state.summarizer = summarizer
    app.state.runner = runner
    app.state.runner_image_repo = runner_image_repo
    app.state.runner_image_file_store = runner_image_file_store
    app.state.playground_file_store = playground_file_store
    app.state.image_build_service = image_build_service
    app.state.chat_service = chat_service
    app.state.conn_manager = conn_manager
    app.state.ws_handler = ws_handler
    app.state.llm_client = llm
    app.state.prompt_loader = PromptLoader(settings.prompts_dir)

    await runner.start()

    # Align image rows with what the daemon actually holds. Never rebuilds:
    # a 404 more often means Docker is wedged than that a rebuild is wanted.
    await image_build_service.reconcile()

    # Any module review still `running` predates this process (single-process app), so
    # it was interrupted by the restart — fail it so the poll surface never hangs.
    await module_review_service.fail_orphaned_running()

    # Test drafts are abandoned routinely (a closed tab, a cancel the client
    # never delivered) and nothing else removes them. Harmless as rows; not
    # harmless now that data files can be staged on one before its exercise
    # exists. Only touches drafts untouched for a week.
    from .exercise.draft_cleanup import purge_abandoned_test_drafts
    await purge_abandoned_test_drafts(repo=exercise_repo, file_store=exercise_file_store)

    # Backstop sweep: re-fire summarisation for sessions the in-process
    # triggers missed (server restarts, dropped tasks, idle sessions). The
    # interval is configurable; the sweep itself is cheap when there is
    # nothing to do.
    from .orchestration.sweep import run_periodic_sweep
    sweep_task = asyncio.create_task(
        run_periodic_sweep(
            repo=repo,
            chat_service=chat_service,
            summarizer=summarizer,
            interval_seconds=settings.summarisation_sweep_interval_seconds,
            limit=settings.summarisation_sweep_limit,
            config_repo=config_repo,
            conn_manager=conn_manager,
            disconnect_grace_seconds=settings.summarisation_disconnect_grace_seconds,
        )
    )
    app.state.summarisation_sweep_task = sweep_task

    # Batch poller: deferred LLM work (session summaries) submitted to the
    # provider's batch API is finished here. Batch windows run to hours, so the
    # interval is minutes — polling harder does not make a batch finish sooner.
    from .orchestration.batch_poller import BatchPollerService, run_periodic_batch_poll
    from .summarization.batch_handler import SessionSummaryBatchHandler
    batch_poller = BatchPollerService(
        repo=batch_repo,
        provider_for=provider_registry.get,
        handlers={
            SessionSummaryBatchHandler.kind: SessionSummaryBatchHandler(
                summarizer=summarizer, repo=repo,
            ),
        },
        # Batched tokens are real spend; nothing else in the system sees them.
        usage_recorder=llm.record_batch_usage,
    )
    app.state.batch_poller = batch_poller
    batch_task = asyncio.create_task(
        run_periodic_batch_poll(
            poller=batch_poller,
            interval_seconds=settings.batch_poll_interval_seconds,
        )
    )
    app.state.batch_poll_task = batch_task

    # Periodically drop expired single-use WS tickets so the process-local
    # store cannot grow unbounded (Issue 14). Spawned via the tasks helper so
    # the handle is held (B5 fix) rather than relying on a weak reference.
    from .auth.ws_tickets import prune_expired
    from .tasks import spawn

    async def _prune_ws_tickets_loop() -> None:
        while True:
            await asyncio.sleep(60)
            prune_expired()

    prune_task = spawn(_prune_ws_tickets_loop(), name="prune-ws-tickets")
    app.state.prune_ws_tickets_task = prune_task

    # Periodically drop expired LTI state/nonce entries. The store is also
    # hard-capped and evicts on overflow (review V2), so this is a hygiene sweep,
    # not the primary bound.
    async def _prune_lti_launch_states_loop() -> None:
        while True:
            await asyncio.sleep(60)
            lti_launch_store.prune_expired()
            lti_launch_ticket_store.prune_expired()

    lti_prune_task = spawn(
        _prune_lti_launch_states_loop(), name="prune-lti-launch-states"
    )
    app.state.prune_lti_launch_states_task = lti_prune_task

    try:
        yield
    finally:
        prune_task.cancel()
        try:
            await prune_task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
        lti_prune_task.cancel()
        try:
            await lti_prune_task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
        batch_task.cancel()
        try:
            await batch_task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
        sweep_task.cancel()
        try:
            await sweep_task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
        await runner.stop()
        await repo.close()


def install_error_logging(app: FastAPI) -> None:
    """Log every unhandled request error to MIRA's own log, with the request line.

    Uvicorn reports these on ``uvicorn.error``, which does not propagate to the
    root logger that carries ``MIRA_LOG_FILE``, so a 500 used to leave its
    traceback only in the service's stderr (the systemd journal). Starlette
    re-raises after this handler runs, so uvicorn still writes it there too.
    """

    async def _log_unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.error(
            "unhandled error on %s %s", request.method, request.url.path, exc_info=exc
        )
        return JSONResponse({"detail": "Internal Server Error"}, status_code=500)

    app.add_exception_handler(Exception, _log_unhandled)


def create_app() -> FastAPI:
    from .rate_limit import limiter

    app = FastAPI(lifespan=lifespan)
    app.state.limiter = limiter
    install_error_logging(app)
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.add_middleware(SlowAPIMiddleware)

    @app.middleware("http")
    async def _frame_embedding_headers(request, call_next):
        """Stamp the clickjacking posture (Session 04) onto every HTTP response.

        ``frame-ancestors 'self'`` by default (deny-by-default), plus the configured
        Canvas origin(s) when LTI is set up — never a wildcard. ``X-Frame-Options:
        SAMEORIGIN`` rides along for legacy chains; modern browsers let the CSP win.
        """
        response = await call_next(request)
        origins = getattr(request.app.state, "lti_frame_ancestors", ())
        response.headers["Content-Security-Policy"] = frame_ancestors_header_value(origins)
        response.headers["X-Frame-Options"] = X_FRAME_OPTIONS_VALUE
        _warn_once_if_missing_proxy_headers(request)
        return response

    app.include_router(auth_router)
    app.include_router(user_router)
    app.include_router(exercise_router)
    app.include_router(exercise_changelog_router)
    app.include_router(course_template_router)
    app.include_router(course_router)
    app.include_router(conversations_router)
    app.include_router(exercise_history_router)
    app.include_router(export_router)
    app.include_router(ws_router)
    app.include_router(manager_config_router)
    app.include_router(manager_llm_router)
    app.include_router(banner_router)
    app.include_router(manager_stats_router)
    app.include_router(manager_user_router)
    app.include_router(manager_analytics_router)
    app.include_router(manager_calibration_router)
    app.include_router(manager_issue_router)
    app.include_router(manager_runner_image_router)
    app.include_router(learning_router)
    app.include_router(usage_router)
    app.include_router(ui_state_router)
    app.include_router(playground_router)
    app.include_router(mentor_router)
    app.include_router(lti_router)

    if FRONTEND_DIST.is_dir():
        app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
    else:
        logger.info("frontend/dist not present; skipping static mount (dev mode)")

    return app


app = create_app()
