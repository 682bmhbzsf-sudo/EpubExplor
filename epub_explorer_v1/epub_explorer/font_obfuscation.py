"""
Polices obscurcies des EPUB (pas un DRM : un simple masquage par XOR, réversible par conception).

- IDPF (EPUB 3, « http://www.idpf.org/2008/embedding ») : clé = SHA-1 de l'identifiant unique
  de la publication, sans espaces ; XOR sur les 1040 premiers octets.
- Adobe (« http://ns.adobe.com/pdf/enc#RC ») : clé = 16 octets de l'UUID de l'identifiant ;
  XOR sur les 1024 premiers octets.

La liste des ressources concernées vient de META-INF/encryption.xml. Une ressource chiffrée par
un vrai DRM (autre algorithme) n'est pas touchée.
"""

from __future__ import annotations

import hashlib
import posixpath
import re
import uuid
import xml.etree.ElementTree as ET
import zipfile
from typing import Dict, Optional, Tuple

from .epub_detector import is_safe_zip_member_path

IDPF_ALGORITHM = "http://www.idpf.org/2008/embedding"
ADOBE_ALGORITHM = "http://ns.adobe.com/pdf/enc#RC"
_IDPF_LENGTH = 1040
_ADOBE_LENGTH = 1024
_MAX_XML_BYTES = 2 * 1024 * 1024


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _read_small(zf: zipfile.ZipFile, name: str) -> Optional[bytes]:
    try:
        info = zf.getinfo(name)
    except KeyError:
        return None
    if info.file_size > _MAX_XML_BYTES:
        return None
    return zf.read(name)


def _opf_path(zf: zipfile.ZipFile) -> str:
    data = _read_small(zf, "META-INF/container.xml")
    if not data:
        return ""
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return ""
    for elem in root.iter():
        if _local(elem.tag) == "rootfile":
            path = elem.attrib.get("full-path", "").strip()
            return path if path and is_safe_zip_member_path(path) else ""
    return ""


def publication_identifiers(zf: zipfile.ZipFile) -> Tuple[str, str]:
    """(identifiant unique désigné par unique-identifier, premier identifiant UUID trouvé)."""
    opf = _opf_path(zf)
    data = _read_small(zf, opf) if opf else None
    if not data:
        return "", ""
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return "", ""
    unique_ref = root.attrib.get("unique-identifier", "")
    unique = ""
    uuid_id = ""
    for elem in root.iter():
        if _local(elem.tag) != "identifier":
            continue
        text = (elem.text or "").strip()
        if not text:
            continue
        if not unique and unique_ref and elem.attrib.get("id") == unique_ref:
            unique = text
        if not uuid_id:
            candidate = re.sub(r"^urn:uuid:", "", text, flags=re.IGNORECASE)
            try:
                uuid.UUID(candidate)
                uuid_id = candidate
            except ValueError:
                pass
    return unique, uuid_id


def idpf_key(identifier: str) -> bytes:
    cleaned = re.sub(r"[\u0020\u0009\u000d\u000a]", "", identifier)
    return hashlib.sha1(cleaned.encode("utf-8")).digest()


def adobe_key(identifier: str) -> Optional[bytes]:
    try:
        return uuid.UUID(re.sub(r"^urn:uuid:", "", identifier.strip(), flags=re.IGNORECASE)).bytes
    except ValueError:
        return None


def xor_prefix(data: bytes, key: bytes, length: int) -> bytes:
    if not key:
        return data
    head = bytes(b ^ key[i % len(key)] for i, b in enumerate(data[:length]))
    return head + data[length:]


def obfuscated_resources(zf: zipfile.ZipFile) -> Dict[str, Tuple[bytes, int]]:
    """{membre de l'archive: (clé, longueur XOR)} pour les polices obscurcies déclarées."""
    data = _read_small(zf, "META-INF/encryption.xml")
    if not data:
        return {}
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return {}
    entries = []
    for enc in root.iter():
        if _local(enc.tag) != "encrypteddata":
            continue
        algorithm = ""
        uri = ""
        for child in enc.iter():
            tag = _local(child.tag)
            if tag == "encryptionmethod":
                algorithm = child.attrib.get("Algorithm", "").strip()
            elif tag == "cipherreference":
                uri = child.attrib.get("URI", "").strip()
        if algorithm in (IDPF_ALGORITHM, ADOBE_ALGORITHM) and uri:
            entries.append((algorithm, uri))
    if not entries:
        return {}
    unique, uuid_id = publication_identifiers(zf)
    result: Dict[str, Tuple[bytes, int]] = {}
    names = {n.lower(): n for n in zf.namelist()}
    for algorithm, uri in entries:
        from urllib.parse import unquote

        member = posixpath.normpath(unquote(uri).lstrip("/"))
        member = names.get(member.lower(), member)
        if algorithm == IDPF_ALGORITHM:
            if unique:
                result[member] = (idpf_key(unique), _IDPF_LENGTH)
        else:
            key = adobe_key(uuid_id or unique)
            if key:
                result[member] = (key, _ADOBE_LENGTH)
    return result


def read_member(zf: zipfile.ZipFile, member: str, table: Optional[Dict[str, Tuple[bytes, int]]] = None) -> bytes:
    """Lit un membre de l'archive, désobscurci si c'est une police déclarée dans encryption.xml."""
    data = zf.read(member)
    if table is None:
        table = obfuscated_resources(zf)
    entry = table.get(member)
    return xor_prefix(data, entry[0], entry[1]) if entry else data
