from plugins.stockpile.app.requirements.base_requirement import BaseRequirement


class Requirement(BaseRequirement):

    async def enforce(self, link, operation):
        """
        Given a mounting link, verify the selected agent can reach the target.
        :param link
        :param operation
        :return: True if it complies, False if it doesn't
        """
        relationships = await operation.all_relationships()
        for uf in link.used:
            if self.enforcements['source'] == uf.trait:
                for r in self._get_relationships(uf, relationships):
                    # a relationship from a fact source has no link in this operation
                    if any(link.host == x.host for x in operation.chain if r in x.relationships):
                        return True
        return False
