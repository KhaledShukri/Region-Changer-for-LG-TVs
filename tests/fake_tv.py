"""A pretend webOS TV on this computer: key server, developer SSH, SFTP, and the real change_region.sh running on top of a fake system bus.

No television, no network and no real key is used.
"""
import http.server
import io
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
from pathlib import Path

import paramiko

BASH = next((p for p in (r"C:\Program Files\Git\bin\bash.exe", shutil.which("bash") or "") if p and Path(p).exists()), None)
PASSPHRASE = "AB12CD"

# What the TV's own "palmbus" module does, as far as the script can see. The state lives in a JSON file.
PALMBUS = r"""
const fs=require("fs"), file=process.env.FAKE_TV_STATE, load=()=>JSON.parse(fs.readFileSync(file)), save=s=>fs.writeFileSync(file,JSON.stringify(s));
exports.Handle=class{ call(uri,text){ const body=JSON.parse(text), s=load(), name=uri.split("/").pop(); let r={returnValue:true};
  s.calls.push(name);
  if(name==="getData") r.dbgroups=[{dbid:"factory",items:{contiArea2All:String(s.code)}}];
  else if(name==="setData"){ if(s.mode==="refuse") r={returnValue:false,errorText:"denied"}; else if(s.mode!=="ignore") s.code=Number(body.dbgroups[0].items.contiArea2All); }
  else if(name==="getFactoryOpt") r.contiArea2All=s.code; else if(name==="setConfigs") s.configs=body.configs; else if(name==="setSystemSettings") s.settings=body.settings;
  else if(name==="getConfigs") r.configs=s.configs; else if(name==="getSystemSettings") r.settings=s.settings; else if(name==="machineReboot") s.rebooted=true;
  save(s); const silent=s.mode==="silent"&&name==="setData"; return{on(_e,cb){ if(!silent) setTimeout(()=>cb({payload:()=>JSON.stringify(r)}),20); }}; }};
"""


class FakeTV:
    def __init__(self, code=22282, mode="", old_paths=False, host_key=None):
        self.folder = Path(tempfile.mkdtemp(prefix="fake-tv-"))
        (self.folder / "modules").mkdir()
        (self.folder / "modules" / "palmbus.js").write_text(PALMBUS)
        self.state_file = self.folder / "state.json"
        self.set(code=code, mode=mode, calls=[], configs={}, settings={}, rebooted=False)
        self.old_paths, self.files, self.commands, self.drop_after_write = old_paths, {}, [], False
        self.host_key = host_key or paramiko.RSAKey.generate(2048)
        self.user_key = paramiko.RSAKey.generate(2048)
        text = io.StringIO()
        self.user_key.write_private_key(text, password=PASSPHRASE)
        self.pem = text.getvalue().encode()
        outer = self

        class Keys(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                good = self.path == "/webos_rsa"
                self.send_response(200 if good else 404)
                self.end_headers()
                self.wfile.write(outer.pem if good else b"")

            def log_message(self, *a):
                pass
        self.web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Keys)
        self.key_port = self.web.server_port
        threading.Thread(target=self.web.serve_forever, daemon=True).start()
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.ssh_port = self.listener.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def set(self, **values):
        now = json.loads(self.state_file.read_text()) if self.state_file.exists() else {}
        self.state_file.write_text(json.dumps({**now, **values}))

    @property
    def state(self):
        return json.loads(self.state_file.read_text())

    def close(self):
        self.web.shutdown()
        self.web.server_close()
        self.listener.close()
        shutil.rmtree(self.folder, ignore_errors=True)

    def _serve(self):
        while True:
            try:
                client, _address = self.listener.accept()
            except OSError:
                return
            transport = paramiko.Transport(client)
            transport.add_server_key(self.host_key)
            transport.set_subsystem_handler("sftp", paramiko.SFTPServer, _Files, tv=self)
            try:
                transport.start_server(server=_Door(self, transport))
            except (paramiko.SSHException, EOFError):
                pass

    def run_script(self, path, argument):
        script = self.files[path].decode().replace("NODE_PATH=/usr/lib/node_modules:/usr/lib/nodejs", f"NODE_PATH='{(self.folder / 'modules').as_posix()}'")
        done = subprocess.run([BASH, "--noprofile", "--norc", "-s", argument], input=script.encode(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              env={**os.environ, "FAKE_TV_STATE": str(self.state_file)}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return done.stdout, done.returncode


class _Door(paramiko.ServerInterface):
    def __init__(self, tv, transport):
        self.tv, self.transport = tv, transport

    def get_allowed_auths(self, _user):
        return "publickey"

    def check_auth_publickey(self, user, key):
        return paramiko.AUTH_SUCCESSFUL if user == "prisoner" and key.asbytes() == self.tv.user_key.asbytes() else paramiko.AUTH_FAILED

    def check_channel_request(self, kind, _id):
        return paramiko.OPEN_SUCCEEDED if kind == "session" else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

    def check_channel_exec_request(self, channel, command):
        words = command.decode().split()
        self.tv.commands.append(words[-1])

        def work():
            output, status = self.tv.run_script(words[1], words[2])
            if self.tv.drop_after_write and words[2].isdigit():
                self.tv.drop_after_write = False
                return self.transport.close()
            channel.sendall(output)
            channel.send_exit_status(status)
            channel.close()
        threading.Thread(target=work, daemon=True).start()
        return True


class _Files(paramiko.SFTPServerInterface):
    def __init__(self, _server, tv):
        self.tv = tv

    def _bad(self, path):
        return path.startswith("/media/") if self.tv.old_paths else path.startswith("/tmp/")

    def open(self, path, _flags, _attr):
        if self._bad(path):
            return paramiko.SFTP_PERMISSION_DENIED
        handle, buffer, tv = paramiko.SFTPHandle(), io.BytesIO(), self.tv
        handle.readfile = handle.writefile = buffer
        close = handle.close

        def finish():
            tv.files[path] = buffer.getvalue()
            tv.sizes = {path: len(buffer.getvalue())}
            close()
        handle.close = finish
        return handle

    def stat(self, path):
        if path not in self.tv.files:
            return paramiko.SFTP_NO_SUCH_FILE
        found = paramiko.SFTPAttributes()
        found.st_size = len(self.tv.files[path])
        return found
