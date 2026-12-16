"""The language server: what an editor needs that a json schema cannot say.

A schema is per file and static. It cannot know that an ``axis`` has to name an axis declared
in another component's file, that exactly one component may produce a name, or that a unit has
to match what every other declarer says. Those are the checks, and the checks need the whole
project resolved - which is what this package brings into the editor.

It does not replace the published schemas. They keep doing structure, this does meaning, and
an editor runs both against one document without either knowing about the other.

Nothing is imported here: a module under this package is loaded by importing it, and importing one
of them does not bring up the server.
"""
