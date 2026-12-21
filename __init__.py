"""Chat-to-Action Tracker (CAT).

The board itself is a sidebar button (desktop/plugin.js) plus a backend (dashboard/plugin_api.py) and only reads. This
package also registers the by-hand capture: the `/cat` command, the `cat_catch` tool and a skill that tells the model
when to use it. Those are the only things that can save anything, and only after the owner makes a choice.
"""
from pathlib import Path

_HERE = Path(__file__).resolve().parent


def register(ctx):
    import sys
    if str(_HERE) not in sys.path:
        sys.path.insert(0, str(_HERE))
    from cat_tracker import cat_chat, cat_live, cat_settings

    cat = cat_chat.Cat(inject=getattr(ctx, 'inject_message', None))
    ctx.register_command(
        'cat', cat.command, description='Catch ideas, decisions and to-dos from this chat. You choose what counts.',
        args_hint='catch | status | live on|off | nightly on|off | byhand on|off | keep <code> | skip <code>')
    ctx.register_tool(
        name='cat_catch', toolset='cat', schema=cat_chat.TOOL_SCHEMA, handler=cat.tool,
        check_fn=lambda: any(cat_settings.load()[k] for k in cat_settings.SWITCHES), description='Suggest ideas, decisions and to-dos from a chat (preview only); the user chooses what to save by typing /cat.', emoji='🐱')
    # Live listener: a few lines of guidance with each message, only while its switch is on (read fresh every time).
    ctx.register_hook('pre_llm_call', cat_live.hook())
    ctx.register_skill('catch-this-chat', _HERE / 'skills' / 'catch-this-chat' / 'SKILL.md',
                       description='Use when asked to catch this chat: preview ideas, decisions and to-dos; save only what the user chooses.')
