#!/usr/bin/env python3
"""Make an isolated Wild ARMs 5 test card with a donor field spawn.

The source save supplies story, party, equipment, and items. The donor supplies
only the field spawn block and its matching location label. The result is a
diagnostic candidate until the game loads it and movement is verified.
"""

import argparse
import binascii
import hashlib
import json
import math
from pathlib import Path
import struct

import save_archive


SAVE_BYTES = 10240
SAVE_VERSION = 3
# Matched against six independent in-game payloads before editing any save.
CHECKSUM_XOR = 0xCB98
LABEL_PLACE_AT = 8
SPAWN_AT = 0x23B0
SPAWN_END = 0x23D8
SPAWN_PLACE_AT = 0x23D0
SPAWN_ROOM_AT = 0x23D4
STATE_RAM_AT = 1476
# PS2STATE v9 EE RAM: 20-byte header plus 1456 bytes of machine metadata.
STATE_FIELD_AT = STATE_RAM_AT + 0x43C180
STATE_PLAYER_AT = STATE_RAM_AT + 0x44BEC0


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def preserved_digest(data: bytes) -> str:
    masked = bytearray(data)
    for start, end in ((0, 2), (LABEL_PLACE_AT, LABEL_PLACE_AT + 2), (SPAWN_AT, SPAWN_END)):
        masked[start:end] = b"\0" * (end - start)
    return digest(masked)


def checksum(data: bytes) -> int:
    return binascii.crc_hqx(data[4:], 0) ^ CHECKSUM_XOR


def check_save(data: bytes, label: str) -> None:
    if len(data) != SAVE_BYTES:
        raise ValueError(f"{label}: expected a {SAVE_BYTES}-byte save")
    if struct.unpack_from("<H", data, 2)[0] != SAVE_VERSION:
        raise ValueError(f"{label}: unsupported save version")
    if struct.unpack_from("<H", data)[0] != checksum(data):
        raise ValueError(f"{label}: game-save checksum mismatch")
    if struct.unpack_from("<H", data, LABEL_PLACE_AT)[0] != struct.unpack_from("<H", data, SPAWN_PLACE_AT)[0]:
        raise ValueError(f"{label}: displayed and spawn locations differ")
    position = struct.unpack_from("<fff", data, SPAWN_AT)
    if not all(math.isfinite(v) and abs(v) < 100000 for v in position):
        raise ValueError(f"{label}: invalid field position")


def read_field_state(path: Path) -> tuple[int, int, tuple[float, float, float]]:
    with path.open("rb") as stream:
        header = stream.read(12)
        if header[:8] != b"PS2STATE" or len(header) != 12 or struct.unpack_from("<I", header, 8)[0] != 9:
            raise ValueError("donor state must be a PS2STATE v9 file")
        stream.seek(STATE_FIELD_AT)
        place, room = struct.unpack("<II", stream.read(8))
        stream.seek(STATE_PLAYER_AT)
        position = struct.unpack("<fff", stream.read(12))
    if place > 65535 or room > 65535 or not all(math.isfinite(v) and abs(v) < 100000 for v in position):
        raise ValueError("donor state has an invalid field location")
    if position == (0.0, 0.0, 0.0):
        raise ValueError("donor state has no live field-player position")
    return place, room, position


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--card", required=True, type=Path, help="source memory card; never modified")
    parser.add_argument("--slot", required=True, help="source BASLUS-21615 save directory")
    donor_source = parser.add_mutually_exclusive_group(required=True)
    donor_source.add_argument("--donor-save", type=Path, help="extracted 10 KB game save")
    donor_source.add_argument("--donor-card", type=Path, help="memory card containing donor save")
    parser.add_argument("--donor-slot", help="BASLUS-21615 directory on donor card")
    parser.add_argument("--donor-state", type=Path,
                        help="read place, room, and coordinates from a live PS2STATE v9 field")
    parser.add_argument("--position", nargs=3, type=float, metavar=("X", "Y", "Z"),
                        help="override donor field position after copying its location")
    parser.add_argument("--place-id", type=lambda s: int(s, 0),
                        help="override donor place ID in both save label and spawn block")
    parser.add_argument("--room-id", type=lambda s: int(s, 0),
                        help="override donor room index within its place")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--name", required=True)
    args = parser.parse_args()

    project = Path(__file__).resolve().parent.parent
    allowed = (project / "work" / "visual-scenarios").resolve()
    output = args.output_dir.resolve()
    if output == allowed or not output.is_relative_to(allowed) or output.exists():
        parser.error(f"output must be a new folder beneath {allowed}")
    if not args.slot.startswith("BASLUS-21615"):
        parser.error("slot must name a Wild ARMs 5 save")

    card = args.card.resolve(strict=True)
    if bool(args.donor_card) != bool(args.donor_slot):
        parser.error("--donor-card requires --donor-slot and vice versa")
    if args.donor_card:
        donor_path = args.donor_card.resolve(strict=True)
        _, donor_saves = save_archive.read_card(donor_path)
        donor_matches = [content for slot_entry, _, files in donor_saves
                         if save_archive.entry_name(slot_entry) == args.donor_slot
                         for file_entry, content in files
                         if save_archive.entry_name(file_entry) == args.donor_slot]
        if len(donor_matches) != 1:
            parser.error(f"expected one donor payload for {args.donor_slot}, found {len(donor_matches)}")
        donor = donor_matches[0]
    else:
        donor_path = args.donor_save.resolve(strict=True)
        donor = donor_path.read_bytes()
    check_save(donor, "donor")
    if args.position and not all(math.isfinite(v) and abs(v) < 100000 for v in args.position):
        parser.error("field position must contain finite coordinates within 100000 units")
    if args.place_id is not None and not 0 <= args.place_id <= 65535:
        parser.error("place ID must fit in an unsigned 16-bit value")
    if args.room_id is not None and not 0 <= args.room_id <= 65535:
        parser.error("room ID must fit in an unsigned 16-bit value")
    if args.donor_state and (args.position or args.place_id is not None or args.room_id is not None):
        parser.error("--donor-state cannot be combined with explicit field overrides")
    state_path = args.donor_state.resolve(strict=True) if args.donor_state else None
    try:
        field_from_state = read_field_state(state_path) if state_path else None
    except (OSError, ValueError, struct.error) as exc:
        parser.error(str(exc))
    place_id = field_from_state[0] if field_from_state else args.place_id
    room_id = field_from_state[1] if field_from_state else args.room_id
    position = field_from_state[2] if field_from_state else args.position
    roots, saves = save_archive.read_card(card)
    found = []
    replaced = []
    for slot_entry, dots, files in saves:
        slot_name = save_archive.entry_name(slot_entry)
        updated = []
        for file_entry, content in files:
            if slot_name == args.slot and save_archive.entry_name(file_entry) == args.slot:
                check_save(content, "source")
                found.append(content)
                candidate = bytearray(content)
                candidate[LABEL_PLACE_AT:LABEL_PLACE_AT + 2] = donor[LABEL_PLACE_AT:LABEL_PLACE_AT + 2]
                candidate[SPAWN_AT:SPAWN_END] = donor[SPAWN_AT:SPAWN_END]
                if place_id is not None:
                    struct.pack_into("<H", candidate, LABEL_PLACE_AT, place_id)
                    struct.pack_into("<H", candidate, SPAWN_PLACE_AT, place_id)
                if room_id is not None:
                    struct.pack_into("<I", candidate, SPAWN_ROOM_AT, room_id)
                if position:
                    struct.pack_into("<fff", candidate, SPAWN_AT, *position)
                struct.pack_into("<H", candidate, 0, checksum(candidate))
                content = bytes(candidate)
                check_save(content, "candidate")
            updated.append((file_entry, content))
        replaced.append((slot_entry, dots, updated))
    if len(found) != 1:
        parser.error(f"expected one payload for {args.slot}, found {len(found)}")

    output.mkdir(parents=True)
    candidate_card = output / "card.ps2"
    candidate_card.write_bytes(save_archive.build_card(roots, replaced))
    save_archive.validate_card(candidate_card)
    _, verified_saves = save_archive.read_card(candidate_card)
    expected_payload = next(content for slot_entry, _, files in replaced
                            if save_archive.entry_name(slot_entry) == args.slot
                            for file_entry, content in files
                            if save_archive.entry_name(file_entry) == args.slot)
    actual_payload = next(content for slot_entry, _, files in verified_saves
                          if save_archive.entry_name(slot_entry) == args.slot
                          for file_entry, content in files
                          if save_archive.entry_name(file_entry) == args.slot)
    if actual_payload != expected_payload:
        raise ValueError("rebuilt memory card changed the edited save payload")
    (output / "save.bin").write_bytes(expected_payload)
    source = found[0]
    if preserved_digest(source) != preserved_digest(expected_payload):
        raise ValueError("edited save changed data outside checksum, label, and spawn")
    manifest = {
        "name": args.name,
        "status": "candidate; validate in-game load and movement",
        "method": "checksum-correct memory-card save spawn transplant",
        "source_card": str(card), "source_card_sha256": digest(card.read_bytes()),
        "source_slot": args.slot, "source_save_sha256": digest(source),
        "donor_source": str(donor_path), "donor_slot": args.donor_slot,
        "donor_save_sha256": digest(donor),
        "donor_state": str(state_path) if state_path else None,
        "donor_state_sha256": digest(state_path.read_bytes()) if state_path else None,
        "source_place_id": struct.unpack_from("<H", source, SPAWN_PLACE_AT)[0],
        "donor_place_id": struct.unpack_from("<H", donor, SPAWN_PLACE_AT)[0],
        "requested_place_id": args.place_id,
        "source_room_id": struct.unpack_from("<I", source, SPAWN_ROOM_AT)[0],
        "donor_room_id": struct.unpack_from("<I", donor, SPAWN_ROOM_AT)[0],
        "requested_room_id": args.room_id,
        "source_position_xyz": struct.unpack_from("<fff", source, SPAWN_AT),
        "donor_position_xyz": struct.unpack_from("<fff", donor, SPAWN_AT),
        "requested_position_xyz": args.position,
        "applied_place_id": struct.unpack_from("<H", expected_payload, SPAWN_PLACE_AT)[0],
        "applied_room_id": struct.unpack_from("<I", expected_payload, SPAWN_ROOM_AT)[0],
        "applied_position_xyz": struct.unpack_from("<fff", expected_payload, SPAWN_AT),
        "card": str(candidate_card), "card_sha256": digest(candidate_card.read_bytes()),
        "save_sha256": digest(expected_payload),
        "preserved_payload_sha256": preserved_digest(expected_payload),
        "changed_byte_count": sum(a != b for a, b in zip(source, expected_payload)),
        "edited_byte_ranges": ["0x8-0x9", "0x23b0-0x23d7", "0x0-0x1 checksum"],
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(output / "manifest.json")


if __name__ == "__main__":
    main()
