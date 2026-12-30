from textual.screen import Screen
from textual.widgets import Footer


class StableFooter(Footer):
    """Textual's Footer, rebuilt only when the keys it shows change. Textual rebuilds it on every focus change, and each
    rebuild lays the whole screen out several times: 80-190 ms on a tab switch after a click into the tab."""

    _keys: list | None = None # what the last rebuild showed

    def bindings_changed(self, screen: Screen) -> None:
        if screen is self.screen and self.is_attached and self.app.app_focus: # when Footer would rebuild
            bindings = screen.active_bindings
            keys = [(binding.key, self.app.get_key_display(binding), binding.description, binding.action, enabled, tooltip)
                    for _, binding, enabled, tooltip in bindings.values() if binding.show]
            palette = bindings.get(self.app.COMMAND_PALETTE_BINDING)
            keys.append(palette and palette[2:]) # the palette key, shown on the right, can turn on and off
            if keys == self._keys:
                return
            self._keys = keys
        super().bindings_changed(screen)
