"""A process of its own for what may take long: colors, searching, the preview. The window talks to it through work.py.

Messages go both ways as marshal data with the length in front. A kernel timer ends the process when a job takes too long, such as a
regular expression that never finishes; no code of ours has to run for that. It also ends when the window goes away.
"""

import marshal
import os
import queue
import re
import resource
import signal
import sys
import threading
from array import array

LIMITS = {"color": 20, "search": 4, "replace": 8, "preview": 10, "languages": 10}  # seconds
MEMORY = 3 << 30
MOST = 100_000      # matches that are counted and shown

jobs = queue.SimpleQueue()
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def receive(source):
    while True:
        head = source.read(8)
        body = source.read(int.from_bytes(head, "little")) if len(head) == 8 else b""
        if not body:
            os._exit(0)  # the window is gone
        jobs.put(marshal.loads(body))


def reply(**message):
    body = marshal.dumps(message)
    sys.stdout.buffer.write(len(body).to_bytes(8, "little") + body)
    sys.stdout.buffer.flush()


# -- colors ------------------------------------------------------------------------------------------------------------
documents = {}


def color(job):
    """The lines around an edit first, up to the last visible one; then the rest, unless a newer text is waiting."""
    import languages
    import lexing
    number, name = job["doc"], job["language"] or languages.detect(job["path"], job["text"])
    document = documents.get(number)
    if document is None or document.language != name:
        lexer = languages.lexer_for(name)
        reply(id=job["id"], language=name if lexer else languages.PLAIN, name=languages.name_of(name))
        if lexer is None:
            documents.pop(number, None)
            reply(id=job["id"], done=True)
            return
        document = documents[number] = lexing.Document(lexer)
        document.language = name
    lines = document.update(job["text"], job["head"], job["tail"])
    if job["settle"]:
        lines = document.everything()
    for first, colors in lines:
        reply(id=job["id"], line=first, lines=colors)
        if first + len(colors) > job["bottom"] and not jobs.empty():
            document.stopped(first + len(colors))
            reply(id=job["id"], done=False)
            return
    reply(id=job["id"], done=True)


# -- searching ---------------------------------------------------------------------------------------------------------
def pattern(job):
    text = job["pattern"] if job["regex"] else re.escape(job["pattern"])
    if job["word"]:
        text = rf"(?<!\w)(?:{text})(?!\w)"
    return re.compile(text, re.MULTILINE | (0 if job["case"] else re.IGNORECASE))


def replacement(text, regex):
    """What the user typed as a template for `match.expand`: \\1, $1, ${name}, $$, \\n and \\t mean something in a regular expression."""
    if not regex:
        return text.replace("\\", "\\\\")

    def convert(match):
        found = match.group()
        if found == "$$":
            return "$"
        if found[0] == "$":
            return rf"\g<{found[1:].strip('{}')}>"
        return found if found[1] in "gnt\\" or found[1].isdecimal() else "\\" + found
    return re.sub(r"\\.|\$\$|\$\d{1,2}|\$\{\w+\}|\\\Z", convert, text, flags=re.S)


def search(job):
    try:
        wanted = pattern(job)
    except (re.error, OverflowError, RecursionError) as error:
        reply(id=job["id"], error=str(error))
        return
    from textfile import units
    text = job["text"]
    unit, found = units(text), array("I")
    more = False
    for match in wanted.finditer(text):
        if len(found) >= 2 * MOST:
            more = True
            break
        found.extend((unit(match.start()), unit(match.end())))
    reply(id=job["id"], found=found.tobytes(), more=more)


def replace(job):
    """One new text for the range from the first to the last match, so that it is one step to undo."""
    from textfile import units
    text, limit = job["text"], job["only"]
    try:
        wanted, template = pattern(job), replacement(job["with"], job["regex"])
        unit = units(text)
        parts, first, last, count = [], None, 0, 0
        for match in wanted.finditer(text):
            if limit is not None and unit(match.start()) != limit:
                continue
            if first is None:
                first = last = match.start()
            parts += [text[last:match.start()], match.expand(template)]
            last, count = match.end(), count + 1
            if limit is not None:
                break
    except (re.error, OverflowError, RecursionError, IndexError) as error:
        reply(id=job["id"], error=str(error))
        return
    if first is None:
        reply(id=job["id"], count=0, start=0, end=0, text="")
    else:
        reply(id=job["id"], count=count, start=unit(first), end=unit(last), text="".join(parts))


def show(job):
    import preview
    reply(id=job["id"], html=preview.render(job["kind"], job["text"], job["colors"], job["texts"]))


def names(job):
    import languages
    reply(id=job["id"], languages=languages.everything())


JOBS = {"color": color, "search": search, "replace": replace, "preview": show, "languages": names}


def main():
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    signal.signal(signal.SIGALRM, signal.SIG_DFL)
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    threading.Thread(target=receive, args=(sys.stdin.buffer,), daemon=True).start()
    if "color" in sys.argv[1:]:
        import languages  # noqa: F401  (while the window is still being built)
        import lexing  # noqa: F401
    while True:
        job = jobs.get()
        if job["op"] == "close":
            documents.pop(job["doc"], None)
            continue
        signal.setitimer(signal.ITIMER_REAL, LIMITS[job["op"]])
        try:
            JOBS[job["op"]](job)
        except Exception as error:  # a lexer that stumbles over odd text must not end the others
            documents.clear()
            reply(id=job["id"], failed=f"{type(error).__name__}: {error}"[:300])
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)


if __name__ == "__main__":
    main()
