from random import randint

from app.utility.base_obfuscator import BaseObfuscator

ALPHABET_SIZE = 26
LOWER = ''.join(chr(ord('a') + i) for i in range(ALPHABET_SIZE))
UPPER = ''.join(chr(ord('A') + i) for i in range(ALPHABET_SIZE))


class Obfuscation(BaseObfuscator):

    @property
    def supported_platforms(self):
        return dict(
            darwin=['sh'],
            linux=['sh'],
            windows=['psh']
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
        plaintext = self.decode_bytes(link.command)
        shift = randint(1, ALPHABET_SIZE - 1)  # nosec B311
        ciphertext = self._encipher(plaintext, shift)
        quoted = self._psh_single_quote(ciphertext)
        # Shift each ASCII letter back by `shift` (wrapping within its own case,
        # normalised so PowerShell's signed % never yields a negative index) and
        # run the decoded command with Invoke-Expression. Non-letters pass through.
        return (
            '$s=' + str(shift) + ';'
            '$d=-join (' + quoted + ').ToCharArray().ForEach({'
            '$c=[int]$_;'
            'if ($c -ge 97 -and $c -le 122) { [char](97 + ((($c - 97 - $s) % 26 + 26) % 26)) }'
            'elseif ($c -ge 65 -and $c -le 90) { [char](65 + ((($c - 65 - $s) % 26 + 26) % 26)) }'
            'else { [char]$c }});'
            'Invoke-Expression $d')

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

    @staticmethod
    def _psh_single_quote(s):
        return "'" + s.replace("'", "''") + "'"
