"""A tiny stand-in for the private data repo on GitHub, only for the tests. Run it alone: python fake_github.py PORT"""
import base64
import hashlib
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Repo:
    def __init__(self):
        self.main, self.inbox, self.blobs, self.trees = {}, {".keep": b""}, {}, {}
        self.fail = {}                                   # path part -> status to answer with
        self.head = 0

    def sha(self, b):
        h = hashlib.sha1(b).hexdigest()
        self.blobs[h] = b
        return h

    def tree(self):
        return [{"path": p, "mode": "100644", "type": "blob", "sha": self.sha(b), "size": len(b)} for p, b in self.inbox.items()]


def serve(repo, port=0):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def out(self, obj, code=200):
            b = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
            self.send_response(code)
            for k, v in (("Access-Control-Allow-Origin", "*"), ("Access-Control-Allow-Headers", "*"),
                         ("Access-Control-Allow-Methods", "*"), ("Content-Length", str(len(b)))):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(b)

        def do_OPTIONS(self):
            self.out({})

        def handle_any(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            p = re.sub(r"^/repos/[^/]+/[^/?]+", "", self.path)
            for part, code in repo.fail.items():
                if part in p:
                    return self.out({"message": "made to fail"}, code)
            m = self.command
            if p == "":
                return self.out({"private": True, "default_branch": "main"})
            if p == "/branches/inbox":
                return self.out({"name": "inbox"})
            if p.startswith("/contents/"):
                path = p[10:].split("?")[0]
                store = repo.inbox if body.get("branch") == "inbox" else repo.main
                if m == "PUT":
                    old = store.get(path)
                    if old is not None and body.get("sha") != repo.sha(old):
                        return self.out({"message": '"sha" wasn\'t supplied.'}, 422)
                    store[path] = base64.b64decode(body["content"])
                    repo.head += 1
                    return self.out({}, 201)
                if path not in store:
                    return self.out({"message": "Not Found"}, 404)
                if "raw" in self.headers.get("Accept", ""):
                    return self.out(store[path])
                return self.out({"sha": repo.sha(store[path]), "content": base64.b64encode(store[path]).decode()})
            if p.startswith("/git/trees/"):
                return self.out({"sha": "t", "tree": repo.tree()})
            if p.startswith("/git/blobs/"):
                return self.out(repo.blobs[p[11:]])
            if p == "/git/blobs":
                return self.out({"sha": repo.sha(b"")}, 201)
            if p == "/git/trees":
                repo.trees["new"] = {t["path"]: repo.blobs[t["sha"]] for t in body["tree"]}
                return self.out({"sha": "new"}, 201)
            if p == "/git/commits":
                return self.out({"sha": "c"}, 201)
            if p.startswith("/git/commits/"):
                return self.out({"tree": {"sha": "t"}})
            if p == "/git/ref/heads/inbox":
                return self.out({"object": {"sha": f"h{repo.head}"}})
            if p == "/git/refs/heads/inbox":
                repo.inbox = repo.trees["new"]
                repo.head += 1
                return self.out({})
            self.out({"message": "unknown " + p}, 404)

        do_GET = do_PUT = do_POST = do_PATCH = handle_any

    return ThreadingHTTPServer(("127.0.0.1", port), H)


if __name__ == "__main__":
    serve(Repo(), int(sys.argv[1])).serve_forever()
