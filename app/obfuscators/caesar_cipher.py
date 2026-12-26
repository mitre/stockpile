from random import randint

from app.utility.base_obfuscator import BaseObfuscator

ALPHABET_SIZE = 26
LOWER = ''.join(chr(ord('a') + i) for i in range(ALPHABET_SIZE))
UPPER = ''.join(chr(ord('A') + i) for i in range(ALPHABET_SIZE))


class Obfuscation(BaseObfuscator):

    @property
    def supported_platforms(self):
        # 'windows'/psh is intentionally absent: the PowerShell executor cannot
        # be exercised on the project's build machines, so this obfuscator
        # claims only the platforms it is tested on.
        return dict(
            darwin=['sh'],
            linux=['sh']
        )

    """ EXECUTORS """

    def sh(self, link):
        plaintext = self.decode_bytes(link.command)
        shift = randint(1, ALPHABET_SIZE - 1)  # nosec B311
        ciphertext = self._encipher(plaintext, shift)
        cipher_alphabet = self._rotate(LOWER, shift) + self._rotate(UPPER, shift)
        plain_alphabet = LOWER + UPPER
        # Decode the caesar cipher back to the plaintext command and run it:
        # tr maps each shifted letter to its plain letter, then eval executes
        # the result. Non-letters are carried through unchanged.
        return 'eval "$(printf %%s %s | tr %s %s)"' % (
            self._sh_single_quote(ciphertext),
            self._sh_single_quote(cipher_alphabet),
            self._sh_single_quote(plain_alphabet))

    def psh(self, link):
        raise NotImplementedError(
            'caesar cipher has no verified PowerShell executor; windows is not a supported platform.')

    """ PRIVATE """

    @staticmethod
    def _rotate(alphabet, shift):
        return alphabet[shift:] + alphabet[:shift]

    @classmethod
    def _encipher(cls, text, shift):
        table = str.maketrans(LOWER + UPPER, cls._rotate(LOWER, shift) + cls._rotate(UPPER, shift))
        return text.translate(table)

    @staticmethod
    def _sh_single_quote(s):
        return "'" + s.replace("'", "'\\''") + "'"
