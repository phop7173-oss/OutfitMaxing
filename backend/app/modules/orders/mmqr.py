"""MMQR (EMVCo merchant-presented QR) payload handling.

The owner pastes the shop's static merchant MMQR payload (the text encoded
in the QR issued by their bank/wallet) into Admin settings. For each order
we derive a dynamic payload from it: point-of-initiation ``12`` (dynamic),
tag ``54`` set to the exact order total in whole MMK, and tag ``62``
subtag ``01`` (bill/reference number) set to the order code, with the
CRC16 recomputed. The customer scans that QR in their own banking/wallet
app; generating the QR moves no money and confirms nothing -- payment is
still verified manually by staff against the real merchant account.

This module is pure string handling: no I/O, no payment-provider calls.
All validation failures raise ``ValueError`` with a message safe to show
to the owner/customer.
"""

# EMV tag ids this module reads or writes. Everything else (merchant name
# 59, city 60, language template 64, ...) is preserved exactly as issued.
_MERCHANT_ACCOUNT_TAGS = frozenset(f"{n:02d}" for n in range(26, 52))  # 26..51
# Tags that must appear at most once for the payload to be unambiguous.
# 01/54/62 may repeat in a pasted payload; build_dynamic_payload normalises
# them (first position kept, later duplicates dropped) instead of rejecting.
_SINGLETON_TAGS = ("00", "53", "58", "63")
_MAX_VALUE_LENGTH = 99  # EMV lengths are two digits.


def crc16_ccitt(data: str) -> int:
    """CRC-16/CCITT-FALSE: poly 0x1021, init 0xFFFF, no reflection/xorout.

    This is the checksum EMV QR payloads carry in tag 63, computed over
    the whole payload up to and including the literal ``6304``.
    """
    crc = 0xFFFF
    for byte in data.encode("utf-8"):
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def parse_tlv(payload: str) -> list[tuple[str, str]]:
    """Parse an EMV TLV string into ordered ``(tag, value)`` pairs.

    Order and duplicate tags are preserved. Raises ``ValueError`` on any
    structural problem (non-digit tag/length, truncated value, trailing
    characters) rather than guessing.
    """
    if not isinstance(payload, str) or not payload:
        raise ValueError("MMQR payload is empty")
    fields: list[tuple[str, str]] = []
    pos = 0
    while pos < len(payload):
        if pos + 4 > len(payload):
            raise ValueError("MMQR payload is truncated (incomplete tag/length)")
        tag, length_text = payload[pos : pos + 2], payload[pos + 2 : pos + 4]
        if not tag.isdigit() or not length_text.isdigit():
            raise ValueError(f"MMQR payload has a non-numeric tag/length at position {pos}")
        length = int(length_text)
        start, end = pos + 4, pos + 4 + length
        if end > len(payload):
            raise ValueError(f"MMQR tag {tag} declares {length} characters but is truncated")
        fields.append((tag, payload[start:end]))
        pos = end
    return fields


def _encode(fields: list[tuple[str, str]]) -> str:
    parts = []
    for tag, value in fields:
        if len(value) > _MAX_VALUE_LENGTH:
            raise ValueError(f"MMQR tag {tag} exceeds the 99-character EMV limit")
        parts.append(f"{tag}{len(value):02d}{value}")
    return "".join(parts)


def _values(fields: list[tuple[str, str]], tag: str) -> list[str]:
    return [value for field_tag, value in fields if field_tag == tag]


def validate_static_payload(payload: str) -> None:
    """Check a pasted merchant payload is a usable MMQR static payload.

    Requires: payload format indicator ``00`` = ``01``, a merchant account
    template (tag 26, or 27-51), currency ``53`` = ``104`` (MMK), country
    ``58`` = ``MM``, and tag ``63`` last with a valid CRC. Raises
    ``ValueError`` with a clear message otherwise. Outer whitespace from
    pasting is ignored.
    """
    if not isinstance(payload, str) or not payload.strip():
        raise ValueError("MMQR payload is empty")
    payload = payload.strip()
    fields = parse_tlv(payload)

    for tag in _SINGLETON_TAGS:
        if len(_values(fields, tag)) > 1:
            raise ValueError(f"MMQR payload contains duplicate tag {tag}")

    format_indicator = _values(fields, "00")
    if format_indicator != ["01"]:
        raise ValueError("MMQR payload must start with tag 00 = 01 (payload format indicator)")

    merchant_tags = [tag for tag, value in fields if tag in _MERCHANT_ACCOUNT_TAGS and value]
    if not merchant_tags:
        raise ValueError(
            "MMQR payload has no merchant account tag (26-51); "
            "paste the merchant QR payload issued by your bank/wallet"
        )
    if len(merchant_tags) != len(set(merchant_tags)):
        raise ValueError("MMQR payload contains a duplicate merchant account tag")

    currency = _values(fields, "53")
    if currency != ["104"]:
        raise ValueError("MMQR payload currency (tag 53) must be 104 (MMK)")

    country = _values(fields, "58")
    if country != ["MM"]:
        raise ValueError("MMQR payload country (tag 58) must be MM (Myanmar)")

    if fields[-1][0] != "63":
        raise ValueError("MMQR payload must end with the CRC tag 63")
    crc_value = fields[-1][1]
    if len(crc_value) != 4 or any(ch not in "0123456789abcdefABCDEF" for ch in crc_value):
        raise ValueError("MMQR CRC (tag 63) must be 4 hexadecimal characters")
    expected = f"{crc16_ccitt(payload[:-4]):04X}"
    if crc_value.upper() != expected:
        raise ValueError(
            "MMQR payload CRC check failed; the payload was copied incompletely or altered"
        )


def _set_field(fields: list[tuple[str, str]], tag: str, value: str) -> list[tuple[str, str]]:
    """Set ``tag`` to ``value``: replace the first occurrence in place and
    drop later duplicates, or insert it in ascending tag order (before
    tag 62/63, which always trail) when absent."""
    result: list[tuple[str, str]] = []
    placed = False
    for field_tag, field_value in fields:
        if field_tag == tag:
            if not placed:
                result.append((tag, value))
                placed = True
            # Later duplicates of a tag we own are dropped, never kept.
        else:
            result.append((field_tag, field_value))
    if not placed:
        insert_at = len(result)
        for index, (field_tag, _value) in enumerate(result):
            if field_tag > tag:
                insert_at = index
                break
        result.insert(insert_at, (tag, value))
    return result


def _merged_additional_data(fields: list[tuple[str, str]], reference: str) -> str:
    """Tag 62 value with subtag 01 set to ``reference``.

    Other subtags from every existing tag 62 are preserved in order; an
    existing subtag 01 is replaced in place (duplicates dropped), or
    appended when absent. The merged value must fit the 99-char limit.
    """
    subtags: list[tuple[str, str]] = []
    for value in _values(fields, "62"):
        try:
            subtags.extend(parse_tlv(value))
        except ValueError as exc:
            raise ValueError(f"MMQR additional data (tag 62) is malformed: {exc}") from exc
    merged: list[tuple[str, str]] = []
    placed = False
    for subtag, subvalue in subtags:
        if subtag == "01":
            if not placed:
                merged.append(("01", reference))
                placed = True
        else:
            merged.append((subtag, subvalue))
    if not placed:
        merged.append(("01", reference))
    encoded = _encode(merged)
    if len(encoded) > _MAX_VALUE_LENGTH:
        raise ValueError(
            "MMQR additional data (tag 62) would exceed the 99-character EMV limit "
            "with this reference"
        )
    return encoded


def build_dynamic_payload(static_payload: str, amount_mmk: int, reference: str) -> str:
    """Derive a per-order dynamic payload from the static merchant payload.

    Sets tag 01 to ``12`` (dynamic), tag 54 to ``amount_mmk`` (whole kyat,
    no decimals), merges ``reference`` into tag 62 subtag 01, removes the
    old CRC and appends a recomputed tag 63. Every other tag -- including
    merchant name (59), city (60) and language template (64) -- is
    preserved exactly, in its original position.
    """
    validate_static_payload(static_payload)
    if isinstance(amount_mmk, bool) or not isinstance(amount_mmk, int) or amount_mmk <= 0:
        raise ValueError("MMQR amount must be a positive whole number of kyat")
    if not isinstance(reference, str) or not reference.strip():
        raise ValueError("MMQR reference must not be empty")
    reference = reference.strip()
    if len(reference) > _MAX_VALUE_LENGTH:
        raise ValueError("MMQR reference exceeds the 99-character EMV limit")

    fields = parse_tlv(static_payload.strip())
    fields = [(tag, value) for tag, value in fields if tag != "63"]
    additional_data = _merged_additional_data(fields, reference)
    fields = _set_field(fields, "01", "12")
    fields = _set_field(fields, "54", str(amount_mmk))
    fields = _set_field(fields, "62", additional_data)
    body = _encode(fields) + "6304"
    return body + f"{crc16_ccitt(body):04X}"
