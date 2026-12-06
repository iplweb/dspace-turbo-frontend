"""Trzy poprawki citeproc-py 0.13, bez których style CSL z repozytorium
citation-style-language dają błędne cytowania. Każdą pokrywa test
(tests/test_cytowania.py); po aktualizacji citeproc-py sprawdź, czy są nadal
potrzebne.

1. ``initialize="false"`` w ``cs:name`` (MLA, Chicago): pełne imiona, nie inicjały.
2. ``cs:substitute``: zmienna użyta zamiast autora nie pojawia się drugi raz
   („Nowak, P. (red.). Tytuł (P. Nowak, red.)”), także gdy ``cs:names`` siedzi
   w ``cs:choose`` (Chicago); takie ``cs:names`` bez własnego ``cs:name`` bierze
   format nazwisk z zewnętrznego ``cs:names`` (CSL 1.0.2, „Substitute”).
3. ``cs:group`` z ``cs:choose``: liczą się zmienne wybranej gałęzi, nie
   wszystkich (APA, praca dyplomowa z ``genre``: bez „(Publication)”).
"""

from citeproc import model as M

_initialize = M.Name.initialize
_names_process = M.Names.process


def _initialize_poprawione(self, given, mark, context):
    if self.get("initialize") == "false":
        return given
    return _initialize(self, given, mark, context)


def _zewnetrzne_names(element):
    znalezione = element.xpath_search("./ancestor::cs:substitute[1]/parent::cs:names")
    return znalezione[0] if znalezione else None


def _names_process_poprawione(self, item, names_context=None, context=None, **kw):
    if names_context is None and self.name is None:
        names_context = _zewnetrzne_names(self)
    stlumione = (context if context is not None else self).get_layout().repressed
    stlumione = stlumione.get(self.tag, [])
    zmienne = self.get("variable")
    zostaja = [z for z in zmienne.split() if z not in stlumione]
    if not zostaja:
        raise M.VariableError
    if len(zostaja) == len(zmienne.split()):
        return _names_process(self, item, names_context, context, **kw)
    self.set("variable", " ".join(zostaja))
    try:
        return _names_process(self, item, names_context, context, **kw)
    finally:
        self.set("variable", zmienne)


def _stlum(element, context):
    lista = context.get_layout().repressed.setdefault(element.tag, [])
    lista += (element.get("variable") or "").split()


def _substitute_render(self, item, context=None, **kwargs):
    for child in self.getchildren():
        try:
            if isinstance(child, M.Names) and child.name is None:
                names = self.xpath_search("./parent::cs:names[1]")[0]
                text = child.render(
                    item, names_context=names, context=context, **kwargs
                )
            else:
                text = child.render(item, context=context, **kwargs)
        except M.VariableError:
            continue
        if text:
            # Tłumimy element, który dał tekst, i każde names w nim (choose).
            _stlum(child, context)
            for e in child.iterdescendants():
                if isinstance(e, M.Names):
                    _stlum(e, context)
            return text
    return None


def _galaz(choose, item, context, delimiter, kwargs):
    """(wybrana gałąź cs:choose, jej tekst); (None, None), gdy żadna."""
    for galaz in choose.getchildren():
        try:
            return galaz, galaz.render(
                item, context=context, delimiter=delimiter, **kwargs
            )
        except M.ConditionFailed:
            continue
    return None, None


def _group_process(self, item, context=None, **kwargs):
    """Jak Group.process w citeproc-py, ale cs:choose woła zmienne tylko przez
    wybraną gałąź: grupa z samym tekstem stałym z choose i pustą zmienną znika
    (APA: „(Publication)”), grupa z samym tekstem stałym zostaje (IEEE: „[Online]”)."""
    output = []
    variable_called = False
    variable_rendered = False
    delimiter = self.get("delimiter", "")
    for child in self.iterchildren():
        if not isinstance(child, M.Choose):
            variable_called = variable_called or child.calls_variable()
        try:
            if isinstance(child, M.Choose):
                galaz, child_text = _galaz(child, item, context, delimiter, kwargs)
                wola = galaz is not None and galaz.calls_variable()
                variable_called = variable_called or wola
            else:
                child_text = child.render(item, context=context, **kwargs)
                wola = child.calls_variable()
            if child_text is not None:
                output.append(child_text)
                variable_rendered = variable_rendered or wola
        except M.VariableError:
            pass
    if output and (not variable_called or variable_rendered):
        return self.join(output)
    raise M.VariableError


def zastosuj():
    M.Name.initialize = _initialize_poprawione
    M.Names.process = _names_process_poprawione
    M.Substitute.render = _substitute_render
    M.Group.process = _group_process
