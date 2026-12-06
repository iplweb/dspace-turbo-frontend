"""Nazwy gotowych zestawów (klucze i18n z edytora wyglądu dspace-iplweb)."""

from django.utils.translation import pgettext_lazy

NAZWY = {
    "dspace": pgettext_lazy("appearance.preset.dspace.name", "Classic DSpace"),
    "avantgarde": pgettext_lazy("appearance.preset.avantgarde.name", "Avant-garde"),
    "gallery": pgettext_lazy("appearance.preset.gallery.name", "Gallery / Museum"),
    "archive": pgettext_lazy("appearance.preset.archive.name", "Archive"),
    "university": pgettext_lazy("appearance.preset.university.name", "University"),
    "nordic": pgettext_lazy("appearance.preset.nordic.name", "Scandinavian"),
    "night": pgettext_lazy("appearance.preset.night.name", "Night"),
    "modern": pgettext_lazy("appearance.preset.modern.name", "Modern"),
    "minimal": pgettext_lazy("appearance.preset.minimal.name", "Minimal"),
    "library": pgettext_lazy("appearance.preset.library.name", "Digital library"),
    "lab": pgettext_lazy("appearance.preset.lab.name", "Open science lab"),
    "journal": pgettext_lazy("appearance.preset.journal.name", "Scientific journal"),
    "heritage": pgettext_lazy("appearance.preset.heritage.name", "National heritage"),
    "editorial": pgettext_lazy("appearance.preset.editorial.name", "Editorial"),
    "brutalist": pgettext_lazy("appearance.preset.brutalist.name", "Brutalist"),
    "accessible": pgettext_lazy("appearance.preset.accessible.name", "High contrast"),
}


def nazwa_zestawu(identyfikator):
    return str(NAZWY.get(identyfikator, identyfikator))
