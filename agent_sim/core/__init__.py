"""Shared APIs, imported on first use so CLI startup stays lightweight."""
from importlib import import_module
from .debug import debug, debug_span, is_debug, set_debug

_EXPORTS = {'get_settings': ('.config', 'get_settings'),
 'Settings': ('.config', 'Settings'),
 'get_chroma_path': ('.config', 'get_chroma_path'),
 'get_files_base_path': ('.config', 'get_files_base_path'),
 'get_config_path': ('.config', 'get_config_path'),
 'is_openrouter_host': ('.config', 'is_openrouter_host'),
 'llm_api_key': ('.config', 'llm_api_key'),
 'build_chat_extra_body': ('.config', 'build_chat_extra_body'),
 'extract_prompt_cache_tokens': ('.llm_stream', 'extract_prompt_cache_tokens'),
 'extract_reasoning_delta': ('.llm_stream', 'extract_reasoning_delta'),
 'format_cache_stats_suffix': ('.llm_stream', 'format_cache_stats_suffix'),
 'attach_plan_to_last_human': ('.llm_stream', 'attach_plan_to_last_human'),
 'new_openrouter_session_id': ('.llm_stream', 'new_openrouter_session_id'),
 'require_confirmation': ('.confirmation', 'require_confirmation'),
 'set_confirmation_interactive': ('.confirmation', 'set_confirmation_interactive'),
 'debug': ('.debug', 'debug'),
 'debug_span': ('.debug', 'debug_span'),
 'is_debug': ('.debug', 'is_debug'),
 'set_debug': ('.debug', 'set_debug'),
 'ChatMemory': ('.memory', 'ChatMemory'),
 'apply_dump_to_mode': ('.session_io', 'apply_dump_to_mode'),
 'dump_session': ('.session_io', 'dump_session'),
 'load_dump_file': ('.session_io', 'load_dump_file'),
 'recall_text_for_mode': ('.session_io', 'recall_text_for_mode'),
 'WorkingMemory': ('.working_memory', 'WorkingMemory'),
 'tap_stream': ('.working_memory', 'tap_stream'),
 'ModelInfo': ('.model_info', 'ModelInfo'),
 'fetch_model_info': ('.model_info', 'fetch_model_info'),
 'format_project_context': ('.project_path', 'format_project_context'),
 'set_files_base_path': ('.project_path', 'set_files_base_path'),
 'RunControl': ('.run_control', 'RunControl'),
 'get_active_control': ('.run_control', 'get_active_control'),
 'set_active_control': ('.run_control', 'set_active_control'),
 'StreamEvent': ('.stream', 'StreamEvent'),
 'StreamEventType': ('.stream', 'StreamEventType'),
 'add_write_allow': ('.write_allow', 'add_write_allow'),
 'clear_write_allow': ('.write_allow', 'clear_write_allow'),
 'is_write_allowed': ('.write_allow', 'is_write_allowed'),
 'list_write_allow': ('.write_allow', 'list_write_allow'),
 'add_cmd_allow': ('.cmd_allow', 'add_cmd_allow'),
 'allow_all_commands': ('.cmd_allow', 'allow_all_commands'),
 'clear_cmd_allow': ('.cmd_allow', 'clear_cmd_allow'),
 'is_cmd_allowed': ('.cmd_allow', 'is_cmd_allowed'),
 'list_cmd_allow': ('.cmd_allow', 'list_cmd_allow'),
 'remove_cmd_allow': ('.cmd_allow', 'remove_cmd_allow'),
 'get_api_provider': ('.config', 'get_api_provider'),
 'llm_base_url': ('.config', 'llm_base_url'),
 'embedding_base_url': ('.config', 'embedding_base_url')}

__all__ = list(_EXPORTS)

def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(name)
    module, attr = _EXPORTS[name]
    value = getattr(import_module(module, __name__), attr)
    globals()[name] = value
    return value
