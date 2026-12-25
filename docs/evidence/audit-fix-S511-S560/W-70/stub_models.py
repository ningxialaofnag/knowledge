from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json, sys
LOG = open('/private/tmp/kb-s584-20261226-stub.log', 'a', buffering=1)
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        LOG.write('GET %s auth=%s\n' % (self.path, bool(self.headers.get('Authorization'))))
        if self.path.split('?')[0].endswith('/models'):
            if self.headers.get('Authorization') != 'Bearer sk-test-stub-key':
                return self._send({'error': {'message': 'unauthorized'}}, 401)
            return self._send({'object': 'list', 'data': [{'id': 'stub-chat-a', 'object': 'model'}, {'id': 'stub-chat-b', 'object': 'model'}]})
        return self._send({'error': {'message': 'not found'}}, 404)
    def do_POST(self):
        n = int(self.headers.get('Content-Length') or 0); self.rfile.read(n)
        LOG.write('POST %s\n' % self.path)
        if self.path.endswith('/chat/completions'):
            return self._send({'id': 'x', 'object': 'chat.completion', 'created': 0, 'model': 'stub-chat-a', 'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': 'ok'}, 'finish_reason': 'stop'}], 'usage': {'prompt_tokens': 1, 'completion_tokens': 1, 'total_tokens': 2}})
        return self._send({'error': {'message': 'not found'}}, 404)
ThreadingHTTPServer(('127.0.0.1', int(sys.argv[1])), H).serve_forever()
