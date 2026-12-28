from app.objects.secondclass.c_fact import Fact
from app.objects.secondclass.c_relationship import Relationship
from app.utility.base_parser import BaseParser


class Parser(BaseParser):
    """Finds the open ports in the output of nmap. If the command used a fact of a trait, that value is taken."""

    def parse(self, blob):
        relationships = []
        for match in self.line(blob):
            port = self._locate_port(match)
            if port:
                for mp in self.mappers:
                    source = self.set_value(mp.source, port, self.used_facts)
                    target = self.set_value(mp.target, port, self.used_facts)
                    relationships.append(
                        Relationship(source=Fact(mp.source, source),
                                     edge=mp.edge,
                                     target=Fact(mp.target, target))
                    )
        return relationships

    @staticmethod
    def _locate_port(line):
        """Return the number at the start of a line of nmap that says open, or None for any other line."""
        try:
            if 'open' in line:
                port = line.split()[0].split('/')[0]
                return int(port)
        except Exception:  # nosec B110
            pass
