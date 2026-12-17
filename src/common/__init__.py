"""Pure shared utilities across Gateway (:8000), Assistant (:8001), and CLI tools.

Per ARCH-001 (src/ARCHITECTURE.md), this package must never import FastAPI,
src.gateway, or src.assistant.
"""

from src.common.auth import (
    ApiKeysRegistry,
    generate_api_key,
    hash_api_key,
    load_api_keys_registry,
    register_or_rotate_key,
    verify_api_key,
)
from src.common.config import (
    AppSettings,
    AssetsConfig,
    DocumentManifestEntry,
    DocumentsManifestConfig,
    GeneralIndicatorRules,
    IndicatorRuleEntry,
    IndicatorRulesConfig,
    get_project_root,
    load_app_settings,
    load_assets_config,
    load_documents_manifest,
    load_indicator_rules,
)
from src.common.logging_utils import append_jsonl_event

__all__ = [
    "ApiKeysRegistry",
    "AppSettings",
    "AssetsConfig",
    "DocumentManifestEntry",
    "DocumentsManifestConfig",
    "GeneralIndicatorRules",
    "IndicatorRuleEntry",
    "IndicatorRulesConfig",
    "append_jsonl_event",
    "generate_api_key",
    "get_project_root",
    "hash_api_key",
    "load_api_keys_registry",
    "load_app_settings",
    "load_assets_config",
    "load_documents_manifest",
    "load_indicator_rules",
    "register_or_rotate_key",
    "verify_api_key",
]
