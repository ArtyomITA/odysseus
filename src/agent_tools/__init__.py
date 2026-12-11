"""
agent_tools.py — Facade module.

Re-exports tool parsing, schemas, execution, and implementations
for backward compatibility. All importers continue to work unchanged.

Sub-modules:
  - tool_parsing.py: regex patterns, parse/strip functions
  - tool_schemas.py: FUNCTION_TOOL_SCHEMAS, function_call_to_tool_block
  - tool_execution.py: execute_tool_block, format_tool_result, MCP helpers
  - tool_implementations.py: all do_* tool functions
"""

import logging
from src.tool_security import BUILTIN_EMAIL_TOOLS
from src.tool_utils import _truncate, get_mcp_manager, set_mcp_manager
from src.tool_types import TOOL_TAGS, ToolBlock

logger = logging.getLogger(__name__)

from .subprocess_tools import BashTool, HostShellTool, PythonTool
from .web_tools import WebSearchTool, WebFetchTool, PdfExtractTool, PrivateBrowserTool, YouTubeTool
from .weather_tools import WeatherTool
from .media_tools import ExtractTextTool, InspectMediaTool, TranscribeMediaTool
from .filesystem_tools import ReadFileTool, WriteFileTool, EditFileTool, ApplyPatchTool, LsTool, GlobTool, GrepTool, GetWorkspaceTool
from .coding_tools import TodoWriteTool
from .document_tools import CreateDocumentTool, UpdateDocumentTool, EditDocumentTool, SuggestDocumentTool, ManageDocumentTool
from .interaction_tools import AskUserTool, UpdatePlanTool
from .model_interaction_tools import ChatWithModelTool, AskTeacherTool, ListModelsTool
from .bg_job_tools import ManageBgJobsTool
from .session_tools import CreateSessionTool, ListSessionsTool, SendToSessionTool, ManageSessionTool
from .editor_tools import PlanEditTool, RunEditorCommandTool, GetEditorScreenshotTool, AiEditImageTool
from .admin_tools import (
    ADMIN_TOOL_HANDLERS,
    do_manage_endpoints, do_manage_mcp, do_manage_webhooks,
    do_manage_tokens, do_manage_settings,
)

TOOL_HANDLERS = {
    "bash": BashTool().execute,
    "host_shell": HostShellTool().execute,
    "python": PythonTool().execute,
    "web_search": WebSearchTool().execute,
    "get_weather": WeatherTool().execute,
    "web_fetch": WebFetchTool().execute,
    "pdf_extract": PdfExtractTool().execute,
    "youtube_tool": YouTubeTool().execute,
    "private_browser": PrivateBrowserTool().execute,
    "inspect_media": InspectMediaTool().execute,
    "extract_text": ExtractTextTool().execute,
    "transcribe_media": TranscribeMediaTool().execute,
    "read_file": ReadFileTool().execute,
    "write_file": WriteFileTool().execute,
    "edit_file": EditFileTool().execute,
    "apply_patch": ApplyPatchTool().execute,
    "todowrite": TodoWriteTool().execute,
    "ls": LsTool().execute,
    "glob": GlobTool().execute,
    "grep": GrepTool().execute,
    "create_document": CreateDocumentTool().execute,
    "update_document": UpdateDocumentTool().execute,
    "edit_document": EditDocumentTool().execute,
    "suggest_document": SuggestDocumentTool().execute,
    "manage_documents": ManageDocumentTool().execute,
    "get_workspace": GetWorkspaceTool().execute,
    "ask_user": AskUserTool().execute,
    "update_plan": UpdatePlanTool().execute,
    "chat_with_model": ChatWithModelTool().execute,
    "ask_teacher": AskTeacherTool().execute,
    "list_models": ListModelsTool().execute,
    "manage_bg_jobs": ManageBgJobsTool().execute,
    "create_session": CreateSessionTool().execute,
    "list_sessions": ListSessionsTool().execute,
    "send_to_session": SendToSessionTool().execute,
    "manage_session": ManageSessionTool().execute,
    "plan_edit": PlanEditTool().execute,
    "run_editor_command": RunEditorCommandTool().execute,
    "get_editor_screenshot": GetEditorScreenshotTool().execute,
    "ai_edit_image": AiEditImageTool().execute,
}
# Config/integration admin tools (manage_endpoints/mcp/webhooks/tokens/settings).
TOOL_HANDLERS.update(ADMIN_TOOL_HANDLERS)

# Browser automation uses a small adapter surface instead of exposing every
# Playwright MCP schema at once.  The raw specialist tools remain unlockable
# through browser_more.
try:
    from .browser_tools import BROWSER_TOOL_HANDLERS, BROWSER_CORE_TOOL_NAMES
    TOOL_HANDLERS.update(BROWSER_TOOL_HANDLERS)
except Exception as _e:  # pragma: no cover
    logger.warning("Browser adapters not loaded: %s", _e)
    BROWSER_TOOL_HANDLERS = {}
    BROWSER_CORE_TOOL_NAMES = frozenset()

# Vergilius: strumenti OSINT (ShadowBroker). L'import e' protetto perche'
# ShadowBroker e' un servizio esterno opzionale: se il modulo non carica,
# Odysseus deve partire lo stesso senza quegli strumenti.
try:
    from .shadowbroker_tools import (
        SHADOWBROKER_TOOL_HANDLERS, OSINT_TOOL_NAMES, FINANCE_TOOL_NAMES,
    )
    TOOL_HANDLERS.update(SHADOWBROKER_TOOL_HANDLERS)
except Exception as _e:  # pragma: no cover
    import logging as _logging
    _logging.getLogger(__name__).warning("Strumenti OSINT non caricati: %s", _e)
    OSINT_TOOL_NAMES = frozenset()
    FINANCE_TOOL_NAMES = frozenset()

# Vergilius: gli occhi (1C via llama-swap, lo stesso modello della chat). Stesso import protetto.
try:
    from .vista_tools import VISTA_TOOL_HANDLERS, VISTA_TOOL_NAMES
    TOOL_HANDLERS.update(VISTA_TOOL_HANDLERS)
except Exception as _e:  # pragma: no cover
    import logging as _logging
    _logging.getLogger(__name__).warning("Strumenti vista non caricati: %s", _e)
    VISTA_TOOL_NAMES = frozenset()

# Vergilius, stanza 2 punto 6: pc_sequenza (fino a 4 azioni sul desktop in un
# giro). Il dizionario e' VUOTO a leva ODYSSEUS_RIFLESSI_PC_SEQUENZA spenta:
# TOOL_HANDLERS e TOOL_TAGS restano quelli di prima.
try:
    from .pc_sequenza import PC_SEQUENZA_TOOL_HANDLERS, PC_SEQUENZA_TOOL_NAMES
    TOOL_HANDLERS.update(PC_SEQUENZA_TOOL_HANDLERS)
except Exception as _e:  # pragma: no cover
    import logging as _logging
    _logging.getLogger(__name__).warning("pc_sequenza non caricato: %s", _e)
    PC_SEQUENZA_TOOL_NAMES = frozenset()

# D6: pc_comando (un comando chiuso sul desktop). Vuoto a leva
# ODYSSEUS_RIFLESSI_PC_COMANDI spenta: stesso schema di pc_sequenza.
try:
    from .pc_comando import PC_COMANDO_TOOL_HANDLERS, PC_COMANDO_TOOL_NAMES
    TOOL_HANDLERS.update(PC_COMANDO_TOOL_HANDLERS)
except Exception as _e:  # pragma: no cover
    import logging as _logging
    _logging.getLogger(__name__).warning("pc_comando non caricato: %s", _e)
    PC_COMANDO_TOOL_NAMES = frozenset()

# Vergilius: calcolatrice generale, disponibile in ogni profilo.
try:
    from .calc_tools import CALC_TOOL_HANDLERS, CALC_TOOL_NAMES
    TOOL_HANDLERS.update(CALC_TOOL_HANDLERS)
except Exception as _e:  # pragma: no cover
    import logging as _logging
    _logging.getLogger(__name__).warning("Calcolatrice non caricata: %s", _e)
    CALC_TOOL_NAMES = frozenset()

# ---------------------------------------------------------------------------
# Constants (re-exported for backward compatibility — single source of truth
# is src.constants; always prefer importing from there for new code)
# ---------------------------------------------------------------------------
# Keep an agent turn bounded by default. Callers can still opt into a higher
# limit explicitly, but a stale/repeating tool loop must not consume a whole
# session before the user gets control back.
MAX_AGENT_ROUNDS = 20
SHELL_TIMEOUT = 60
PYTHON_TIMEOUT = 30

# Tool types that trigger execution. Vergilius: update the shared set from src.tool_types in place (upstream moved
# it there and tool_schemas/tool_parsing import it from there): rebinding would hide osint_/fin_/vista_/pc_ from them.
TOOL_TAGS.update({"bash", "python", "web_search", "web_fetch", "read_file", "write_file", "edit_file",
             "apply_patch", "todowrite",
             "grep", "glob", "ls", "get_workspace", "manage_bg_jobs",
             "create_document", "update_document", "edit_document",
             "search_chats",
             "chat_with_model", "create_session", "list_sessions",
             "send_to_session",
             "pipeline",
             "manage_session", "manage_memory", "list_models",
             "ui_control", "generate_image", "ask_user", "update_plan",
             "manage_tasks", "api_call", "ask_teacher", "manage_skills",
             "suggest_document",
             "manage_endpoints", "manage_mcp", "manage_webhooks",
             "manage_tokens", "manage_documents", "manage_settings",
             "manage_notes", "manage_calendar",
             "resolve_contact", "manage_contact",
             # Vergilius: OSINT / ShadowBroker (elenco letterale sostituito
             # dall'unione derivata qui sotto — vedi commento dopo il set)
             "osint_situazione", "osint_notizie", "osint_militare", "osint_allerte",
             "osint_zona", "osint_dettaglio", "osint_cerca",
             "osint_recon", "osint_mappa",
             # Email tool names come from BUILTIN_EMAIL_TOOLS (unioned below)
             # so the fence regex, dispatch, and non-admin blocklist all cover
             # the same set.
             # Cookbook tools (LLM serving + downloads). Without these
             # entries, native function calls to e.g. list_served_models
             # are rejected as "Unknown function call" before reaching
             # the dispatcher — silent failure for the whole cookbook
             # surface.
             "download_model", "serve_model",
             "list_served_models", "stop_served_model",
             "list_downloads", "cancel_download",
             "search_hf_models", "list_cached_models",
             "list_serve_presets", "serve_preset", "adopt_served_model",
             "list_cookbook_servers",
             # Other tools the agent reaches for that were also missing.
             "edit_image", "trigger_research", "manage_research",
             # Generic loopback to any UI-button endpoint (cookbook,
             # gallery, email folders, etc.) — agent uses this when
             # there's no named tool wrapper for the action.
             "app_api"} | BUILTIN_EMAIL_TOOLS)

# Vergilius: i nomi ShadowBroker/finanza derivati DAGLI HANDLER, non a mano.
# Il bug pagato: i tool `fin_*` esistevano, il modello li CHIAMAVA, e il
# convertitore li buttava come "Unknown function call" perche' mancavano da
# questo set — fallimento silenzioso, zero errori visibili, il turno moriva
# in prosa. Derivandoli, il prossimo strumento registrato negli handler e'
# automaticamente riconosciuto anche qui.
# `pc_` (stanza 2, pc_sequenza): presente solo se l'handler e' registrato.
TOOL_TAGS |= {n for n in TOOL_HANDLERS if n.startswith(("osint_", "fin_", "vista_", "pc_"))}
TOOL_TAGS |= set(BROWSER_TOOL_HANDLERS)
TOOL_TAGS |= set(CALC_TOOL_NAMES)

# Vergilius, harness v7 (6 dic): strumento d'intento mostra_sulla_mappa (dati + evidenzia in un passo). Registrato
# sempre, offerto al modello solo dalla lista fissa di v7 con l'interruttore "intenti".
try:
    from src.harness_v7 import esegui_intento_mappa as _v7_intento_mappa
    TOOL_HANDLERS["mostra_sulla_mappa"] = _v7_intento_mappa
    TOOL_TAGS.add("mostra_sulla_mappa")
except Exception:  # noqa: BLE001
    pass

from collections import namedtuple  # Vergilius: upstream ha tolto l'import ma ToolBlock resta qui
ToolBlock = namedtuple("ToolBlock", ["tool_type", "content"])

# ---------------------------------------------------------------------------
# Re-exports from sub-modules
# ---------------------------------------------------------------------------

# Parsing
from src.tool_parsing import (  # noqa: E402, F401
    parse_tool_blocks,
    strip_tool_blocks,
    _TOOL_NAME_MAP,
    _TOOL_BLOCK_RE,
    _TOOL_CALL_RE,
    _XML_TOOL_CALL_RE,
    _XML_INVOKE_RE,
    _XML_PARAM_RE,
)

# Schemas
from src.tool_schemas import (  # noqa: E402, F401
    FUNCTION_TOOL_SCHEMAS,
    function_call_to_tool_block,
)

# Execution
from src.tool_execution import (  # noqa: E402, F401
    execute_tool_block,
    format_tool_result,
)

# Document functions
from .document_tools import (
    set_active_document, 
    set_active_model
)

# Implementations
from src.tool_implementations import (  # noqa: E402, F401
    do_search_chats,
    do_manage_skills,
    do_manage_tasks,
    do_api_call,
)
