from random import randint

from app.utility.base_obfuscator import BaseObfuscator

ALPHABET_SIZE = 26
LOWER = ''.join(chr(ord('a') + i) for i in range(ALPHABET_SIZE))
UPPER = ''.join(chr(ord('A') + i) for i in range(ALPHABET_SIZE))


class Obfuscation(BaseObfuscator):
    """Hides a command with a Caesar cipher: each letter moves by a random number of places, and other signs stay."""

    @property
    def supported_platforms(self):
        """The shells that this obfuscator has a method for, by the platform of the agent."""
        return dict(
            darwin=['sh'],
            linux=['sh'],
            windows=['psh']
        )

    """ EXECUTORS """

    def sh(self, link):
        """Encode the command for sh. Each call uses another shift.

        :param link: step with the command in base64
        :return: command that decodes the text with tr and runs it
        """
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
        """Encode the command for PowerShell. Each call uses another shift.

        :param link: step with the command in base64
        :return: command that moves the letters back and runs the text
        """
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
        """Return the alphabet moved by shift places. The letters that leave the start come at the end."""
        return alphabet[shift:] + alphabet[:shift]

    @classmethod
    def _encipher(cls, text, shift):
        """Return text with each letter of A to Z moved by shift places. Other signs stay as they are."""
        table = str.maketrans(LOWER + UPPER, cls._rotate(LOWER, shift) + cls._rotate(UPPER, shift))
        return text.translate(table)

    @staticmethod
    def _sh_single_quote(s):
        """Return the text s in single quotes for sh, with every quote inside of it kept."""
        return "'" + s.replace("'", "'\\''") + "'"

    @staticmethod
    def _psh_single_quote(s):
        """Return the text s in single quotes for PowerShell, with every quote inside of it doubled."""
        return "'" + s.replace("'", "''") + "'"
