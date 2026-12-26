from app.utility.base_obfuscator import BaseObfuscator


class Obfuscation(BaseObfuscator):

    @property
    def supported_platforms(self):
        # 'windows' is intentionally absent: the PowerShell path has never been
        # exercised on Windows, so this obfuscator does not claim a platform it
        # cannot stand behind.
        return dict(
            darwin=['sh'],
            linux=['sh']
        )

    """ EXECUTORS """

    def sh(self, link):
        raise NotImplementedError(self._refusal('sh'))

    def psh(self, link):
        raise NotImplementedError(self._refusal('psh'))

    """ PRIVATE """

    @staticmethod
    def _refusal(executor):
        return ('caesar cipher cannot build a runnable %s command: the previous command only '
                'printed the decoded text and never ran it, so the step was reported as a '
                'success that did nothing. The step is refused instead.' % executor)
