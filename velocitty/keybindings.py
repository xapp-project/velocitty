"""The keyboard shortcuts: the defaults, and the changes the user made to them. Those are kept
in the "keybindings" setting, as a list of "key=action" strings, and are edited in Preferences."""
import re

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk
from xapp.util import l10n

from velocitty import GETTEXT_DOMAIN

_ = l10n(GETTEXT_DOMAIN)

SETTING = "keybindings"

GENERAL, TERMINAL, TABS, TEXT = _("General"), _("Terminal"), _("Tabs"), _("Send Text")

# name: (section, label, the action it runs). Bound as they are, without an argument.
ACTIONS = {
    "new-tab": (GENERAL, _("New Tab"), "win.new-tab"),
    "new-window": (GENERAL, _("New Window"), "app.new-window"),
    "close-tab": (GENERAL, _("Close Tab"), "win.close-tab"),
    "customize-tab": (GENERAL, _("Customize Tab"), "win.customize-tab"),
    "custom-tabs": (GENERAL, _("View Custom Tabs"), "win.custom-tabs"),
    "overview": (GENERAL, _("View All Tabs"), "win.overview"),
    "main-menu": (GENERAL, _("Main Menu"), "win.main-menu"),
    "fullscreen": (GENERAL, _("Full Screen"), "win.fullscreen"),
    "preferences": (GENERAL, _("Preferences"), "app.preferences"),
    "shortcuts": (GENERAL, _("Keyboard Shortcuts"), "win.shortcuts"),
    "quit": (GENERAL, _("Quit"), "app.quit"),
    "copy": (TERMINAL, _("Copy"), "win.copy"),
    "paste": (TERMINAL, _("Paste"), "win.paste"),
    "copy-last": (TERMINAL, _("Copy Last Output"), "win.copy-last"),
    "select-all": (TERMINAL, _("Select All"), "win.select-all"),
    "find": (TERMINAL, _("Find"), "win.find"),
    "context-menu": (TERMINAL, _("Context Menu"), "win.context-menu"),
    "zoom-in": (TERMINAL, _("Zoom In"), "win.zoom-in"),
    "zoom-out": (TERMINAL, _("Zoom Out"), "win.zoom-out"),
    "zoom-reset": (TERMINAL, _("Reset Zoom"), "win.zoom-reset"),
    "scroll-page-up": (TERMINAL, _("Scroll Page Up"), "win.scroll-page-up"),
    "scroll-page-down": (TERMINAL, _("Scroll Page Down"), "win.scroll-page-down"),
    "scroll-top": (TERMINAL, _("Scroll to Top"), "win.scroll-top"),
    "scroll-bottom": (TERMINAL, _("Scroll to Bottom"), "win.scroll-bottom"),
    "previous-tab": (TABS, _("Previous Tab"), "win.previous-tab"),
    "next-tab": (TABS, _("Next Tab"), "win.next-tab"),
    "last-tab": (TABS, _("Last Active Tab"), "win.last-tab"),
    "move-tab-left": (TABS, _("Move Tab Left"), "win.move-tab-left"),
    "move-tab-right": (TABS, _("Move Tab Right"), "win.move-tab-right"),
}

# Actions that take an argument: name: (action, how the argument is read)
GOTO_TAB, SEND_TEXT = "goto-tab", "send-text"
PARAMETERS = {GOTO_TAB: "win.goto-tab", SEND_TEXT: "win.send-text"}

UNBIND = "unbind"

DEFAULTS = [
    ("<Ctrl><Shift>t", "new-tab"),
    ("<Ctrl><Shift>n", "new-window"),
    ("<Ctrl><Shift>w", "close-tab"),
    ("F2", "customize-tab"),
    ("F3", "custom-tabs"),
    ("F4", "overview"),
    ("F10", "main-menu"),
    ("F11", "fullscreen"),
    ("<Ctrl>comma", "preferences"),
    ("<Ctrl><Shift>question", "shortcuts"),
    ("<Ctrl><Shift>q", "quit"),
    ("<Ctrl><Shift>c", "copy"),
    ("<Ctrl><Shift>v", "paste"),
    ("<Ctrl><Shift>a", "select-all"),
    ("<Ctrl><Shift>f", "find"),
    ("<Shift>F10", "context-menu"),
    ("Menu", "context-menu"),
    ("<Ctrl>plus", "zoom-in"),
    ("<Ctrl>equal", "zoom-in"),
    ("<Ctrl>KP_Add", "zoom-in"),
    ("<Ctrl>minus", "zoom-out"),
    ("<Ctrl>KP_Subtract", "zoom-out"),
    ("<Ctrl>0", "zoom-reset"),
    ("<Ctrl>KP_0", "zoom-reset"),
    ("<Ctrl>Page_Up", "previous-tab"),
    ("<Ctrl><Shift>Tab", "previous-tab"),
    ("<Ctrl>Page_Down", "next-tab"),
    ("<Ctrl>Tab", "next-tab"),
    ("<Ctrl>End", "last-tab"),
    ("<Ctrl><Shift>Page_Up", "move-tab-left"),
    ("<Ctrl><Shift>Page_Down", "move-tab-right"),
] + [("<Alt>%d" % (n % 10), "%s:%d" % (GOTO_TAB, n)) for n in range(1, 11)]

MODIFIERS = {"ctrl": "<Ctrl>", "control": "<Ctrl>", "shift": "<Shift>", "alt": "<Alt>",
             "super": "<Super>", "meta": "<Meta>"}

ESCAPES = {"e": "\x1b", "n": "\n", "r": "\r", "t": "\t", "\\": "\\"}
ESCAPE_PATTERN = re.compile(r"\\(x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|[enrt\\])")
UNESCAPED = {value: "\\" + key for key, value in ESCAPES.items()}


def unescape(text):
    """The text of a send-text binding: \\e \\n \\r \\t \\\\ \\xHH and \\uHHHH are replaced."""
    def replace(match):
        code = match.group(1)
        return chr(int(code[1:], 16)) if code[0] in "xu" else ESCAPES[code]
    return ESCAPE_PATTERN.sub(replace, text)


def escape(text):
    """The opposite of unescape: what is typed in the setting, and in the editor."""
    return "".join(UNESCAPED.get(c) or ("\\x%02x" % ord(c) if ord(c) < 32 or ord(c) == 127 else c) for c in text)


def normalize(text):
    """A trigger written as <Ctrl><Shift>t or as ctrl+shift+t, in GTK's own spelling.
    Raises ValueError when it is not a key with modifiers."""
    text = text.strip()
    if "<" not in text:
        *modifiers, key = text.split("+")
        try:
            text = "".join(MODIFIERS[modifier.strip().lower()] for modifier in modifiers) + key.strip()
        except KeyError as error:
            raise ValueError(_("unknown modifier %s") % error)
    try:
        trigger = Gtk.ShortcutTrigger.parse_string(text)
    except TypeError:
        trigger = None
    if not isinstance(trigger, Gtk.KeyvalTrigger) or not trigger.get_keyval():
        raise ValueError(_("%s is not a key") % text)
    return trigger.to_string()


def parse_action(text):
    """(name, argument) from "new-tab", "goto-tab:3" or "send-text:ls\\n". Raises ValueError."""
    name, separator, argument = text.partition(":")
    name = name.strip()
    if (name == UNBIND or name in ACTIONS) and not separator:
        return name, None
    if name == GOTO_TAB and separator:
        if not argument.strip().isdigit() or int(argument) < 1:
            raise ValueError(_("%s needs a tab number, from 1") % GOTO_TAB)
        return name, int(argument)
    if name == SEND_TEXT and argument:
        return name, unescape(argument)
    raise ValueError(_("unknown action %s") % text.strip())


def format_action(name, argument):
    """The opposite of parse_action."""
    if name == GOTO_TAB:
        return "%s:%d" % (name, argument)
    if name == SEND_TEXT:
        return "%s:%s" % (name, escape(argument))
    return name


def label(name, argument):
    if name == GOTO_TAB:
        return _("Switch to Tab %d") % argument
    if name == SEND_TEXT:
        return escape(argument)
    return ACTIONS[name][1]


def section(name):
    return TEXT if name == SEND_TEXT else TABS if name == GOTO_TAB else ACTIONS[name][0]


def detailed_name(name, argument):
    """The name of the Gio action, with its argument, as GTK accelerators want it."""
    if name in PARAMETERS:
        variant = GLib.Variant.new_string(argument) if name == SEND_TEXT else GLib.Variant.new_int32(argument)
        return Gio.Action.print_detailed_name(PARAMETERS[name], variant)
    return ACTIONS[name][2]


def resolve(entries):
    """The shortcuts in effect once the changes in these "key=action" strings are made to the
    defaults. Returns ({trigger: (name, argument)}, [error messages])."""
    bindings, errors = {}, []
    for trigger, action in DEFAULTS:
        bindings[normalize(trigger)] = parse_action(action)
    for entry in entries:
        try:
            trigger, separator, action = entry.partition("=")
            if not separator:
                raise ValueError(_("expected: key=action"))
            trigger, action = normalize(trigger), parse_action(action)
            bindings.pop(trigger, None)
            if action[0] != UNBIND:
                bindings[trigger] = action
        except ValueError as error:
            errors.append("%s: %s" % (entry, error))
    return bindings, errors


def defaults():
    return resolve([])[0]


def changes(bindings):
    """The strings to keep in the setting so that resolve gives these shortcuts back."""
    original = defaults()
    entries = ["%s=%s" % (trigger, UNBIND) for trigger in original if trigger not in bindings]
    entries += ["%s=%s" % (trigger, format_action(*action))
                for trigger, action in bindings.items() if original.get(trigger) != action]
    return entries


def load(settings):
    return resolve(settings.get_strv(SETTING))
