import json
import logging
import re

from app.objects.secondclass.c_fact import Fact
from app.objects.secondclass.c_relationship import Relationship
from app.utility.base_parser import BaseParser


class Parser(BaseParser):
    """
    Parse vulnerable-template enumeration from either certipy (Linux, JSON) or
    Certify (Windows, text) and emit identical per-ESC facts, so the enumerate
    ability is OS-agnostic and the downstream request abilities branch the same
    way regardless of which tool ran.

        esc1.template.name  --issued_by-->  esc1.ca.name
        esc2.template.name  --issued_by-->  esc2.ca.name
        esc3.template.name  --issued_by-->  esc3.ca.name
        esc4.template.name  --issued_by-->  esc4.ca.name

    certipy emits per-ESC vulnerability labels directly in JSON. Certify's
    find /vulnerable output lists templates by AD name only, so the ESC class is
    derived here from the same signals both tools use (Certified Pre-Owned):
      ESC1: msPKI-Certificate-Name-Flag has ENROLLEE_SUPPLIES_SUBJECT AND a
            client-auth-capable EKU (Client Authentication / Smart Card Logon /
            PKINIT Client Authentication / Any Purpose).
      ESC2: pkiextendedkeyusage has 'Any Purpose' (or no EKU, which Certify prints
            as '<null>' or as nothing). Also flagged ESC3, matching certipy,
            because an Any Purpose cert is agent-capable.
      ESC3: pkiextendedkeyusage has 'Certificate Request Agent'.
      ESC4: a low-privileged principal (e.g. Domain Users) appears under any of
            the dangerous Object Control permissions (Full Control / WriteOwner /
            WriteDacl / WriteProperty / WriteProperty Principals).

    The dual-flag on ESC2 (also emitting esc3.template.name) is deliberate and
    matches the Linux fact set, so the ESC3 branch fires for the Any Purpose
    template on both platforms.

    A template that no CA offers gives no fact, because no certificate can be
    requested from it. certipy lists such templates for ESC4 as well.
    """

    SUPPORTED = ("ESC1", "ESC2", "ESC3", "ESC4")

    # Low-priv principals that make an Object-Control permission an ESC4 signal.
    LOWPRIV = ("domain users", "authenticated users", "everyone", "users")
    CLIENT_AUTH_EKUS = ("client authentication", "smart card logon",
                        "pkinit client authentication", "any purpose")

    def __init__(self, parser_info):
        """Keep what the parser gets for one step.

        :param parser_info: dictionary with the mappers, the used_facts and the source_facts
        """
        super().__init__(parser_info)
        self.mappers = parser_info['mappers']
        self.used_facts = parser_info['used_facts']
        self.log = logging.getLogger('Parser')

    def parse(self, blob):
        """Read the certificate templates from the output, as the report of Certify or else as the JSON of certipy.

        :param blob: output of the command; anything but a text gives nothing
        :return: list of relationships from a template to its CA
        """
        if not isinstance(blob, str):
            return []
        # Detect format: certipy is JSON, Certify is a text report.
        if 'Vulnerable Certificates Templates' in blob or '[*] Action: Find certificate templates' in blob:
            return self._parse_certify(blob)
        return self._parse_certipy(blob)

    # ---------- Linux / certipy (JSON) ----------
    def _parse_certipy(self, blob):
        """Read the JSON of certipy. A template without a name or a CA is left out.

        :param blob: output of certipy, also with text around the JSON
        :return: list of relationships from a template to its first CA, empty if there is no JSON
        """
        relationships = []
        try:
            data = json.loads(self._strip_to_json(blob))
        except (ValueError, TypeError):
            self.log.warning('ADCS esc_find: output was not valid JSON and not a Certify report.')
            return relationships
        # certipy can emit a bare JSON list (e.g. [] when nothing vulnerable was
        # found), which json.loads parses fine but has no .get. Bail cleanly
        # instead of raising AttributeError.
        if not isinstance(data, dict):
            return relationships
        templates = data.get('Certificate Templates')
        if not isinstance(templates, dict):
            return relationships
        for _, entry in templates.items():
            if not isinstance(entry, dict):
                continue
            name = entry.get('Template Name')
            cas = entry.get('Certificate Authorities')
            vulns = entry.get('[!] Vulnerabilities') or {}
            if not name or not cas or not isinstance(cas, list) or not isinstance(vulns, dict):
                continue
            for esc in vulns:
                self._emit(relationships, esc.strip().upper(), name, cas[0])
        return relationships

    # ---------- Windows / Certify (text) ----------
    def _parse_certify(self, blob):
        """Read the report of Certify, one block for each template. A block without a template name or a CA is left out.

        :param blob: the report
        :return: list of relationships from a template to its CA
        """
        relationships = []
        # Split into per-template blocks. Each starts at a 'CA Name' line.
        # Keep it simple and robust: slice on the 'Template Name' anchor.
        blocks = re.split(r'\n(?=\s*CA Name\s*:)', blob)
        for b in blocks:
            name = self._field(b, 'Template Name')
            ca_full = self._field(b, 'CA Name')
            if not name or not ca_full:
                continue
            # Certify prints CA as HOST\CA-NAME; certipy facts use the CA-NAME
            # only, so take the part after the last backslash to stay symmetric.
            ca = ca_full.split('\\')[-1] if '\\' in ca_full else ca_full

            # The source of Certify 1.1.0 has the first label, its README the second.
            name_flags = self._field(b, 'msPKI-Certificate-Name-Flag') or self._field(b, 'msPKI-Certificates-Name-Flag')
            ekus = self._field(b, 'pkiextendedkeyusage')
            classes = self._classify(b, name_flags, ekus)
            for esc in classes:
                self._emit(relationships, esc, name, ca)
        return relationships

    def _classify(self, block, name_flags, ekus):
        """Return the set of ESC classes, such as ESC1, that a template belongs to. The class docstring has the rules.

        :param block: part of the report for this template
        :param name_flags: text of its name flags, or None
        :param ekus: text of its extended key usages, empty if it has none, or None if the report has no such line
        """
        classes = set()
        nf = (name_flags or '').lower()
        eku = (ekus or '').lower()
        no_eku = ekus in ('', '<null>')
        has_client_auth = no_eku or any(k in eku for k in self.CLIENT_AUTH_EKUS)

        # ESC1: enrollee supplies subject + client-auth EKU
        if 'enrollee_supplies_subject' in nf and has_client_auth:
            classes.add('ESC1')
        # ESC2: Any Purpose (or no EKU). Also dual-flag ESC3 like certipy.
        if 'any purpose' in eku or no_eku:
            classes.add('ESC2')
            classes.add('ESC3')
        # ESC3: Certificate Request Agent
        if 'certificate request agent' in eku:
            classes.add('ESC3')
        # ESC4: a low-priv principal under any dangerous Object Control right
        if self._esc4(block):
            classes.add('ESC4')
        return classes

    def _esc4(self, block):
        """Tell if the block of a template gives a group of ordinary users the right to change the template."""
        # Look only within the Object Control Permissions section for a
        # dangerous right granted to a low-priv principal.
        oc = block.split('Object Control Permissions', 1)
        if len(oc) < 2:
            return False
        section = oc[1].lower()
        danger_labels = ('full control principals', 'writeowner principals',
                        'writedacl principals', 'writeproperty principals')
        for label in danger_labels:
            # capture the lines belonging to this label until the next label
            m = re.search(re.escape(label) + r'\s*:(.*?)(?=\n\s*\w[\w ]*principals\s*:|\n\s*owner\s*:|\Z)',
                        section, re.S)
            # Each line has DOMAIN\name, then the SID, sometimes without a blank between them.
            if m and any(name.strip() in self.LOWPRIV for name in re.findall(r'([^\\\n]+?)\s*s-1-', m.group(1))):
                return True
        return False

    def _field(self, block, label):
        """The text behind a label on the same line, or None without that label."""
        m = re.search(re.escape(label) + r'\s*:(.*)', block)
        return m.group(1).strip() if m else None

    def _emit(self, relationships, esc_key, name, ca):
        """Add the relationship from a template to its CA to the list, if the class is one of SUPPORTED.

        :param relationships: list that is added to
        :param esc_key: ESC class in capitals; it begins the names of both traits
        :param name: name of the template
        :param ca: name of the CA
        """
        if esc_key not in self.SUPPORTED:
            return
        prefix = esc_key.lower()
        relationships.append(
            Relationship(source=Fact('{}.template.name'.format(prefix), name),
                        edge='issued_by',
                        target=Fact('{}.ca.name'.format(prefix), ca))
        )
        self.log.debug('ADCS esc_find: {} vulnerable template {!r} on CA {!r}'
                    .format(esc_key, name, ca))

    @staticmethod
    def _strip_to_json(blob):
        """Return the part of blob from the first { to the last }, or blob itself if there is no such part."""
        if not isinstance(blob, str):
            return blob
        start = blob.find('{'); end = blob.rfind('}')
        if start == -1 or end == -1 or end < start:
            return blob
        return blob[start:end + 1]
