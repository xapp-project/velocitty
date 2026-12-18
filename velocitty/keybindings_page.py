import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gtk
from xapp.util import l10n

from velocitty import GETTEXT_DOMAIN, keybindings
from velocitty.keybindings import ACTIONS, GOTO_TAB, SEND_TEXT

_ = l10n(GETTEXT_DOMAIN)

SECTIONS = [keybindings.GENERAL, keybindings.TERMINAL, keybindings.TABS, keybindings.TEXT]
# What can be chosen in the dialog, in alphabetical order: (name, label)
CHOICES = sorted([(name, label) for name, (_section, label, _action) in ACTIONS.items()]
                 + [(GOTO_TAB, _("Go to Tab…")), (SEND_TEXT, _("Send Text…"))],
                 key=lambda choice: choice[1].casefold())
# Keys that type something are only shortcuts together with one of these modifiers
COMMAND_MODIFIERS = (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK
                     | Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.META_MASK)
TYPING_KEYS = (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab, Gdk.KEY_BackSpace)


def types_text(keyval):
    """Whether pressing this key alone types something: bound alone, it would stop typing."""
    character = Gdk.keyval_to_unicode(keyval)
    return keyval in TYPING_KEYS or (character != 0 and chr(character).isprintable())


def sort_key(item):
    """By section, then in the order of ACTIONS, which keeps related ones together. The tab
    numbers come last, in numerical order."""
    trigger, (name, argument) = item
    names = list(ACTIONS)
    section = SECTIONS.index(keybindings.section(name))
    if name in ACTIONS:
        return section, names.index(name), 0, trigger
    return section, len(names), argument if name == GOTO_TAB else 0, trigger


class ShortcutDialog(Adw.Dialog):
    """Adds a shortcut, or changes one: record the keys, then choose what they do."""

    def __init__(self, bindings, on_save, trigger=None, action=None):
        super().__init__(title=_("Edit Shortcut") if trigger else _("Add Shortcut"), content_width=440)
        self.bindings = bindings
        self.on_save = on_save
        self.original = trigger
        self.trigger = trigger
        self.recording = False
        self.hint = ""

        header = Adw.HeaderBar(show_start_title_buttons=False, show_end_title_buttons=False)
        cancel = Gtk.Button(label=_("Cancel"))
        cancel.connect("clicked", lambda *_: self.force_close())
        header.pack_start(cancel)
        self.save_button = Gtk.Button(label=_("Add") if trigger is None else _("Save"),
                                      css_classes=["suggested-action"])
        self.save_button.connect("clicked", self.on_save_clicked)
        header.pack_end(self.save_button)

        # Shown for as long as the keys are taken, whatever else is going on in the dialog
        self.warning = Gtk.Box(spacing=12, visible=False, css_classes=["card"])
        icon = Gtk.Image(icon_name="xsi-dialog-warning-symbolic", css_classes=["warning"],
                         margin_start=12, margin_top=12, margin_bottom=12, valign=Gtk.Align.CENTER)
        self.warning_label = Gtk.Label(wrap=True, xalign=0, hexpand=True, margin_end=12,
                                       margin_top=12, margin_bottom=12, css_classes=["warning"])
        self.warning.append(icon)
        self.warning.append(self.warning_label)

        group = Adw.PreferencesGroup(description=_("In text, \\e is the Escape key, \\n is Enter and \\t is Tab."))
        self.key_row = Adw.ActionRow(title=_("Shortcut"))
        self.key_label = Adw.ShortcutLabel(accelerator=trigger or "", disabled_text=_("Not set"),
                                           valign=Gtk.Align.CENTER)
        self.record_button = Gtk.Button(valign=Gtk.Align.CENTER)
        self.record_button.connect("clicked", self.on_record_clicked)
        self.key_row.add_suffix(self.key_label)
        self.key_row.add_suffix(self.record_button)
        group.add(self.key_row)

        self.action_row = Adw.ComboRow(title=_("Action"),
                                       model=Gtk.StringList.new([label for _name, label in CHOICES]))
        self.action_row.connect("notify::selected", self.on_action_changed)
        group.add(self.action_row)
        self.number_row = Adw.SpinRow.new_with_range(1, 99, 1)
        self.number_row.set_title(_("Tab Number"))
        self.number_row.connect("notify::value", self.update)
        group.add(self.number_row)
        self.text_row = Adw.EntryRow(title=_("Text"))
        self.text_row.connect("changed", self.update)
        group.add(self.text_row)

        name, argument = action or ("new-tab", None)
        self.action_row.set_selected([n for n, _label in CHOICES].index(name))
        if name == GOTO_TAB:
            self.number_row.set_value(argument)
        elif name == SEND_TEXT:
            self.text_row.set_text(keybindings.escape(argument))

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=12, margin_bottom=24,
                       margin_start=12, margin_end=12, hexpand=True)
        body.append(self.warning)
        body.append(group)
        view = Adw.ToolbarView(content=body)
        view.add_top_bar(header)
        self.set_child(view)
        self.set_default_widget(self.save_button)

        # In the capture phase: while recording, no key must reach a button or an entry
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_key_pressed)
        self.add_controller(keys)
        self.on_action_changed()

    # -- recording -----------------------------------------------------------

    def set_recording(self, recording):
        self.recording = recording
        # Escape is a key like any other while recording, so it must not close the dialog
        self.set_can_close(not recording)
        self.hint = _("Click the button again to cancel") if recording else ""
        if recording:
            self.record_button.grab_focus()
        self.update()

    def on_record_clicked(self, button):
        self.set_recording(not self.recording)

    def on_key_pressed(self, controller, keyval, keycode, state):
        if not self.recording:
            return False
        if controller.get_current_event().is_modifier():
            return True   # wait for the key that goes with it
        modifiers = state & Gtk.accelerator_get_default_mod_mask()
        # The key without Shift: that is how an accelerator is written (Ctrl+Shift+t, not Ctrl+T)
        found, base, _group, _level, _consumed = Gdk.Display.get_default().translate_key(
            keycode, Gdk.ModifierType(0), controller.get_group())
        base = Gdk.keyval_to_lower(base if found else keyval)
        if types_text(base) and not modifiers & COMMAND_MODIFIERS:
            self.hint = _("A key that types needs Ctrl, Alt or Super")
            self.update()
            return True
        try:
            self.trigger = keybindings.normalize(Gtk.accelerator_name(base, modifiers))
        except ValueError:
            return True
        self.set_recording(False)
        return True

    # -- the form ------------------------------------------------------------

    def action(self):
        """(name, argument) as chosen, or None while it is not complete."""
        name = CHOICES[self.action_row.get_selected()][0]
        if name == GOTO_TAB:
            return name, int(self.number_row.get_value())
        if name == SEND_TEXT:
            text = keybindings.unescape(self.text_row.get_text())
            return (name, text) if text else None
        return name, None

    def on_action_changed(self, *_args):
        name = CHOICES[self.action_row.get_selected()][0]
        self.number_row.set_visible(name == GOTO_TAB)
        self.text_row.set_visible(name == SEND_TEXT)
        self.update()

    def update(self, *_args):
        self.key_label.set_accelerator(self.trigger or "")
        self.key_row.set_subtitle(self.hint)
        self.record_button.set_label(_("Press the keys…") if self.recording else _("Record"))
        taken = self.bindings.get(self.trigger) if self.trigger != self.original else None
        self.warning.set_visible(taken is not None)
        if taken:
            self.warning_label.set_label(
                _("This shortcut is already used for “%s”. Saving it here replaces that one.")
                % keybindings.label(*taken))
        self.save_button.set_sensitive(bool(self.trigger) and self.action() is not None)

    def on_save_clicked(self, button):
        self.on_save(self.original, self.trigger, self.action())
        self.force_close()


class ShortcutsPage(Gtk.Box):
    """The shortcuts in effect. Every change is saved at once, and removing one can be undone."""

    def __init__(self, settings):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.settings = settings
        self.bindings = keybindings.load(settings)[0]
        self.groups = []

        bar = Gtk.Box(spacing=6, margin_top=8, margin_bottom=8, margin_start=12, margin_end=12)
        add_button = Gtk.Button(child=Adw.ButtonContent(icon_name="xsi-list-add-symbolic",
                                                        label=_("Add Shortcut…")))
        add_button.connect("clicked", lambda *_: self.edit())
        self.restore_button = Gtk.Button(label=_("Restore Defaults"))
        self.restore_button.connect("clicked", lambda *_: self.confirm_restore())
        bar.append(add_button)
        bar.append(Gtk.Box(hexpand=True))
        bar.append(self.restore_button)
        self.append(bar)
        self.append(Gtk.Separator())

        self.page = Adw.PreferencesPage()
        self.toasts = Adw.ToastOverlay(child=self.page, vexpand=True)
        self.append(self.toasts)

        self.handler = settings.connect("changed::" + keybindings.SETTING, self.on_setting_changed)
        self.connect("unrealize", self.on_gone)
        self.refresh()

    # What Adw.PreferencesPage has, for the sidebar of Preferences
    def get_title(self):
        return _("Keyboard Shortcuts")

    def get_icon_name(self):
        return "xsi-input-keyboard-symbolic"

    def on_gone(self, *_args):
        if self.handler:
            self.settings.disconnect(self.handler)
            self.handler = 0

    def on_setting_changed(self, *_args):
        self.bindings = keybindings.load(self.settings)[0]
        self.refresh()

    def refresh(self):
        for group in self.groups:
            self.page.remove(group)
        self.groups = []
        sections = {title: [] for title in SECTIONS}
        for item in sorted(self.bindings.items(), key=sort_key):
            sections[keybindings.section(item[1][0])].append(item)
        for title in SECTIONS:
            if not sections[title]:
                continue
            group = Adw.PreferencesGroup(title=title)
            for trigger, action in sections[title]:
                group.add(self.shortcut_row(trigger, action))
            self.groups.append(group)
            self.page.add(group)
        self.restore_button.set_sensitive(self.bindings != keybindings.defaults())

    def shortcut_row(self, trigger, action):
        row = Adw.ActionRow(title=keybindings.label(*action), use_markup=False, activatable=True)
        row.add_suffix(Adw.ShortcutLabel(accelerator=trigger, valign=Gtk.Align.CENTER))
        remove = Gtk.Button(icon_name="xsi-edit-delete-symbolic", valign=Gtk.Align.CENTER,
                            tooltip_text=_("Remove"), css_classes=["flat"])
        remove.connect("clicked", lambda *_: self.remove_shortcut(trigger))
        row.add_suffix(remove)
        row.connect("activated", lambda *_: self.edit(trigger, action))
        return row

    # -- changes -------------------------------------------------------------

    def store(self, bindings):
        self.settings.set_strv(keybindings.SETTING, keybindings.changes(bindings))

    def edit(self, trigger=None, action=None):
        ShortcutDialog(self.bindings, self.add_shortcut, trigger, action).present(self.get_root())

    def add_shortcut(self, old, trigger, action):
        bindings = dict(self.bindings)
        bindings.pop(old, None)
        bindings.pop(trigger, None)
        bindings[trigger] = action
        self.store(bindings)

    def remove_shortcut(self, trigger):
        action = self.bindings[trigger]
        bindings = dict(self.bindings)
        del bindings[trigger]
        self.store(bindings)
        toast = Adw.Toast(title=_("Removed “%s”") % keybindings.label(*action), button_label=_("Undo"),
                          use_markup=False)
        toast.connect("button-clicked", lambda *_: self.undo_remove(trigger, action))
        self.toasts.add_toast(toast)

    def undo_remove(self, trigger, action):
        if trigger not in self.bindings:   # unless something else has taken the key since
            self.add_shortcut(None, trigger, action)

    def confirm_restore(self):
        dialog = Adw.AlertDialog(heading=_("Restore Default Shortcuts?"),
                                 body=_("Your changes to the shortcuts will be lost."))
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("restore", _("Restore"))
        dialog.set_response_appearance("restore", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_close_response("cancel")
        dialog.connect("response", self.on_restore_response)
        dialog.present(self.get_root())

    def on_restore_response(self, dialog, response):
        if response == "restore":
            self.settings.reset(keybindings.SETTING)
