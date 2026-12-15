"""HL7 v2.x message model: parse, build, escape (lecture 7).

A message is a list of segments separated by carriage returns (``\\r``). Each
segment is fields separated by ``|``; a field may repeat (``~``) and has
components (``^``) and sub-components (``&``). ``\\`` is the escape character.
MSH is special: MSH-1 is the field separator itself and MSH-2 the other four
encoding characters, so field numbering in MSH is shifted by one.

Positions use the usual notation: ``PID-5-1`` = segment PID, field 5,
component 1 (all 1-based), and ``PID-3[2]-1`` picks the second repetition.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

SEGMENT_SEPARATOR = "\r"


@dataclass(frozen=True)
class Encoding:
    field: str = "|"
    component: str = "^"
    repetition: str = "~"
    escape: str = "\\"
    subcomponent: str = "&"

    @property
    def msh2(self) -> str:
        return f"{self.component}{self.repetition}{self.escape}{self.subcomponent}"


DEFAULT = Encoding()


def escape(text: str, enc: Encoding = DEFAULT) -> str:
    """Escape the delimiter characters inside a data value (HL7 2.5 §2.7)."""
    e = enc.escape
    out = []
    for ch in text:
        if ch == enc.escape:
            out.append(f"{e}E{e}")
        elif ch == enc.field:
            out.append(f"{e}F{e}")
        elif ch == enc.component:
            out.append(f"{e}S{e}")
        elif ch == enc.repetition:
            out.append(f"{e}R{e}")
        elif ch == enc.subcomponent:
            out.append(f"{e}T{e}")
        elif ch in "\r\n":
            out.append(f"{e}.br{e}")
        else:
            out.append(ch)
    return "".join(out)


def unescape(text: str, enc: Encoding = DEFAULT) -> str:
    e = re.escape(enc.escape)
    mapping = {
        "F": enc.field,
        "S": enc.component,
        "R": enc.repetition,
        "E": enc.escape,
        "T": enc.subcomponent,
        ".br": "\n",
    }

    def repl(match: re.Match[str]) -> str:
        code = match.group(1)
        if code in mapping:
            return mapping[code]
        if code.startswith("X") and len(code) > 1:  # hexadecimal data
            try:
                return bytes.fromhex(code[1:]).decode("latin-1")
            except ValueError:
                return match.group(0)
        return match.group(0)

    return re.sub(f"{e}(\\.br|[FSRET]|X[0-9A-Fa-f]+){e}", repl, text)


@dataclass
class Segment:
    """One segment. ``fields[0]`` is the segment name; ``fields[n]`` is field n."""

    fields: list[str] = field(default_factory=list)
    enc: Encoding = DEFAULT

    @property
    def name(self) -> str:
        return self.fields[0] if self.fields else ""

    def raw_field(self, number: int) -> str:
        if self.name == "MSH":
            if number == 1:
                return self.enc.field
            if number == 2:
                return self.enc.msh2
            # MSH-3 is stored at index 2 because MSH-1 is the separator itself.
            index = number - 1
        else:
            index = number
        return self.fields[index] if 0 <= index < len(self.fields) else ""

    def get(
        self,
        number: int,
        component: int | None = None,
        repetition: int = 1,
        sub: int | None = None,
    ) -> str:
        raw = self.raw_field(number)
        if self.name == "MSH" and number in (1, 2):
            return raw
        reps = raw.split(self.enc.repetition)
        if repetition > len(reps):
            return ""
        value = reps[repetition - 1]
        if component is not None:
            parts = value.split(self.enc.component)
            value = parts[component - 1] if component <= len(parts) else ""
            if sub is not None:
                subs = value.split(self.enc.subcomponent)
                value = subs[sub - 1] if sub <= len(subs) else ""
        return unescape(value, self.enc)

    def repetitions(self, number: int) -> list[str]:
        raw = self.raw_field(number)
        return [r for r in raw.split(self.enc.repetition)] if raw else []

    def encode(self) -> str:
        if self.name == "MSH":
            return (
                "MSH"
                + self.enc.field
                + self.enc.field.join([self.enc.msh2, *self.fields[2:]])
            )
        return self.enc.field.join(self.fields).rstrip(self.enc.field) or self.name


_POSITION = re.compile(
    r"^([A-Z][A-Z0-9]{2})(?:\[(\d+)\])?-(\d+)(?:\[(\d+)\])?(?:-(\d+))?(?:-(\d+))?$"
)


@dataclass
class Message:
    segments: list[Segment] = field(default_factory=list)
    enc: Encoding = DEFAULT

    # ----- reading -----
    def all(self, name: str) -> list[Segment]:
        return [s for s in self.segments if s.name == name]

    def segment(self, name: str, occurrence: int = 1) -> Segment | None:
        found = self.all(name)
        return found[occurrence - 1] if occurrence <= len(found) else None

    def get(self, position: str) -> str:
        """Read a value such as ``PID-5-1``, ``PID-3[2]-1`` or ``OBX[2]-5``."""
        match = _POSITION.match(position)
        if not match:
            raise ValueError(f"Bad HL7 position: {position}")
        name, occ, fld, rep, comp, sub = match.groups()
        seg = self.segment(name, int(occ or 1))
        if seg is None:
            return ""
        return seg.get(
            int(fld),
            int(comp) if comp else None,
            int(rep or 1),
            int(sub) if sub else None,
        )

    @property
    def message_type(self) -> str:
        """``ADT^A04`` style type (MSH-9-1 ^ MSH-9-2)."""
        code = self.get("MSH-9-1")
        event = self.get("MSH-9-2")
        return f"{code}^{event}" if event else code

    @property
    def control_id(self) -> str:
        return self.get("MSH-10")

    def encode(self) -> str:
        return (
            SEGMENT_SEPARATOR.join(s.encode() for s in self.segments)
            + SEGMENT_SEPARATOR
        )

    def to_tree(self) -> list[dict]:
        """Segments, fields and components with their names, for the inspector UI."""
        from app.hl7.definitions import field_name, segment_name

        tree = []
        for index, seg in enumerate(self.segments, start=1):
            count = len(seg.fields) if seg.name != "MSH" else len(seg.fields) + 1
            fields = []
            for number in range(1, count):
                raw = seg.raw_field(number)
                if raw == "":
                    continue
                components = (
                    [unescape(c, self.enc) for c in raw.split(self.enc.component)]
                    if seg.name != "MSH" or number > 2
                    else [raw]
                )
                fields.append(
                    {
                        "position": f"{seg.name}-{number}",
                        "name": field_name(seg.name, number),
                        "value": (
                            unescape(raw, self.enc)
                            if number > 2 or seg.name != "MSH"
                            else raw
                        ),
                        "components": components if len(components) > 1 else [],
                        "repetitions": (
                            len(raw.split(self.enc.repetition))
                            if number > 2 or seg.name != "MSH"
                            else 1
                        ),
                    }
                )
            tree.append(
                {
                    "index": index,
                    "segment": seg.name,
                    "description": segment_name(seg.name),
                    "fields": fields,
                }
            )
        return tree


class Hl7ParseError(ValueError):
    pass


def parse(raw: str | bytes) -> Message:
    """Parse one HL7 v2 message (accepts \\r, \\n or \\r\\n between segments)."""
    text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
    text = text.strip("\x0b\x1c\r\n ")
    if not text.startswith("MSH"):
        raise Hl7ParseError("A message must start with an MSH segment.")
    if len(text) < 8:
        raise Hl7ParseError("The MSH segment is too short.")
    enc = Encoding(
        field=text[3],
        component=text[4],
        repetition=text[5],
        escape=text[6],
        subcomponent=text[7],
    )
    if (
        len({enc.field, enc.component, enc.repetition, enc.escape, enc.subcomponent})
        != 5
    ):
        raise Hl7ParseError(
            "MSH-1/MSH-2 must define five different delimiter characters."
        )
    lines = [line for line in re.split(r"\r\n|\r|\n", text) if line.strip()]
    segments = []
    for line in lines:
        if not re.match(r"^[A-Z][A-Z0-9]{2}", line):
            raise Hl7ParseError(f"Not a segment: {line[:20]!r}")
        parts = line.split(enc.field)
        if parts[0] == "MSH":
            # parts[1] is MSH-2; keep the stored list as [MSH, MSH-2, MSH-3, ...].
            segments.append(Segment(["MSH", *parts[1:]], enc))
        else:
            segments.append(Segment(parts, enc))
    return Message(segments, enc)


# ----- building -----

FieldValue = str | list[str] | list[list[str]] | None


def _render(value: FieldValue, enc: Encoding) -> str:
    """str → escaped value; [a, b] → components a^b; [[..], [..]] → repetitions."""
    if value is None:
        return ""
    if isinstance(value, str):
        return escape(value, enc)
    if value and isinstance(value[0], list):
        parts = [_render(v, enc) for v in value]  # type: ignore[arg-type]
        return enc.repetition.join(parts)
    return enc.component.join(escape(str(v or ""), enc) for v in value).rstrip(
        enc.component
    )


def segment(name: str, *values: FieldValue, enc: Encoding = DEFAULT) -> Segment:
    """Build a segment; ``values[0]`` is field 1 (for MSH, field 3)."""
    if name == "MSH":
        return Segment(["MSH", enc.msh2, *[_render(v, enc) for v in values]], enc)
    return Segment([name, *[_render(v, enc) for v in values]], enc)
