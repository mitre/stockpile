import argparse
import datetime
import json
import os
import platform
import subprocess  # nosec B404
import socket
import time
import stat
from base64 import b64encode, b64decode

import requests
from bs4 import BeautifulSoup

REQUEST_TIMEOUT = 60
# Result status values the Caldera server accepts (see the states map in
# app/objects/secondclass/c_link.py): 0 success, 1 error, 124 timeout. Any other
# number is not a status the server knows; the real process exit code travels
# separately in `exit_code`, the same way the sandcat agent reports it.
SUCCESS_STATUS = 0
ERROR_STATUS = 1
TIMEOUT_STATUS = 124  # matches the coreutils `timeout` convention
ERROR_EXIT_CODE = -1  # used when there is no real process exit code (mirrors sandcat)


class OperationLoop:

    def __init__(self, profile):
        self.profile = profile
        self.file_download_endpoint = "/file/download"
        self.file_download_url = self.profile['server'].split('/weather')[0] + self.file_download_endpoint

    def start(self):
        """Agent loop operation:
            - Send beacon - where possible results are sent to server and next instructions retrieved
            - Instructions executed, results stored
            - sleep for set time
        """
        self.profile['results'] = []
        print('[*] Sending beacon for %s' % self.profile.get('paw', 'unknown'))
        while True:
            try:
                self._run_once()
            except Exception as e:
                print('[-] Operation loop error: %s' % e)
                time.sleep(30)

    """ PRIVATE """

    def _run_once(self):
        beacon = self._send_beacon()
        # Only drop the results the server actually accepted: a non-200 answer (or
        # no answer at all) keeps them so the next beacon can send them again,
        # instead of clearing them unconditionally and losing them.
        if getattr(beacon, 'status_code', None) == 200:
            self.profile['results'].clear()
        instructions = self._next_instructions(beacon=beacon)
        sleep = self._handle_instructions(instructions)
        time.sleep(sleep)

    def _handle_instructions(self, instructions):
        self.profile['paw'] = instructions['paw']
        for instruction in json.loads(instructions['instructions']):
            i = json.loads(instruction)
            if i['payloads']:
                self._download_payloads(i['payloads'])
            result, seconds = self._execute_instruction(i)
            self.profile['results'].append(result)
            time.sleep(seconds)
        return instructions['sleep']

    def _next_instructions(self, beacon):
        soup = BeautifulSoup(beacon.content, 'html.parser')
        instructions = soup.find(id='instructions')
        return json.loads(self._decode_bytes(instructions.contents[0]))

    def _send_beacon(self):
        return requests.post(self.profile['server'], data=self._encode_string(json.dumps(self.profile)), timeout=REQUEST_TIMEOUT)

    def _execute_instruction(self, i):
        print('[+] Running instruction: %s' % i['id'])
        cmd = self._decode_bytes(i['command'])
        execution_timestamp = datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%SZ')
        status, exit_code = SUCCESS_STATUS, 0
        try:
            output = subprocess.check_output(cmd, shell=True, timeout=i['timeout'])  # nosec B602
        except subprocess.CalledProcessError as e:
            # The command ran and failed: the server only accepts a fixed set of
            # status values, so report ERROR and carry the real exit code separately.
            output, status, exit_code = e.output or b'', ERROR_STATUS, e.returncode
        except subprocess.TimeoutExpired as e:
            # The command ran too long: report a timeout status and keep whatever it printed.
            output, status, exit_code = e.output or b'', TIMEOUT_STATUS, ''
        except Exception as e:  # nosec B110 - any other failure must still return a result, never a lost answer
            output, status, exit_code = ('%s' % e).encode(), ERROR_STATUS, ERROR_EXIT_CODE
        return dict(output=self._encode_string(output.decode('utf-8', errors='ignore')),
                    pid=os.getpid(), status=status, exit_code=str(exit_code), id=i['id'],
                    agent_reported_time=execution_timestamp), i['sleep']

    def _download_payloads(self, payloads):
        for p in payloads:
            try:
                r = requests.get(self.file_download_url, headers={'file': p}, timeout=REQUEST_TIMEOUT)
                filename = r.headers.get('FILENAME') or p
                with open(filename, 'wb') as fh:
                    fh.write(r.content)
                os.chmod(filename, stat.S_IXUSR ^ stat.S_IRUSR ^ stat.S_IWUSR ^ stat.S_IRGRP ^ stat.S_IWGRP)
            except Exception as e:  # nosec B110 - a payload we cannot fetch or save must not
                # abort the beacon: the instruction that needs it fails loudly, the
                # other instructions still run, and no result is lost.
                print('[-] Could not download payload %s: %s' % (p, e))

    @staticmethod
    def _decode_bytes(s):
        return b64decode(s).decode('utf-8', errors='ignore').replace('\n', '')

    @staticmethod
    def _encode_string(s):
        return str(b64encode(s.encode()), 'utf-8')


def build_profile(server_addr):
    return dict(
        server=server_addr,
        host=socket.gethostname(),
        platform=platform.system().lower(),
        executors=['sh'],
        pid=os.getpid()
    )


if __name__ == '__main__':
    parser = argparse.ArgumentParser('Start here')
    parser.add_argument('-W', '--website', required=False, default='http://localhost:8888/weather')
    args = parser.parse_args()
    try:
        p = build_profile('%s' % args.website)
        OperationLoop(profile=p).start()
    except Exception as e:
        print('[-] Web page may not be accessible, or: %s' % e)
